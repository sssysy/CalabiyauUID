"""对局卡片的近期 roomId 快捷索引与序号/尾号解析。"""

import re
from typing import Literal
from dataclasses import dataclass
from collections.abc import Sequence

from gsuid_core.models import Event

from ..utils.cache import AsyncTtlCache
from ..api.dakanu.models.match import is_valid_room_id

_SHORTCUT_TTL_SECONDS = 1800.0
_MAX_POOL_SIZE = 40
_MIN_SUFFIX_LEN = 3
_MIN_FULL_ROOM_ID_LEN = 12
_DIGITS_RE = re.compile(r"^\d+$")

ResolveStatus = Literal["ok", "invalid", "empty", "out_of_range", "not_found", "ambiguous"]
MatchedBy = Literal["full", "index", "suffix"]


@dataclass(frozen=True, slots=True)
class RenderedCard:
    """带对局号序列的卡片渲染产物。"""

    image: bytes
    room_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RoomIdResolveResult:
    """对局号/序号/尾号解析结果。"""

    status: ResolveStatus
    room_id: str | None = None
    matched_by: MatchedBy | None = None
    candidates: tuple[str, ...] = ()
    list_size: int = 0


@dataclass(frozen=True, slots=True)
class _RoomShortcutBucket:
    latest_list: tuple[str, ...]
    recent_pool: tuple[str, ...]


_user_cache: AsyncTtlCache[tuple[str, str, str], _RoomShortcutBucket] = AsyncTtlCache(
    maxsize=512,
    ttl_seconds=_SHORTCUT_TTL_SECONDS,
)
_group_cache: AsyncTtlCache[tuple[str, str], _RoomShortcutBucket] = AsyncTtlCache(
    maxsize=256,
    ttl_seconds=_SHORTCUT_TTL_SECONDS,
)


def _group_scope_id(ev: Event) -> str:
    return (ev.group_id or "").strip()


def _merge_pool(new_rooms: Sequence[str], old_pool: tuple[str, ...]) -> tuple[str, ...]:
    merged: list[str] = []
    seen: set[str] = set()
    for room_id in (*new_rooms, *old_pool):
        if not is_valid_room_id(room_id) or room_id in seen:
            continue
        seen.add(room_id)
        merged.append(room_id)
        if len(merged) >= _MAX_POOL_SIZE:
            break
    return tuple(merged)


def _write_bucket[KeyT: tuple[str, ...]](
    cache: AsyncTtlCache[KeyT, _RoomShortcutBucket],
    key: KeyT,
    latest_list: tuple[str, ...],
) -> None:
    hit = cache.get(key)
    old_pool = hit.value.recent_pool if hit is not None else ()
    pool = _merge_pool(latest_list, old_pool)
    cache.set(key, _RoomShortcutBucket(latest_list=latest_list, recent_pool=pool))


def record_recent_rooms(ev: Event, room_ids: Sequence[str]) -> None:
    """登记本次卡片展示的对局顺序，同时更新用户会话和群聊兜底缓存。"""
    normalized = tuple(room_id.strip() for room_id in room_ids)
    # 卡片无有效对局号（如历史赛季总览）时不覆盖既有快捷记录
    if not any(is_valid_room_id(room_id) for room_id in normalized):
        return
    group_id = _group_scope_id(ev)
    _write_bucket(_user_cache, (ev.bot_id, group_id, ev.user_id), normalized)
    if group_id:
        _write_bucket(_group_cache, (ev.bot_id, group_id), normalized)


def _lookup_buckets(ev: Event) -> tuple[_RoomShortcutBucket | None, _RoomShortcutBucket | None]:
    group_id = _group_scope_id(ev)
    user_hit = _user_cache.get((ev.bot_id, group_id, ev.user_id))
    group_hit = _group_cache.get((ev.bot_id, group_id)) if group_id else None
    return (
        user_hit.value if user_hit is not None else None,
        group_hit.value if group_hit is not None else None,
    )


