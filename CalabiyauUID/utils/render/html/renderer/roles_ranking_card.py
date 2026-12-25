"""超弦体登场率与胜率排行榜 HTML 卡片。"""

from dataclasses import field, dataclass
from collections.abc import Mapping

from ..render import CARD_WIDTH, CardTemplateContext, render_card, render_template
from ....helper.maps import resolve_role_meta
from ....api.dakanu.models.ranking import (
    DakanuRolesRankingBoard,
    DakanuRolesRankingEntry,
)

_HOT_ROLES_LIMIT = 3
_WEAK_AGAINST_LIMIT = 3
_DARK_FACTION_COLORS: dict[int, str] = {
    1: "#7cb4ff",
    2: "#ff7a80",
    4: "#ffd24d",
}


@dataclass(frozen=True)
class RolesRankingAssets:
    role_images: Mapping[int, str] = field(default_factory=dict)
    role_full_images: Mapping[int, str] = field(default_factory=dict)
    camp_logos: Mapping[int, str] = field(default_factory=dict)
    position_logos: Mapping[int, str] = field(default_factory=dict)


@dataclass(frozen=True)
class WeakAgainstItem:
    portrait: str
    initial: str
    name: str
    win_rate_text: str
    is_low: bool


@dataclass(frozen=True)
class HotRoleItem:
    rank: int
    fullbody: str
    portrait: str
    initial: str
    name: str
    faction_logo: str
    position_logo: str
    appearance_rate_text: str
    win_rate_text: str


@dataclass(frozen=True)
class RolesRankingRowItem:
    position: int
    rank_class: str
    portrait: str
    initial: str
    name: str
    faction_logo: str
    faction_name: str
    faction_text_color: str
    position_logo: str
    has_meta_tag: bool
    appearance_rate_text: str
    appearance_delta_text: str
    appearance_delta_class: str
    win_rate_text: str
    win_delta_text: str
    win_delta_class: str
    weak_against: tuple[WeakAgainstItem, ...]
    games_text: str
    wins_text: str
    players_text: str


@dataclass(frozen=True)
class RolesRankingTemplateContext(CardTemplateContext):
    title: str = "超弦体登场率排行"
    scope_label: str = "仅排位"
    scope_class: str = "scope-ranked"
    covered_matches_text: str = "0 场"
    day_text: str = ""
    sort_by: str = "appearanceRate"
    has_deltas: bool = False
    has_entries: bool = False
    hot_roles: tuple[HotRoleItem, ...] = ()
    rows: tuple[RolesRankingRowItem, ...] = ()


def _lookup_str(mapping: Mapping[int, str], key: int) -> str:
    return mapping[key] if key in mapping else ""


def _format_rate_delta(delta: float | None) -> tuple[str, str]:
    if delta is None or abs(delta) < 0.00005:
        return "", ""
    pct = f"{abs(delta) * 100:.2f}%"
    if delta > 0:
        return f"▲ {pct}", "delta--up"
    return f"▼ {pct}", "delta--down"


def _rank_class(position: int) -> str:
    if position == 1:
        return "is-top1"
    if position == 2:
        return "is-top2"
    if position == 3:
        return "is-top3"
    return ""


def _sort_entries(
    entries: list[DakanuRolesRankingEntry],
    sort_by: str,
) -> list[DakanuRolesRankingEntry]:
    if sort_by == "winRate":
        return sorted(entries, key=lambda item: (item.winRate, item.games), reverse=True)
    return sorted(entries, key=lambda item: (item.appearanceRate, item.games), reverse=True)


def _resolve_role_tag(
    role_id: int,
    assets: RolesRankingAssets,
) -> tuple[str, str, str, str, bool]:
    meta = resolve_role_meta(role_id)
    if meta is None:
        return "", "", "#e2e8f0", "", False
    faction_logo = _lookup_str(assets.camp_logos, meta.faction_code)
    position_logo = _lookup_str(assets.position_logos, meta.position_code)
    text_color = _DARK_FACTION_COLORS[meta.faction_code] if meta.faction_code in _DARK_FACTION_COLORS else "#e2e8f0"
    has_meta_tag = bool(faction_logo or meta.faction_name or position_logo)
    return faction_logo, meta.faction_name, text_color, position_logo, has_meta_tag


def _build_hot_role_item(
    rank: int,
    entry: DakanuRolesRankingEntry,
    role_names: Mapping[int, str],
    assets: RolesRankingAssets,
) -> HotRoleItem:
    role_id = entry.roleId
    name = role_names[role_id] if role_id in role_names else f"角色 {role_id}"
    meta = resolve_role_meta(role_id)
    faction_logo = _lookup_str(assets.camp_logos, meta.faction_code) if meta is not None else ""
    position_logo = _lookup_str(assets.position_logos, meta.position_code) if meta is not None else ""
    return HotRoleItem(
        rank=rank,
        fullbody=_lookup_str(assets.role_full_images, role_id),
        portrait=_lookup_str(assets.role_images, role_id),
        initial=name[0] if name else "?",
        name=name,
        faction_logo=faction_logo,
        position_logo=position_logo,
        appearance_rate_text=f"{entry.appearanceRate * 100:.2f}%",
        win_rate_text=f"{entry.winRate * 100:.2f}%",
    )


