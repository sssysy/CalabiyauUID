"""Dakanu 认证主播列表模型与同直播间多账号聚合工具。"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urljoin
from collections.abc import Sequence

from pydantic import Field

from .base import IdStr, OptInt, ZeroInt, EmptyStr, FalseBool, DakanuModel, PositiveIntOrNone

_PRESENCE_PRIORITY: dict[str, int] = {
    "online": 6,
    "busy": 5,
    "away": 4,
    "offline": 3,
    "invisible": 2,
    "unknown": 1,
}


class DakanuStreamerEntry(DakanuModel):
    """Dakanu `/api/streamers` 单条主播账号记录。"""

    playerId: IdStr
    nickname: EmptyStr = ""
    avatarId: PositiveIntOrNone = None
    avatarUrl: str | None = None
    platform: EmptyStr = ""
    roomUrl: EmptyStr = ""
    note: EmptyStr = ""
    title: str | None = None
    coverUrl: str | None = None
    online: OptInt = None
    state: EmptyStr = "unknown"
    presence: str | None = None
    livePresence: str | None = None
    checkedAt: ZeroInt = 0


class DakanuStreamersResponse(DakanuModel):
    """Dakanu `/api/streamers` 响应。"""

    ok: bool = True
    streamers: list[DakanuStreamerEntry] = Field(default_factory=list)
    updatedAt: ZeroInt = 0
    refreshing: FalseBool = False


@dataclass(frozen=True)
class StreamerAccount:
    """关联到同一直播间的单个游戏账号。"""

    player_id: str
    nickname: str
    avatar_id: int | None
    presence: str | None


@dataclass(frozen=True)
class AggregatedStreamer:
    """按直播间地址聚合后的唯一认证主播视图。"""

    room_url: str
    display_name: str
    platform: str
    state: str
    title: str
    cover_url: str | None
    avatar_url: str | None
    avatar_id: int | None
    online: int | None
    presence: str | None
    checked_at: int
    primary_player_id: str
    primary_nickname: str
    accounts: tuple[StreamerAccount, ...]


def normalize_room_url(raw_url: str) -> str:
    """规范化直播间链接，作为同主播去重主键。"""
    return raw_url.strip().rstrip("/")


def resolve_streamer_media_url(raw_url: str | None, base_url: str) -> str | None:
    """把 Dakanu 相对或绝对媒体路径规范化为可下载的完整 HTTP(S) URL。"""
    if raw_url is None:
        return None
    cleaned = raw_url.strip()
    if not cleaned:
        return None
    if cleaned.startswith(("http://", "https://")):
        return cleaned
    return urljoin(f"{base_url.rstrip('/')}/", cleaned)


def _effective_presence(entry: DakanuStreamerEntry) -> str | None:
    if entry.livePresence is not None and entry.livePresence.strip():
        return entry.livePresence.strip()
    if entry.presence is not None and entry.presence.strip():
        return entry.presence.strip()
    return None


def _presence_rank(presence: str | None) -> int:
    if presence is None:
        return 0
    return _PRESENCE_PRIORITY[presence] if presence in _PRESENCE_PRIORITY else 0


def _merge_state(entries: Sequence[DakanuStreamerEntry]) -> str:
    states = {entry.state.strip().lower() for entry in entries}
    if "live" in states:
        return "live"
    if "offline" in states:
        return "offline"
    return "unknown"


def _pick_primary_entry(entries: Sequence[DakanuStreamerEntry]) -> DakanuStreamerEntry:
    # 优先选当前游戏在线/忙碌且已开播的关联账号作为主展示账号
    return max(
        entries,
        key=lambda entry: (
            1 if entry.state.strip().lower() == "live" else 0,
            _presence_rank(_effective_presence(entry)),
            1 if entry.note.strip() else 0,
            entry.checkedAt,
        ),
    )


def aggregate_streamers(entries: Sequence[DakanuStreamerEntry]) -> list[AggregatedStreamer]:
    """按规范化 roomUrl 聚合认证主播，合并大小号避免重复展示与推送。"""
    grouped: dict[str, list[DakanuStreamerEntry]] = {}
    order: list[str] = []
    for entry in entries:
        room_url = normalize_room_url(entry.roomUrl)
        if not room_url:
            continue
        if room_url not in grouped:
            grouped[room_url] = []
            order.append(room_url)
        grouped[room_url].append(entry)

    result: list[AggregatedStreamer] = []
    for room_url in order:
        group = grouped[room_url]
        primary = _pick_primary_entry(group)
        note = next((item.note.strip() for item in group if item.note.strip()), "")
        display_name = note or primary.nickname.strip() or primary.playerId
        platform = primary.platform.strip().lower()
        state = _merge_state(group)

        title = next((item.title.strip() for item in group if item.title and item.title.strip()), "")
        cover_url = next((item.coverUrl.strip() for item in group if item.coverUrl and item.coverUrl.strip()), None)
        avatar_url = next((item.avatarUrl.strip() for item in group if item.avatarUrl and item.avatarUrl.strip()), None)
        avatar_id = primary.avatarId or next((item.avatarId for item in group if item.avatarId is not None), None)

        online_values = [item.online for item in group if item.online is not None]
        online = max(online_values) if online_values else None
        best_presence = _effective_presence(primary)
        checked_at = max((item.checkedAt for item in group), default=0)

        seen_pids: set[str] = set()
        accounts: list[StreamerAccount] = []
        for item in group:
            if item.playerId in seen_pids:
                continue
            seen_pids.add(item.playerId)
            accounts.append(
                StreamerAccount(
                    player_id=item.playerId,
                    nickname=item.nickname.strip(),
                    avatar_id=item.avatarId,
                    presence=_effective_presence(item),
                )
            )

        result.append(
            AggregatedStreamer(
                room_url=room_url,
                display_name=display_name,
                platform=platform,
                state=state,
                title=title,
                cover_url=cover_url,
                avatar_url=avatar_url,
                avatar_id=avatar_id,
                online=online,
                presence=best_presence,
                checked_at=checked_at,
                primary_player_id=primary.playerId,
                primary_nickname=primary.nickname.strip() or display_name,
                accounts=tuple(accounts),
            )
        )
    return result
