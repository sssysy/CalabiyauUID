"""排行榜数据拉取、角色解析、素材加载与卡片构建服务。"""

import io
import asyncio
from typing import Literal
from pathlib import Path
from dataclasses import dataclass

from PIL import Image, UnidentifiedImageError

from gsuid_core.pool import to_thread
from gsuid_core.logger import logger

from ..utils.downloader import resolve_image
from ..utils.helper.maps import resolve_map, resolve_role_name, resolve_role_alias, get_role_display_names
from ..utils.utils.cache import AsyncTtlCache
from ..utils.helper.assets import (
    image_data_uri,
    local_map_image,
    local_role_image,
    local_tier_image,
    local_avatar_image,
    read_image_data_uri,
    local_map_slug_image,
    local_role_full_image,
    local_avatar_frame_image,
    read_ui_texture_data_uri,
    local_challenge_tier_image,
    read_resized_image_data_uri,
)
from ..utils.helper.season import ResolvedSeason, resolve_season_query, split_season_and_target
from ..utils.helper.ai_bridge import emit_ai_text
from ..utils.api.dakanu.assets import (
    role_image_url,
    tier_image_url,
    avatar_image_url,
    challenge_tier_image_url,
)
from ..utils.api.dakanu.client import DakanuError
from ..utils.api.dakanu.requests import (
    fetch_rankings,
    fetch_meta_roles,
    fetch_role_history,
    fetch_ranking_floor,
    fetch_roles_ranking,
    fetch_current_season,
    fetch_role_top_players,
    fetch_role_recent_matches,
)
from ..utils.helper.room_shortcut import RenderedCard
from ..utils.api.dakanu.models.ranking import (
    DakanuMapStat,
    DakanuRankingFloor,
    DakanuRankingsBoard,
    DakanuRolesRankingBoard,
    DakanuRolesRankingEntry,
)
from ..utils.render.html.renderer.ranking_card import RankingCardAssets, render_ranking_card
from ..utils.render.html.renderer.summary_card import (
    tier_index,
    tier_display,
    challenge_tier_index,
    challenge_tier_display,
)
from ..utils.render.html.renderer.map_ranking_card import (
    MapRankingAssets,
    calc_map_side_rates,
    render_map_detail_card,
    render_map_ranking_card,
)
from ..utils.render.html.renderer.role_detail_card import (
    RoleDetailAssets,
    render_role_detail_card,
    extract_role_recent_room_ids,
)
from ..utils.render.html.renderer.roles_ranking_card import (
    RolesRankingAssets,
    render_roles_ranking_card,
)

_CACHE_TTL_SECONDS = 30.0
_DOWNLOAD_CONCURRENCY = 8
_CAMP_LOGO_CODES = (1, 2, 4)
_POSITION_LOGO_CODES = (1, 2, 3, 4, 6)
_ROLE_USAGE_PREFIX = "请提供角色名或角色 ID（可附带赛季名），例如：kq超弦体排行 星绘、kq超弦体排行 s26ep5 星绘"
_ROLE_DETAIL_USAGE_PREFIX = "请提供角色名、别名或角色 ID，例如：kq角色数据 星绘、kq超弦体详情 芙拉薇娅"

RolesSortBy = Literal["winRate", "appearanceRate"]
TierMode = Literal["ranked", "challenge", "none"]


@dataclass(frozen=True)
class _RankingCardCache:
    image: bytes
    summary: str
    room_ids: tuple[str, ...] = ()


_board_card_cache: AsyncTtlCache[tuple[int, int | None, int], _RankingCardCache] = AsyncTtlCache(
    maxsize=64,
    ttl_seconds=_CACHE_TTL_SECONDS,
)
_roles_card_cache: AsyncTtlCache[tuple[RolesSortBy, bool], _RankingCardCache] = AsyncTtlCache(
    maxsize=16,
    ttl_seconds=_CACHE_TTL_SECONDS,
)
_map_overview_cache: AsyncTtlCache[str, _RankingCardCache] = AsyncTtlCache(
    maxsize=4,
    ttl_seconds=_CACHE_TTL_SECONDS,
)
_map_detail_cache: AsyncTtlCache[int, _RankingCardCache] = AsyncTtlCache(
    maxsize=16,
    ttl_seconds=_CACHE_TTL_SECONDS,
)
_role_detail_cache: AsyncTtlCache[int, _RankingCardCache] = AsyncTtlCache(
    maxsize=32,
    ttl_seconds=_CACHE_TTL_SECONDS,
)


