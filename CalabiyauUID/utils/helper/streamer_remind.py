"""卡拉彼丘认证主播开播订阅、匹配、状态机与卡片推送分发。"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone, timedelta
from dataclasses import dataclass
from collections.abc import Callable, Sequence, Awaitable

from gsuid_core.logger import logger
from gsuid_core.models import Event, Message
from gsuid_core.segment import MessageSegment
from gsuid_core.subscribe import gs_subscribe
from gsuid_core.utils.database.models import Subscribe

from .subscribe_common import (
    DEFAULT_SEND_INTERVAL_SECONDS,
    get_all_subscribers,
    subscribe_scope_key,
    narrow_subscribe_rows,
    group_subscribers_for_dispatch,
)
from ..api.dakanu.client import DakanuError
from ..api.dakanu.requests import fetch_streamers
from ..api.dakanu.models.streamer import (
    AggregatedStreamer,
    normalize_room_url,
    aggregate_streamers,
)
from ..database.model_streamer_remind import (
    StreamerStateUpdate,
    CalabiyauStreamerRemind,
)

SUBSCRIBE_TASK_NAME = "订阅卡丘直播主播"
_LOG_TAG = "[卡拉彼丘·主播订阅]"
_RECONNECT_COOLDOWN_SECONDS = 20 * 60
_BEIJING_TZ = timezone(timedelta(hours=8))

_sync_lock = asyncio.Lock()

PushCardRenderer = Callable[[AggregatedStreamer, int], Awaitable[bytes]]


@dataclass(frozen=True)
class StreamerMatchResult:
    """按主播名或 UID 匹配认证主播的结果。"""

    matched: AggregatedStreamer | None = None
    candidates: tuple[AggregatedStreamer, ...] = ()


def _now_ts() -> int:
    return int(datetime.now(tz=_BEIJING_TZ).timestamp())


def streamer_subscribe_uid_key(ev: Event, room_url: str) -> str:
    """生成区分会话与直播间的复合键，支持单用户在多群独立订阅多位主播。"""
    return f"{subscribe_scope_key(ev)}|{normalize_room_url(room_url)}"


def extract_subscribed_room_url(row: Subscribe) -> str:
    """从 Subscribe 记录提取规范化后的直播间链接。"""
    if isinstance(row.extra_data, str) and row.extra_data.strip():
        return normalize_room_url(row.extra_data)
    if isinstance(row.uid, str) and "|" in row.uid:
        _, room_part = row.uid.split("|", 1)
        return normalize_room_url(room_part)
    return ""


async def get_all_streamer_subscribers() -> list[Subscribe]:
    """读取全部主播开播订阅记录。"""
    return await get_all_subscribers(SUBSCRIBE_TASK_NAME)


async def get_user_session_streamer_subscriptions(ev: Event) -> list[Subscribe]:
    """读取当前用户在当前会话中已订阅的主播记录列表。"""
    scope_prefix = f"{subscribe_scope_key(ev)}|"
    raw_rows: object = await gs_subscribe.get_subscribe(
        SUBSCRIBE_TASK_NAME,
        user_id=ev.user_id,
        bot_id=ev.bot_id,
        user_type=ev.user_type,
        WS_BOT_ID=ev.WS_BOT_ID or None,
    )
    rows = narrow_subscribe_rows(raw_rows)
    matched: list[Subscribe] = []
    for row in rows:
        if not isinstance(row.uid, str) or not row.uid.startswith(scope_prefix):
            continue
        if ev.user_type == "group" and ev.group_id and row.group_id != ev.group_id:
            continue
        matched.append(row)
    return matched


def match_streamer(streamers: Sequence[AggregatedStreamer], query: str) -> StreamerMatchResult:
    """按游戏 UID、主播名或游戏昵称查找认证主播（先精确后唯一子串）。"""
    cleaned = query.strip()
    if not cleaned:
        return StreamerMatchResult()
    lowered = cleaned.lower()

    if cleaned.isdigit():
        uid_hits = [item for item in streamers if any(acc.player_id == cleaned for acc in item.accounts)]
        if len(uid_hits) == 1:
            return StreamerMatchResult(matched=uid_hits[0])
        if len(uid_hits) > 1:
            return StreamerMatchResult(candidates=tuple(uid_hits))

    exact_name_hits = [
        item
        for item in streamers
        if item.display_name.lower() == lowered or any(acc.nickname.lower() == lowered for acc in item.accounts)
    ]
    if len(exact_name_hits) == 1:
        return StreamerMatchResult(matched=exact_name_hits[0])
    if len(exact_name_hits) > 1:
        return StreamerMatchResult(candidates=tuple(exact_name_hits))

    partial_hits = [
        item
        for item in streamers
        if lowered in item.display_name.lower() or any(lowered in acc.nickname.lower() for acc in item.accounts)
    ]
    if len(partial_hits) == 1:
        return StreamerMatchResult(matched=partial_hits[0])
    if len(partial_hits) > 1:
        return StreamerMatchResult(candidates=tuple(partial_hits))
    return StreamerMatchResult()


def _format_candidates_hint(candidates: Sequence[AggregatedStreamer], action_cmd: str) -> str:
    lines = ["匹配到多位主播，请使用更精确的主播名或游戏 UID："]
    for item in candidates[:8]:
        lines.append(f"· {item.display_name}（游戏名：{item.primary_nickname}，UID：{item.primary_player_id}）")
    lines.append(f"示例：{action_cmd} <主播名或UID>")
    return "\n".join(lines)


def _format_platform_cn(platform: str) -> str:
    if platform == "bilibili":
        return "哔哩哔哩"
    if platform == "douyin":
        return "抖音"
    return platform or "直播平台"


def format_live_streamers_ai_summary(streamers: Sequence[AggregatedStreamer]) -> str:
    """为 `kq直播中主播` 生成供 AI 使用的结构化文本摘要。"""
    if not streamers:
        return "【卡拉彼丘直播中主播】当前暂无认证主播正在直播。"
    lines = [f"【卡拉彼丘直播中主播】当前共 {len(streamers)} 位认证主播直播中："]
    for item in streamers:
        platform_cn = _format_platform_cn(item.platform)
        heat_part = f" | 热度：{item.online:,}" if item.online is not None else ""
        title_part = item.title or "正在直播"
        lines.append(
            f"· {item.display_name}（{platform_cn}，UID：{item.primary_player_id}）"
            f"《{title_part}》{heat_part} | {item.room_url}"
        )
    return "\n".join(lines)


async def subscribe_streamer_reminder(ev: Event, query: str) -> str:
    """为当前会话订阅指定认证主播的开播提醒。"""
    cleaned = query.strip()
    if not cleaned:
        return "请提供要订阅的主播名称或游戏 UID。\n用法：kq订阅主播 <主播名或UID>"

    try:
        response = await fetch_streamers()
    except DakanuError as exc:
        return str(exc)

    streamers = aggregate_streamers(response.streamers)
    match_result = match_streamer(streamers, cleaned)
    if match_result.candidates:
        return _format_candidates_hint(match_result.candidates, "kq订阅主播")
    if match_result.matched is None:
        return f"未在战绩站认证主播名单中找到「{cleaned}」，可先发送 kq直播中主播 查看当前开播主播。"

    target = match_result.matched
    session_subs = await get_user_session_streamer_subscriptions(ev)
    if any(extract_subscribed_room_url(row) == target.room_url for row in session_subs):
        return f"你已在本会话订阅主播「{target.display_name}」的开播提醒，无需重复订阅。"

    uid_key = streamer_subscribe_uid_key(ev, target.room_url)
    await gs_subscribe.add_subscribe(
        "single",
        SUBSCRIBE_TASK_NAME,
        ev,
        extra_message=target.display_name,
        uid=uid_key,
        extra_data=target.room_url,
    )

    now_ts = _now_ts()
    state_map = await CalabiyauStreamerRemind.get_state_map()
    if target.room_url not in state_map:
        # 首次纳入监控时以当前状态建基线，已在播的主播本次不补推开播通知
        baseline_state = target.state if target.state in {"live", "offline"} else ""
        await CalabiyauStreamerRemind.upsert_states(
            [
                StreamerStateUpdate(
                    room_url=target.room_url,
                    display_name=target.display_name,
                    last_state=baseline_state,
                    last_offline_at_ts=now_ts if baseline_state == "offline" else 0,
                    last_notified_at_ts=now_ts if baseline_state == "live" else 0,
                    last_checked_at_ts=now_ts,
                )
            ]
        )

    platform_cn = _format_platform_cn(target.platform)
    lines = [
        f"已为你订阅主播「{target.display_name}」（{platform_cn}，UID：{target.primary_player_id}）的开播提醒。",
        f"直播间：{target.room_url}",
    ]
    if target.state == "live":
        title_text = target.title or "正在直播"
        lines.append(f"当前状态：直播中（{title_text}），本次订阅不重复推送。")
    elif target.state == "offline":
        lines.append("当前状态：未开播，开播后将自动推送提醒。")
    else:
        lines.append("当前状态：暂未检测到直播状态（该主播可能未登记可检测的直播间链接）。")
    return "\n".join(lines)


def _match_local_subscription(session_subs: Sequence[Subscribe], query: str) -> list[Subscribe]:
    lowered = query.strip().lower()
    exact = [
        row
        for row in session_subs
        if isinstance(row.extra_message, str) and row.extra_message.strip().lower() == lowered
    ]
    if exact:
        return exact
    return [
        row
        for row in session_subs
        if isinstance(row.extra_message, str) and lowered in row.extra_message.strip().lower()
    ]


async def unsubscribe_streamer_reminder(ev: Event, query: str) -> str:
    """取消当前会话对指定主播的开播提醒订阅。"""
    cleaned = query.strip()
    if not cleaned:
        return "请提供要取消订阅的主播名称或游戏 UID。\n用法：kq取消订阅主播 <主播名或UID>"

    session_subs = await get_user_session_streamer_subscriptions(ev)
    if not session_subs:
        return "你尚未在本会话订阅任何主播。"

    target_row: Subscribe | None = None
    target_name = cleaned

    try:
        response = await fetch_streamers()
    except DakanuError:
        response = None

    if response is not None:
        streamers = aggregate_streamers(response.streamers)
        match_result = match_streamer(streamers, cleaned)
        if match_result.candidates:
            subscribed_urls = {extract_subscribed_room_url(row) for row in session_subs}
            sub_candidates = [item for item in match_result.candidates if item.room_url in subscribed_urls]
            if len(sub_candidates) == 1:
                chosen = sub_candidates[0]
                target_row = next(
                    (row for row in session_subs if extract_subscribed_room_url(row) == chosen.room_url),
                    None,
                )
                target_name = chosen.display_name
            elif len(sub_candidates) > 1:
                return _format_candidates_hint(sub_candidates, "kq取消订阅主播")
        elif match_result.matched is not None:
            chosen = match_result.matched
            target_row = next(
                (row for row in session_subs if extract_subscribed_room_url(row) == chosen.room_url),
                None,
            )
            target_name = chosen.display_name

    if target_row is None:
        local_hits = _match_local_subscription(session_subs, cleaned)
        if len(local_hits) == 1:
            target_row = local_hits[0]
            if isinstance(target_row.extra_message, str) and target_row.extra_message.strip():
                target_name = target_row.extra_message.strip()
        elif len(local_hits) > 1:
            names = "、".join(
                row.extra_message.strip()
                for row in local_hits
                if isinstance(row.extra_message, str) and row.extra_message.strip()
            )
            return f"匹配到多位已订阅主播（{names}），请输入更精确的主播名称或 UID。"

    if target_row is None or not isinstance(target_row.uid, str) or not target_row.uid:
        return f"你尚未在本会话订阅主播「{cleaned}」。"

    await gs_subscribe.delete_subscribe(
        "single",
        SUBSCRIBE_TASK_NAME,
        ev,
        uid=target_row.uid,
        WS_BOT_ID=ev.WS_BOT_ID or None,
    )
    return f"已取消订阅主播「{target_name}」的开播提醒。"


def _build_push_messages(
    streamer: AggregatedStreamer,
    at_user_ids: list[str],
    card_image: bytes,
) -> list[Message]:
    segments: list[Message] = []
    for user_id in at_user_ids:
        segments.append(MessageSegment.at(user_id))
        segments.append(MessageSegment.text(" "))
    segments.append(
        MessageSegment.text(f"[卡丘主播开播] {streamer.display_name} 开播啦！\n直播间：{streamer.room_url}")
    )
    segments.append(MessageSegment.image(card_image))
    return segments


async def dispatch_streamer_live_card(
    streamer: AggregatedStreamer,
    subscribers: list[Subscribe],
    card_image: bytes,
    *,
    interval_seconds: float = DEFAULT_SEND_INTERVAL_SECONDS,
) -> bool:
    """向订阅该主播的全部会话发送开播卡片与直链，同群合并为一条消息。"""
    if not subscribers:
        return False
    targets = group_subscribers_for_dispatch(subscribers)
    any_sent = False
    for index, (sub, at_user_ids) in enumerate(targets):
        if index > 0:
            await asyncio.sleep(interval_seconds)
        messages = _build_push_messages(streamer, at_user_ids, card_image)
        try:
            retcode = await sub.send(messages)
        except (OSError, RuntimeError, TimeoutError) as exc:
            logger.warning(
                f"{_LOG_TAG} 推送主播「{streamer.display_name}」开播提醒失败"
                f"（group={sub.group_id}, user={sub.user_id}）：{exc}"
            )
            continue
        if retcode == 0:
            any_sent = True
    return any_sent


async def sync_streamer_live_reminders(
    render_push_card: PushCardRenderer,
    *,
    allow_notify: bool = True,
) -> None:
    """轮询认证主播直播状态并在发生 offline -> live 跃迁时推送开播提醒。"""
    async with _sync_lock:
        subscribers = await get_all_streamer_subscribers()
        if not subscribers:
            return

        subs_by_room: dict[str, list[Subscribe]] = {}
        for sub in subscribers:
            room_url = extract_subscribed_room_url(sub)
            if not room_url:
                continue
            if room_url not in subs_by_room:
                subs_by_room[room_url] = []
            subs_by_room[room_url].append(sub)
        if not subs_by_room:
            return

        try:
            response = await fetch_streamers()
        except DakanuError as exc:
            logger.warning(f"{_LOG_TAG} 拉取主播直播状态失败：{exc}")
            return

        streamers = aggregate_streamers(response.streamers)
        streamer_by_room = {item.room_url: item for item in streamers}
        state_map = await CalabiyauStreamerRemind.get_state_map()
        now_ts = _now_ts()
        updates: list[StreamerStateUpdate] = []

        for room_url, room_subs in subs_by_room.items():
            streamer = streamer_by_room[room_url] if room_url in streamer_by_room else None
            if streamer is None:
                continue
            prev = state_map[room_url] if room_url in state_map else None

            if streamer.state == "unknown":
                if prev is not None:
                    updates.append(
                        StreamerStateUpdate(
                            room_url=room_url,
                            display_name=streamer.display_name,
                            last_state=prev.last_state,
                            last_offline_at_ts=prev.last_offline_at_ts,
                            last_notified_at_ts=prev.last_notified_at_ts,
                            last_checked_at_ts=now_ts,
                        )
                    )
                continue

            if streamer.state == "offline":
                updates.append(
                    StreamerStateUpdate(
                        room_url=room_url,
                        display_name=streamer.display_name,
                        last_state="offline",
                        last_offline_at_ts=now_ts,
                        last_notified_at_ts=prev.last_notified_at_ts if prev is not None else 0,
                        last_checked_at_ts=now_ts,
                    )
                )
                continue

            if streamer.state != "live":
                continue

            if prev is None or not prev.last_state:
                updates.append(
                    StreamerStateUpdate(
                        room_url=room_url,
                        display_name=streamer.display_name,
                        last_state="live",
                        last_offline_at_ts=0,
                        last_notified_at_ts=now_ts,
                        last_checked_at_ts=now_ts,
                    )
                )
                continue

            if prev.last_state == "live":
                updates.append(
                    StreamerStateUpdate(
                        room_url=room_url,
                        display_name=streamer.display_name,
                        last_state="live",
                        last_offline_at_ts=prev.last_offline_at_ts,
                        last_notified_at_ts=prev.last_notified_at_ts,
                        last_checked_at_ts=now_ts,
                    )
                )
                continue

            # 断流重连冷却期内不再重复推送，仅恢复 live 状态
            if not allow_notify or (now_ts - prev.last_notified_at_ts) < _RECONNECT_COOLDOWN_SECONDS:
                updates.append(
                    StreamerStateUpdate(
                        room_url=room_url,
                        display_name=streamer.display_name,
                        last_state="live",
                        last_offline_at_ts=prev.last_offline_at_ts,
                        last_notified_at_ts=prev.last_notified_at_ts,
                        last_checked_at_ts=now_ts,
                    )
                )
                continue

            try:
                card_image = await render_push_card(streamer, response.updatedAt)
            except RuntimeError:
                logger.exception(f"{_LOG_TAG} 渲染主播「{streamer.display_name}」开播卡片失败")
                continue

            sent = await dispatch_streamer_live_card(streamer, room_subs, card_image)
            if sent:
                updates.append(
                    StreamerStateUpdate(
                        room_url=room_url,
                        display_name=streamer.display_name,
                        last_state="live",
                        last_offline_at_ts=prev.last_offline_at_ts,
                        last_notified_at_ts=now_ts,
                        last_checked_at_ts=now_ts,
                    )
                )
            else:
                logger.warning(f"{_LOG_TAG} 主播「{streamer.display_name}」开播提醒全部发送失败，保留状态待重试")

        if updates:
            await CalabiyauStreamerRemind.upsert_states(updates)