def _build_weak_against_items(
    entry: DakanuRolesRankingEntry,
    role_names: Mapping[int, str],
    assets: RolesRankingAssets,
) -> tuple[WeakAgainstItem, ...]:
    items: list[WeakAgainstItem] = []
    for weak in entry.weakAgainst[:_WEAK_AGAINST_LIMIT]:
        weak_id = weak.roleId
        weak_name = role_names[weak_id] if weak_id in role_names else f"角色 {weak_id}"
        items.append(
            WeakAgainstItem(
                portrait=_lookup_str(assets.role_images, weak_id),
                initial=weak_name[0] if weak_name else "?",
                name=weak_name,
                win_rate_text=f"{weak.winRate * 100:.1f}%",
                is_low=weak.winRate < 0.5,
            )
        )
    return tuple(items)


def _build_row_item(
    position: int,
    entry: DakanuRolesRankingEntry,
    role_names: Mapping[int, str],
    assets: RolesRankingAssets,
) -> RolesRankingRowItem:
    role_id = entry.roleId
    name = role_names[role_id] if role_id in role_names else f"角色 {role_id}"
    portrait = _lookup_str(assets.role_images, role_id)
    faction_logo, faction_name, faction_text_color, position_logo, has_meta_tag = _resolve_role_tag(
        role_id,
        assets,
    )
    app_delta_text, app_delta_class = _format_rate_delta(entry.appearanceRateDelta)
    win_delta_text, win_delta_class = _format_rate_delta(entry.winRateDelta)
    return RolesRankingRowItem(
        position=position,
        rank_class=_rank_class(position),
        portrait=portrait,
        initial=name[0] if name else "?",
        name=name,
        faction_logo=faction_logo,
        faction_name=faction_name,
        faction_text_color=faction_text_color,
        position_logo=position_logo,
        has_meta_tag=has_meta_tag,
        appearance_rate_text=f"{entry.appearanceRate * 100:.2f}%",
        appearance_delta_text=app_delta_text,
        appearance_delta_class=app_delta_class,
        win_rate_text=f"{entry.winRate * 100:.2f}%",
        win_delta_text=win_delta_text,
        win_delta_class=win_delta_class,
        weak_against=_build_weak_against_items(entry, role_names, assets),
        games_text=f"{entry.games:,}",
        wins_text=f"{entry.wins:,}",
        players_text=f"{entry.players:,}",
    )


def _build_roles_ranking_context(
    board: DakanuRolesRankingBoard,
    role_names: Mapping[int, str],
    assets: RolesRankingAssets,
    *,
    sort_by: str = "appearanceRate",
) -> RolesRankingTemplateContext:
    if sort_by not in {"appearanceRate", "winRate"}:
        raise ValueError(f"不支持的排序字段：{sort_by}")
    hot_entries = sorted(
        board.entries,
        key=lambda item: (item.appearanceRate, item.games),
        reverse=True,
    )[:_HOT_ROLES_LIMIT]
    hot_roles = tuple(
        _build_hot_role_item(idx, entry, role_names, assets) for idx, entry in enumerate(hot_entries, start=1)
    )
    sorted_entries = _sort_entries(board.entries, sort_by)
    rows = tuple(_build_row_item(idx, entry, role_names, assets) for idx, entry in enumerate(sorted_entries, start=1))
    has_deltas = any(entry.winRateDelta is not None or entry.appearanceRateDelta is not None for entry in board.entries)
    title = "超弦体胜率排行" if sort_by == "winRate" else "超弦体登场率排行"
    scope_label = "仅排位" if board.rankedOnly else "全部模式"
    scope_class = "scope-ranked" if board.rankedOnly else "scope-all"
    return RolesRankingTemplateContext(
        title=title,
        scope_label=scope_label,
        scope_class=scope_class,
        covered_matches_text=f"{board.coveredMatches:,} 场",
        day_text=board.day,
        sort_by=sort_by,
        has_deltas=has_deltas,
        has_entries=bool(rows),
        hot_roles=hot_roles,
        rows=rows,
    )


def render_roles_ranking_html(
    board: DakanuRolesRankingBoard,
    role_names: Mapping[int, str],
    assets: RolesRankingAssets,
    *,
    sort_by: str = "appearanceRate",
) -> str:
    """生成超弦体排行榜完整 HTML 文档。"""
    context = _build_roles_ranking_context(
        board,
        role_names,
        assets,
        sort_by=sort_by,
    )
    return render_template("roles_ranking_card.html", context)


async def render_roles_ranking_card(
    board: DakanuRolesRankingBoard,
    role_names: Mapping[int, str],
    assets: RolesRankingAssets,
    *,
    sort_by: str = "appearanceRate",
) -> bytes:
    """把超弦体排行榜渲染成 PNG 卡片。"""
    context = _build_roles_ranking_context(
        board,
        role_names,
        assets,
        sort_by=sort_by,
    )
    return await render_card(
        "roles_ranking_card.html",
        context,
        width=CARD_WIDTH,
        default_font_size=14,
    )