async def _resolve_ranking_image_uri(url: str, local_path: Path | None, semaphore: asyncio.Semaphore) -> str:
    cached_uri = await read_image_data_uri(local_path)
    if cached_uri:
        return cached_uri
    if not url:
        return ""
    async with semaphore:
        path = await resolve_image(url, local_path)
    return await read_image_data_uri(path)


async def _load_avatar_images(avatar_ids: set[int], semaphore: asyncio.Semaphore) -> dict[int, str]:
    ordered = sorted(avatar_ids)
    uris = await asyncio.gather(
        *(
            _resolve_ranking_image_uri(avatar_image_url(avatar_id), local_avatar_image(avatar_id), semaphore)
            for avatar_id in ordered
        )
    )
    return {avatar_id: uri for avatar_id, uri in zip(ordered, uris, strict=True)}


async def _load_avatar_frame_images(border_ids: set[int]) -> dict[int, str]:
    ordered = sorted(bid for bid in border_ids if bid > 0)
    if not ordered:
        return {}
    uris = await asyncio.gather(*(read_image_data_uri(local_avatar_frame_image(bid)) for bid in ordered))
    return {bid: uri for bid, uri in zip(ordered, uris, strict=True) if uri}


async def _load_role_images(role_ids: set[int], semaphore: asyncio.Semaphore) -> dict[int, str]:
    ordered = sorted(role_ids)
    uris = await asyncio.gather(
        *(
            _resolve_ranking_image_uri(role_image_url(role_id), local_role_image(role_id), semaphore)
            for role_id in ordered
        )
    )
    return {role_id: uri for role_id, uri in zip(ordered, uris, strict=True)}


async def _load_role_full_images(role_ids: set[int]) -> dict[int, str]:
    ordered = sorted(role_ids)
    if not ordered:
        return {}
    uris = await asyncio.gather(
        *(read_resized_image_data_uri(local_role_full_image(role_id), (420, 520)) for role_id in ordered)
    )
    return {role_id: uri for role_id, uri in zip(ordered, uris, strict=True) if uri}


async def _load_camp_and_position_logos() -> tuple[dict[int, str], dict[int, str]]:
    camp_uris, pos_uris = await asyncio.gather(
        asyncio.gather(*(read_ui_texture_data_uri(f"camp_{code}.png") for code in _CAMP_LOGO_CODES)),
        asyncio.gather(*(read_ui_texture_data_uri(f"position_{code}.png") for code in _POSITION_LOGO_CODES)),
    )
    camp_logos = {code: uri for code, uri in zip(_CAMP_LOGO_CODES, camp_uris, strict=True) if uri}
    position_logos = {code: uri for code, uri in zip(_POSITION_LOGO_CODES, pos_uris, strict=True) if uri}
    return camp_logos, position_logos


async def _load_tier_images(
    tier_indices: set[int],
    tier_mode: TierMode,
    semaphore: asyncio.Semaphore,
) -> dict[int, str]:
    ordered = sorted(tier_indices)
    if tier_mode == "challenge":
        uris = await asyncio.gather(
            *(
                _resolve_ranking_image_uri(
                    challenge_tier_image_url(idx),
                    local_challenge_tier_image(idx),
                    semaphore,
                )
                for idx in ordered
            )
        )
        return {idx: uri for idx, uri in zip(ordered, uris, strict=True)}
    uris = await asyncio.gather(
        *(_resolve_ranking_image_uri(tier_image_url(idx), local_tier_image(idx), semaphore) for idx in ordered)
    )
    return {idx: uri for idx, uri in zip(ordered, uris, strict=True)}