def _resolve_by_index(
    cleaned: str,
    user_bucket: _RoomShortcutBucket | None,
    group_bucket: _RoomShortcutBucket | None,
) -> RoomIdResolveResult:
    if cleaned.startswith("0"):
        return RoomIdResolveResult(status="invalid")
    active_list = (
        user_bucket.latest_list
        if user_bucket is not None and user_bucket.latest_list
        else (group_bucket.latest_list if group_bucket is not None else ())
    )
    if not active_list:
        return RoomIdResolveResult(status="empty")
    idx = int(cleaned)
    if idx > len(active_list):
        return RoomIdResolveResult(status="out_of_range", list_size=len(active_list))
    room_id = active_list[idx - 1]
    if not is_valid_room_id(room_id):
        return RoomIdResolveResult(status="not_found")
    return RoomIdResolveResult(status="ok", room_id=room_id, matched_by="index")


def _match_suffix(pool: tuple[str, ...], suffix: str) -> tuple[str, ...]:
    return tuple(room_id for room_id in pool if room_id.endswith(suffix))


def _resolve_by_suffix(
    cleaned: str,
    user_bucket: _RoomShortcutBucket | None,
    group_bucket: _RoomShortcutBucket | None,
) -> RoomIdResolveResult:
    user_pool = user_bucket.recent_pool if user_bucket is not None else ()
    group_pool = group_bucket.recent_pool if group_bucket is not None else ()
    if not user_pool and not group_pool:
        return RoomIdResolveResult(status="empty")

    for pool in (user_pool, group_pool):
        if not pool:
            continue
        matches = _match_suffix(pool, cleaned)
        if len(matches) == 1:
            return RoomIdResolveResult(status="ok", room_id=matches[0], matched_by="suffix")
        if len(matches) > 1:
            return RoomIdResolveResult(status="ambiguous", candidates=matches)
    return RoomIdResolveResult(status="not_found")


def resolve_room_id(ev: Event, raw_text: str) -> RoomIdResolveResult:
    """将完整对局号、列表序号（1~2位）或尾号（3~11位，允许前导零）解析为完整 roomId。"""
    cleaned = raw_text.strip()
    if not cleaned or not _DIGITS_RE.fullmatch(cleaned):
        return RoomIdResolveResult(status="invalid")

    if len(cleaned) >= _MIN_FULL_ROOM_ID_LEN:
        if is_valid_room_id(cleaned):
            return RoomIdResolveResult(status="ok", room_id=cleaned, matched_by="full")
        return RoomIdResolveResult(status="invalid")

    user_bucket, group_bucket = _lookup_buckets(ev)
    if len(cleaned) < _MIN_SUFFIX_LEN:
        return _resolve_by_index(cleaned, user_bucket, group_bucket)
    return _resolve_by_suffix(cleaned, user_bucket, group_bucket)


def format_room_id_error(result: RoomIdResolveResult, *, command_name: str) -> str:
    """根据解析状态生成面向用户的明确错误提示。"""
    if result.status == "empty":
        return (
            "未找到近期对局记录（可能已过期或尚未查询）。\n"
            "请先发送 kq战绩总览 / kq历史战绩 / kq角色数据，或直接输入完整对局 ID。"
        )
    if result.status == "out_of_range":
        return f"当前近期对局列表共 {result.list_size} 场，请输入 1~{result.list_size} 的序号，或输入尾号/完整对局 ID。"
    if result.status == "not_found":
        return "未在近期对局记录中匹配到该对局，请检查尾号是否正确，或直接输入完整对局 ID。"
    if result.status == "ambiguous":
        preview = "\n".join(f"- {room_id}" for room_id in result.candidates[:5])
        return f"匹配到多场尾号相同的近期对局，请多输入几位尾号或使用完整对局 ID：\n{preview}"
    return (
        "请在命令后附带正确的对局 ID、列表序号或至少 3 位尾号。\n"
        f"例如：kq{command_name} 1、kq{command_name} 4534 或 kq{command_name} 123456789012345678"
    )


def clear_room_shortcuts() -> None:
    """清空内存中的快捷对局索引（用于测试隔离）。"""
    _user_cache.clear()
    _group_cache.clear()
