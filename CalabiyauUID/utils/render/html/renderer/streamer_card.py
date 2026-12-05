"""直播中主播列表与主播开播提醒 HTML 卡片渲染器。"""

from datetime import datetime, timezone, timedelta
from dataclasses import dataclass
from collections.abc import Mapping, Sequence

from ..render import CARD_WIDTH, CardTemplateContext, render_card, render_template
from ....api.dakanu.models.streamer import AggregatedStreamer

_BEIJING_TZ = timezone(timedelta(hours=8))
_LIST_COLUMNS = 2


@dataclass(frozen=True)
class StreamerMediaUris:
    """单个主播卡片已编码的头像与封面 data URI。"""

    avatar_uri: str = ""
    cover_uri: str = ""


@dataclass(frozen=True)
class LiveStreamerItemView:
    """直播中列表单卡视图。"""

    display_name: str
    initial: str
    platform_key: str
    platform_label: str
    game_state_key: str
    game_state_label: str
    room_title: str
    heat_text: str
    account_label: str
    uid_label: str
    room_short_url: str
    avatar_uri: str
    cover_uri: str


@dataclass(frozen=True)
class LiveStreamersTemplateContext(CardTemplateContext):
    """`live_streamers_card.html` 模板上下文。"""

    live_count: int = 0
    updated_text: str = ""
    rows: tuple[tuple[LiveStreamerItemView | None, ...], ...] = ()


@dataclass(frozen=True)
class StreamerLivePushTemplateContext(CardTemplateContext):
    """`streamer_live_push_card.html` 模板上下文。"""

    display_name: str = ""
    initial: str = "播"
    platform_key: str = "douyin"
    platform_label: str = "直播"
    game_state_key: str = "offline"
    game_state_label: str = "状态未知"
    game_online: bool = False
    room_title: str = "正在直播"
    heat_text: str = ""
    heat_num: str = "-"
    account_name: str = ""
    account_uid: str = ""
    room_url: str = ""
    room_short_url: str = ""
    avatar_uri: str = ""
    cover_uri: str = ""
    checked_text: str = ""
    checked_full: str = ""


def _platform_display(platform: str) -> tuple[str, str]:
    normalized = platform.strip().lower()
    if normalized == "bilibili":
        return "bilibili", "哔哩哔哩"
    if normalized == "douyin":
        return "douyin", "抖音"
    return "douyin", normalized or "直播"


def _presence_display(presence: str | None) -> tuple[str, str]:
    if presence == "online":
        return "online", "游戏在线"
    if presence == "busy":
        return "online", "游戏中"
    if presence == "away":
        return "offline", "游戏离开"
    if presence == "offline":
        return "offline", "游戏离线"
    if presence == "invisible":
        return "offline", "游戏隐身"
    return "offline", "状态未知"


def _format_heat(online: int | None) -> tuple[str, str]:
    if online is None:
        return "", "-"
    return f"热度 {online:,}", f"{online:,}"


def _short_room_url(room_url: str) -> str:
    cleaned = room_url.strip()
    for prefix in ("https://", "http://"):
        if cleaned.startswith(prefix):
            return cleaned[len(prefix) :]
    return cleaned


def _format_account_label(streamer: AggregatedStreamer) -> str:
    extra_count = len(streamer.accounts) - 1
    if extra_count > 0:
        return f"{streamer.primary_nickname} (+{extra_count}关联号)"
    return streamer.primary_nickname


def _format_time_ms(ts_ms: int, fmt: str) -> str:
    if ts_ms <= 0:
        return ""
    return datetime.fromtimestamp(ts_ms / 1000, tz=_BEIJING_TZ).strftime(fmt)


def _chunk_rows(items: list[LiveStreamerItemView], columns: int) -> tuple[tuple[LiveStreamerItemView | None, ...], ...]:
    if not items:
        return ()
    rows: list[tuple[LiveStreamerItemView | None, ...]] = []
    for start in range(0, len(items), columns):
        chunk: list[LiveStreamerItemView | None] = list(items[start : start + columns])
        while len(chunk) < columns:
            chunk.append(None)
        rows.append(tuple(chunk))
    return tuple(rows)