def _tier_mode_for_rank_type(rank_type: int) -> TierMode:
    if rank_type == 1:
        return "ranked"
    if rank_type == 7:
        return "challenge"
    return "none"


async def _build_assets(board: DakanuRankingsBoard, tier_mode: TierMode) -> RankingCardAssets:
    avatar_ids: set[int] = set()
    border_ids: set[int] = set()
    role_ids: set[int] = set()
    tier_indices: set[int] = set()
    for entry in board.entries:
        avatar_ids.add(entry.avatarId)
        if entry.borderId > 0:
            border_ids.add(entry.borderId)
        for role_id in entry.roles[:3]:
            role_ids.add(role_id)
        segment = entry.segment
        if segment is not None and tier_mode != "none":
            idx = challenge_tier_index(segment) if tier_mode == "challenge" else tier_index(segment)
            if idx > 0:
                tier_indices.add(idx)

    semaphore = asyncio.Semaphore(_DOWNLOAD_CONCURRENCY)
    avatar_images, avatar_frame_images, role_images, tier_images = await asyncio.gather(
        _load_avatar_images(avatar_ids, semaphore),
        _load_avatar_frame_images(border_ids),
        _load_role_images(role_ids, semaphore),
        _load_tier_images(tier_indices, tier_mode, semaphore),
    )
    return RankingCardAssets(
        avatar_images=avatar_images,
        role_images=role_images,
        tier_images=tier_images,
        avatar_frame_images=avatar_frame_images,
    )


async def resolve_ranking_season(raw_text: str) -> tuple[ResolvedSeason | None, str | None]:
    """解析排行榜可选赛季参数；留空返回 None 表示当前赛季。"""
    cleaned = raw_text.strip()
    if not cleaned:
        return None, None
    try:
        season = await resolve_season_query(cleaned)
    except DakanuError as exc:
        return None, str(exc)
    return season, None


async def resolve_role_board_query(raw_text: str) -> tuple[ResolvedSeason | None, str, str | None]:
    """解析超弦体排行中的可选赛季与角色查询词。"""
    season_token, role_query = split_season_and_target(raw_text)
    if not role_query:
        return None, "", None
    if season_token is None:
        return None, role_query, None
    try:
        season = await resolve_season_query(season_token)
    except DakanuError as exc:
        return None, "", str(exc)
    return season, role_query, None


async def _fetch_ranking_bundle(
    rank_type: int,
    *,
    sub_type: int | None,
    include_floor: bool,
    season: ResolvedSeason | None = None,
) -> tuple[DakanuRankingsBoard, DakanuRankingFloor | None, str]:
    season_id = season.season_id if season is not None and not season.current else 0
    if season is not None:
        if include_floor:
            board, floor = await asyncio.gather(
                fetch_rankings(
                    rank_type=rank_type,
                    page=1,
                    page_size=50,
                    sub_type=sub_type,
                    season_id=season_id,
                ),
                fetch_ranking_floor(season_id=season_id),
            )
        else:
            board = await fetch_rankings(
                rank_type=rank_type,
                page=1,
                page_size=50,
                sub_type=sub_type,
                season_id=season_id,
            )
            floor = None
        season_label = season.label
        if season_id > 0:
            if board.seasonApplied is False or not board.entries:
                raise DakanuError(f"{season_label} 暂未收录该榜单数据。")
        return board, floor, season_label

    if include_floor:
        board, floor, current_season = await asyncio.gather(
            fetch_rankings(rank_type=rank_type, page=1, page_size=50, sub_type=sub_type),
            fetch_ranking_floor(season_id=0),
            fetch_current_season(),
        )
    else:
        board, current_season = await asyncio.gather(
            fetch_rankings(rank_type=rank_type, page=1, page_size=50, sub_type=sub_type),
            fetch_current_season(),
        )
        floor = None
    season_label = current_season.ranked_season.label if current_season is not None else ""
    return board, floor, season_label


async def _load_role_names() -> dict[int, str]:
    remote_roles = await fetch_meta_roles()
    return {**remote_roles, **get_role_display_names()}


async def resolve_role_query(raw_query: str) -> tuple[int, str] | None:
    """按角色 ID、正式名、别名或拼音解析查询参数。"""
    query = raw_query.strip()
    if not query:
        return None

    roles = await _load_role_names()
    if query.isascii() and query.isdigit():
        role_id = int(query)
        if role_id in roles:
            return role_id, roles[role_id]
        return None

    for role_id, role_name in roles.items():
        if query == role_name:
            return role_id, role_name

    alias_role_id = resolve_role_alias(query, extra_roles=roles)
    if alias_role_id is not None and alias_role_id in roles:
        return alias_role_id, roles[alias_role_id]
    return None


async def build_role_board_usage_message() -> str:
    """构建超弦体单榜命令的用法提示与可选角色列表。"""
    try:
        roles = await _load_role_names()
    except DakanuError as exc:
        logger.warning(f"[卡拉彼丘·超弦体排行] 获取角色列表失败：{exc}")
        roles = get_role_display_names()

    if not roles:
        return _ROLE_USAGE_PREFIX
    available_roles = "、".join(roles[role_id] for role_id in sorted(roles))
    return f"{_ROLE_USAGE_PREFIX}\n可选角色：{available_roles}"


def _format_board_ranking_ai_summary(
    board: DakanuRankingsBoard,
    floor: DakanuRankingFloor | None,
    season_label: str,
    tier_mode: TierMode,
    title_override: str | None,
) -> str:
    title = title_override or board.rankType.label
    header = f"【{title}（{season_label or board.day}，共 {board.total} 人上榜，{board.metricLabel}）】"
    lines: list[str] = [header]
    if floor is not None:
        current = floor.current
        lines.append(f"上榜门槛：第 {current.position} 名 {current.score} 分（统计日 {current.day}）")
    for entry in board.entries[:10]:
        tier_text = ""
        if entry.segment is not None:
            if tier_mode == "ranked":
                tier_text = f" [{tier_display(entry.segment)[0]}]"
            elif tier_mode == "challenge":
                label = challenge_tier_display(entry.segment)[0]
                if label:
                    tier_text = f" [{label}]"
        roles_text = "/".join(resolve_role_name(rid) or str(rid) for rid in entry.roles[:3])
        role_suffix = f" 常用:{roles_text}" if roles_text else ""
        lines.append(
            f"#{entry.position} {entry.nickname}（UID:{entry.playerId}）{tier_text} {entry.score}分{role_suffix}"
        )
    return "\n".join(lines)


def _format_roles_ranking_ai_summary(
    board: DakanuRolesRankingBoard,
    role_names: dict[int, str],
    sort_by: RolesSortBy,
    ranked_only: bool,
) -> str:
    scope = "仅排位" if ranked_only else "全模式"
    metric = "胜率" if sort_by == "winRate" else "出场率"
    ordered = sorted(
        board.entries,
        key=lambda item: (item.winRate if sort_by == "winRate" else item.appearanceRate, item.games),
        reverse=True,
    )
    lines: list[str] = [f"【超弦体{metric}排行（{scope}，统计日 {board.day}，覆盖 {board.coveredMatches} 场）】"]
    lines.append("Top 5：")
    for idx, entry in enumerate(ordered[:5], start=1):
        name = role_names[entry.roleId] if entry.roleId in role_names else str(entry.roleId)
        lines.append(
            f"{idx}. {name}：胜率 {entry.winRate * 100:.1f}% | 出场率 {entry.appearanceRate * 100:.1f}% | 场次 {entry.games}"
        )
    if len(ordered) > 5:
        lines.append("后 5 名：")
        start_pos = max(6, len(ordered) - 4)
        for offset, entry in enumerate(ordered[-5:]):
            name = role_names[entry.roleId] if entry.roleId in role_names else str(entry.roleId)
            lines.append(
                f"{start_pos + offset}. {name}：胜率 {entry.winRate * 100:.1f}% | 出场率 {entry.appearanceRate * 100:.1f}% | 场次 {entry.games}"
            )
    return "\n".join(lines)