def _build_live_list_context(
    streamers: Sequence[AggregatedStreamer],
    media_map: Mapping[str, StreamerMediaUris],
    *,
    updated_at_ms: int = 0,
) -> LiveStreamersTemplateContext:
    views: list[LiveStreamerItemView] = []
    for item in streamers:
        media = media_map[item.room_url] if item.room_url in media_map else StreamerMediaUris()
        plat_key, plat_label = _platform_display(item.platform)
        game_key, game_label = _presence_display(item.presence)
        heat_text, _ = _format_heat(item.online)
        views.append(
            LiveStreamerItemView(
                display_name=item.display_name,
                initial=item.display_name[:1] or "播",
                platform_key=plat_key,
                platform_label=plat_label,
                game_state_key=game_key,
                game_state_label=game_label,
                room_title=item.title or "正在直播",
                heat_text=heat_text,
                account_label=_format_account_label(item),
                uid_label=f"UID {item.primary_player_id}",
                room_short_url=_short_room_url(item.room_url),
                avatar_uri=media.avatar_uri,
                cover_uri=media.cover_uri,
            )
        )
    return LiveStreamersTemplateContext(
        live_count=len(views),
        updated_text=_format_time_ms(updated_at_ms, "%H:%M"),
        rows=_chunk_rows(views, _LIST_COLUMNS),
    )


def _build_live_push_context(
    streamer: AggregatedStreamer,
    media: StreamerMediaUris,
    *,
    fallback_ts_ms: int = 0,
) -> StreamerLivePushTemplateContext:
    plat_key, plat_label = _platform_display(streamer.platform)
    game_key, game_label = _presence_display(streamer.presence)
    heat_text, heat_num = _format_heat(streamer.online)
    checked_ms = streamer.checked_at if streamer.checked_at > 0 else fallback_ts_ms
    return StreamerLivePushTemplateContext(
        display_name=streamer.display_name,
        initial=streamer.display_name[:1] or "播",
        platform_key=plat_key,
        platform_label=plat_label,
        game_state_key=game_key,
        game_state_label=game_label,
        game_online=game_key == "online",
        room_title=streamer.title or "正在直播",
        heat_text=heat_text,
        heat_num=heat_num,
        account_name=_format_account_label(streamer),
        account_uid=f"UID {streamer.primary_player_id}",
        room_url=streamer.room_url,
        room_short_url=_short_room_url(streamer.room_url),
        avatar_uri=media.avatar_uri,
        cover_uri=media.cover_uri,
        checked_text=_format_time_ms(checked_ms, "%H:%M"),
        checked_full=_format_time_ms(checked_ms, "%Y-%m-%d %H:%M"),
    )


def render_live_streamers_html(
    streamers: Sequence[AggregatedStreamer],
    media_map: Mapping[str, StreamerMediaUris],
    *,
    updated_at_ms: int = 0,
) -> str:
    """生成直播中主播列表卡片 HTML。"""
    context = _build_live_list_context(streamers, media_map, updated_at_ms=updated_at_ms)
    return render_template("live_streamers_card.html", context)


async def render_live_streamers_card(
    streamers: Sequence[AggregatedStreamer],
    media_map: Mapping[str, StreamerMediaUris],
    *,
    updated_at_ms: int = 0,
) -> bytes:
    """将当前直播中主播列表渲染为 PNG 卡片。"""
    context = _build_live_list_context(streamers, media_map, updated_at_ms=updated_at_ms)
    return await render_card(
        "live_streamers_card.html",
        context,
        width=CARD_WIDTH,
        default_font_size=14,
    )


def render_streamer_live_push_html(
    streamer: AggregatedStreamer,
    media: StreamerMediaUris,
    *,
    fallback_ts_ms: int = 0,
) -> str:
    """生成单主播开播提醒推送卡片 HTML。"""
    context = _build_live_push_context(streamer, media, fallback_ts_ms=fallback_ts_ms)
    return render_template("streamer_live_push_card.html", context)


async def render_streamer_live_push_card(
    streamer: AggregatedStreamer,
    media: StreamerMediaUris,
    *,
    fallback_ts_ms: int = 0,
) -> bytes:
    """将单主播开播提醒渲染为 PNG 推送卡片。"""
    context = _build_live_push_context(streamer, media, fallback_ts_ms=fallback_ts_ms)
    return await render_card(
        "streamer_live_push_card.html",
        context,
        width=CARD_WIDTH,
        default_font_size=14,
    )