async def build_board_ranking_card(
    rank_type: int,
    *,
    sub_type: int | None = None,
    title_override: str | None = None,
    include_floor: bool = False,
    use_cache: bool = True,
    season: ResolvedSeason | None = None,
) -> bytes:
    """拉取指定类型的排行榜前 50 名并渲染卡片，带 30 秒短时内存缓存。"""
    season_id = season.season_id if season is not None and not season.current else 0
    cache_key = (rank_type, sub_type, season_id)

    async def _load() -> _RankingCardCache:
        board, floor, season_label = await _fetch_ranking_bundle(
            rank_type,
            sub_type=sub_type,
            include_floor=include_floor,
            season=season,
        )
        tier_mode = _tier_mode_for_rank_type(rank_type)
        summary = _format_board_ranking_ai_summary(board, floor, season_label, tier_mode, title_override)
        assets = await _build_assets(board, tier_mode)
        image = await render_ranking_card(
            board,
            floor,
            season_label,
            assets,
            tier_mode=tier_mode,
            title_override=title_override,
            is_historical_season=season_id > 0,
        )
        return _RankingCardCache(image=image, summary=summary)

    cached = await _board_card_cache.get_or_load(cache_key, _load, use_cache=use_cache)
    emit_ai_text(cached.summary)
    return cached.image


async def build_roles_ranking_card(
    *,
    sort_by: RolesSortBy = "winRate",
    ranked_only: bool = True,
    use_cache: bool = True,
) -> bytes:
    """拉取角色胜率与出场率排行并渲染卡片，带 30 秒短时内存缓存。"""
    cache_key = (sort_by, ranked_only)

    async def _load() -> _RankingCardCache:
        board, remote_roles = await asyncio.gather(
            fetch_roles_ranking(ranked_only=ranked_only),
            fetch_meta_roles(),
        )
        role_names = {**remote_roles, **get_role_display_names()}
        summary = _format_roles_ranking_ai_summary(board, role_names, sort_by, ranked_only)
        role_ids: set[int] = set()
        for entry in board.entries:
            role_ids.add(entry.roleId)
            for weak in entry.weakAgainst[:3]:
                role_ids.add(weak.roleId)
        hot_role_ids = {
            entry.roleId
            for entry in sorted(
                board.entries,
                key=lambda item: (item.appearanceRate, item.games),
                reverse=True,
            )[:3]
        }
        role_images, role_full_images, (camp_logos, position_logos) = await asyncio.gather(
            _load_role_images(role_ids, asyncio.Semaphore(_DOWNLOAD_CONCURRENCY)),
            _load_role_full_images(hot_role_ids),
            _load_camp_and_position_logos(),
        )
        assets = RolesRankingAssets(
            role_images=role_images,
            role_full_images=role_full_images,
            camp_logos=camp_logos,
            position_logos=position_logos,
        )
        image = await render_roles_ranking_card(
            board,
            role_names,
            assets,
            sort_by=sort_by,
        )
        return _RankingCardCache(image=image, summary=summary)

    cached = await _roles_card_cache.get_or_load(cache_key, _load, use_cache=use_cache)
    emit_ai_text(cached.summary)
    return cached.image


def _wide_map_image_path(map_id: int) -> Path | None:
    info = resolve_map(map_id)
    if info is not None and info.slug:
        wide = local_map_slug_image(info.slug)
        if wide is not None:
            return wide
    return local_map_image(map_id)


async def _load_map_images(map_ids: set[int]) -> dict[int, str]:
    ordered = sorted(map_ids)
    if not ordered:
        return {}
    uris = await asyncio.gather(
        *(read_resized_image_data_uri(_wide_map_image_path(map_id), (1400, 325)) for map_id in ordered)
    )
    return {map_id: uri for map_id, uri in zip(ordered, uris, strict=True) if uri}


def _find_map_stat(map_stats: list[DakanuMapStat], query: str) -> DakanuMapStat | None:
    cleaned = query.strip()
    if cleaned.isascii() and cleaned.isdigit():
        target_id = int(cleaned)
        return next((item for item in map_stats if item.mapId == target_id), None)
    for item in map_stats:
        info = resolve_map(item.mapId)
        if info is not None and info.name == cleaned:
            return item
    return None


def _format_map_overview_ai_summary(board: DakanuRolesRankingBoard) -> str:
    ordered = sorted(board.mapStats, key=lambda item: item.games, reverse=True)
    lines: list[str] = [f"【地图胜率排行（排位爆破，统计日 {board.day}）】"]
    for idx, stat in enumerate(ordered, start=1):
        info = resolve_map(stat.mapId)
        map_name = info.name if info is not None else f"地图 {stat.mapId}"
        atk_rate, def_rate = calc_map_side_rates(stat)
        lines.append(
            f"{idx}. {map_name}：攻方胜率 {atk_rate * 100:.2f}% | 守方胜率 {def_rate * 100:.2f}% | 场次 {stat.games:,}"
        )
    return "\n".join(lines)


def _format_map_detail_ai_summary(
    stat: DakanuMapStat,
    day: str,
    role_names: dict[int, str],
) -> str:
    info = resolve_map(stat.mapId)
    map_name = info.name if info is not None else f"地图 {stat.mapId}"
    atk_rate, def_rate = calc_map_side_rates(stat)
    lines: list[str] = [
        f"【{map_name}（排位爆破，统计日 {day}，场次 {stat.games:,}，攻 {atk_rate * 100:.2f}% / 守 {def_rate * 100:.2f}%）】"
    ]
    sides_by_key = {side.side: side for side in stat.sides}
    for key, label in (("attack", "进攻方"), ("defense", "防守方")):
        side = sides_by_key.get(key)
        if side is None:
            continue
        top_roles = sorted(side.roles, key=lambda item: (item.pickRate, item.games), reverse=True)[:5]
        parts = [
            f"{role_names[r.roleId] if r.roleId in role_names else r.roleId}({r.pickRate * 100:.1f}%/{r.winRate * 100:.1f}%)"
            for r in top_roles
        ]
        lines.append(f"{label} Top 5：{'、'.join(parts)}")
    return "\n".join(lines)


async def _load_map_side_logos() -> tuple[str, str]:
    # 2=剪刀手（进攻），1=欧泊（防守）
    atk_logo, def_logo = await asyncio.gather(
        read_ui_texture_data_uri("camp_2.png"),
        read_ui_texture_data_uri("camp_1.png"),
    )
    return atk_logo, def_logo


async def build_map_ranking_card(raw_query: str = "", *, use_cache: bool = True) -> bytes:
    """拉取排位爆破地图统计并渲染总览卡或单图阵容详情卡。"""
    query = raw_query.strip()
    if not query:

        async def _load_overview() -> _RankingCardCache:
            board = await fetch_roles_ranking(ranked_only=True)
            role_ids = {role.roleId for stat in board.mapStats for side in stat.sides for role in side.roles}
            map_ids = {stat.mapId for stat in board.mapStats}
            map_images, role_images, (atk_logo, def_logo) = await asyncio.gather(
                _load_map_images(map_ids),
                _load_role_images(role_ids, asyncio.Semaphore(_DOWNLOAD_CONCURRENCY)),
                _load_map_side_logos(),
            )
            assets = MapRankingAssets(
                map_images=map_images,
                role_images=role_images,
                atk_logo_uri=atk_logo,
                def_logo_uri=def_logo,
            )
            image = await render_map_ranking_card(board, assets)
            return _RankingCardCache(image=image, summary=_format_map_overview_ai_summary(board))

        cached = await _map_overview_cache.get_or_load("default", _load_overview, use_cache=use_cache)
        emit_ai_text(cached.summary)
        return cached.image

    board, remote_roles = await asyncio.gather(
        fetch_roles_ranking(ranked_only=True),
        fetch_meta_roles(),
    )
    target = _find_map_stat(board.mapStats, query)
    if target is None:
        available = [
            info.name
            for stat in sorted(board.mapStats, key=lambda item: item.games, reverse=True)
            if (info := resolve_map(stat.mapId)) is not None
        ]
        hint = f"\n可选地图：{'、'.join(available)}" if available else ""
        raise DakanuError(f"未找到地图「{query}」。{hint}")

    role_names = {**remote_roles, **get_role_display_names()}

    async def _load_detail() -> _RankingCardCache:
        role_ids = {role.roleId for side in target.sides for role in side.roles}
        map_images, role_images, (camp_logos, position_logos) = await asyncio.gather(
            _load_map_images({target.mapId}),
            _load_role_images(role_ids, asyncio.Semaphore(_DOWNLOAD_CONCURRENCY)),
            _load_camp_and_position_logos(),
        )
        assets = MapRankingAssets(
            map_images=map_images,
            role_images=role_images,
            camp_logos=camp_logos,
            position_logos=position_logos,
            atk_logo_uri=camp_logos[2] if 2 in camp_logos else "",
            def_logo_uri=camp_logos[1] if 1 in camp_logos else "",
        )
        image = await render_map_detail_card(target, board.day, role_names, assets)
        return _RankingCardCache(
            image=image,
            summary=_format_map_detail_ai_summary(target, board.day, role_names),
        )

    cached = await _map_detail_cache.get_or_load(target.mapId, _load_detail, use_cache=use_cache)
    emit_ai_text(cached.summary)
    return cached.image


def _build_faded_map_banner_sync(path: Path | None, out_w: int = 640, out_h: int = 128) -> str:
    if path is None or not path.is_file():
        return ""
    try:
        with Image.open(path) as raw:
            img = raw.convert("RGBA")
            src_w, src_h = img.size
            scale = max(out_w / src_w, out_h / src_h)
            new_w, new_h = int(round(src_w * scale)), int(round(src_h * scale))
            resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
            left = (new_w - out_w) // 2
            top = int((new_h - out_h) * 0.45)
            cropped = resized.crop((left, top, left + out_w, top + out_h))
    except (OSError, UnidentifiedImageError):
        return ""
    # 烘焙左→右透明渐变，避免行右半边落回实心黑底
    alpha_row: list[int] = []
    scrim_row: list[int] = []
    for x in range(out_w):
        t = x / max(1, out_w - 1)
        if t < 0.24:
            a = 155
        elif t < 0.92:
            a = int(round(155 * (1.0 - (t - 0.24) / (0.92 - 0.24)) ** 1.35))
        else:
            a = 0
        alpha_row.append(a)
        scrim_row.append(int(round(110 * max(0.0, 1.0 - x / (out_w * 0.55)))))
    mask = Image.new("L", (out_w, out_h))
    mask.putdata(alpha_row * out_h)
    scrim = Image.new("RGBA", (out_w, out_h), (16, 20, 26, 255))
    scrim_mask = Image.new("L", (out_w, out_h))
    scrim_mask.putdata(scrim_row * out_h)
    scrim.putalpha(scrim_mask)
    composited = Image.alpha_composite(cropped, scrim)
    composited.putalpha(mask)
    buf = io.BytesIO()
    composited.save(buf, format="PNG", optimize=True)
    return image_data_uri(buf.getvalue(), ".png")


async def _load_faded_map_banners(map_ids: set[int]) -> dict[int, str]:
    ordered = sorted(map_ids)
    if not ordered:
        return {}
    uris = await asyncio.gather(
        *(to_thread(_build_faded_map_banner_sync)(_wide_map_image_path(map_id)) for map_id in ordered)
    )
    return {map_id: uri for map_id, uri in zip(ordered, uris, strict=True) if uri}


async def build_role_detail_usage_message() -> str:
    """构建角色数据详情命令的用法提示与可选角色列表。"""
    try:
        roles = await _load_role_names()
    except DakanuError as exc:
        logger.warning(f"[卡拉彼丘·超弦体详情] 获取角色列表失败：{exc}")
        roles = get_role_display_names()
    if not roles:
        return _ROLE_DETAIL_USAGE_PREFIX
    available_roles = "、".join(roles[role_id] for role_id in sorted(roles))
    return f"{_ROLE_DETAIL_USAGE_PREFIX}\n可选角色：{available_roles}"


def _format_role_detail_ai_summary(
    board: DakanuRolesRankingBoard,
    entry: DakanuRolesRankingEntry,
    role_name: str,
    role_names: dict[int, str],
) -> str:
    weak_parts = [
        f"{role_names[w.roleId] if w.roleId in role_names else w.roleId}({w.winRate * 100:.2f}%)"
        for w in entry.weakAgainst[:3]
    ]
    weak_text = f" | 最难对位：{'、'.join(weak_parts)}" if weak_parts else ""
    return (
        f"【{role_name}（排位爆破，统计日 {board.day}）】"
        f"胜率 {entry.winRate * 100:.2f}% | 登场率 {entry.appearanceRate * 100:.2f}% | "
        f"场次 {entry.games:,}{weak_text}"
    )


async def build_role_detail_card(
    role_id: int,
    role_name: str,
    *,
    use_cache: bool = True,
) -> RenderedCard:
    """拉取单角色趋势、对位、地图、顶尖榜与近期对局并渲染详情卡。"""

    async def _load() -> _RankingCardCache:
        board, remote_roles, history, top_players, recent_matches = await asyncio.gather(
            fetch_roles_ranking(ranked_only=True),
            fetch_meta_roles(),
            fetch_role_history(role_id),
            fetch_role_top_players(role_id),
            fetch_role_recent_matches(role_id),
        )
        entry = next((item for item in board.entries if item.roleId == role_id), None)
        if entry is None:
            raise DakanuError(f"暂未收录「{role_name}」的排位爆破统计数据。")
        role_names = {**remote_roles, **get_role_display_names()}

        weak_ids = {weak.roleId for weak in entry.weakAgainst[:3]}
        avatar_ids: set[int] = set()
        tier_indices: set[int] = set()
        if top_players is not None:
            for player in top_players.entries[:5]:
                if player.avatarId > 0:
                    avatar_ids.add(player.avatarId)
                if player.segment is not None:
                    idx = tier_display(player.segment)[2]
                    if idx > 0:
                        tier_indices.add(idx)
        map_ids = {stat.mapId for stat in board.mapStats}
        if recent_matches is not None:
            for match in recent_matches.matches[:5]:
                if match.mapId > 0:
                    map_ids.add(match.mapId)
                if match.players:
                    first = match.players[0]
                    if first.avatarId > 0:
                        avatar_ids.add(first.avatarId)
                    if first.rankSegment is not None:
                        idx = tier_display(first.rankSegment)[2]
                        if idx > 0:
                            tier_indices.add(idx)

        sem = asyncio.Semaphore(_DOWNLOAD_CONCURRENCY)
        (
            fullbody_uri,
            role_images,
            avatar_images,
            map_banners,
            tier_images,
            (camp_logos, position_logos),
        ) = await asyncio.gather(
            read_resized_image_data_uri(local_role_full_image(role_id), (680, 680)),
            _load_role_images(weak_ids | {role_id}, sem),
            _load_avatar_images(avatar_ids, sem),
            _load_faded_map_banners(map_ids),
            _load_tier_images(tier_indices, "ranked", sem),
            _load_camp_and_position_logos(),
        )
        assets = RoleDetailAssets(
            fullbody_uri=fullbody_uri,
            portrait_uri=role_images[role_id] if role_id in role_images else "",
            role_images=role_images,
            avatar_images=avatar_images,
            map_banners=map_banners,
            tier_images=tier_images,
            camp_logos=camp_logos,
            position_logos=position_logos,
            atk_logo_uri=camp_logos[2] if 2 in camp_logos else "",
            def_logo_uri=camp_logos[1] if 1 in camp_logos else "",
        )
        image = await render_role_detail_card(
            board,
            entry,
            role_names,
            history,
            top_players,
            recent_matches,
            assets,
        )
        summary = _format_role_detail_ai_summary(board, entry, role_name, role_names)
        room_ids = extract_role_recent_room_ids(recent_matches)
        return _RankingCardCache(image=image, summary=summary, room_ids=room_ids)

    cached = await _role_detail_cache.get_or_load(role_id, _load, use_cache=use_cache)
    emit_ai_text(cached.summary)
    return RenderedCard(image=cached.image, room_ids=cached.room_ids)
