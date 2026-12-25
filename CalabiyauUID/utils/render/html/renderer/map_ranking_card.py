"""地图胜率排行与单图攻守方阵容 HTML 卡片。"""

from dataclasses import field, dataclass
from collections.abc import Mapping

from ..render import CARD_WIDTH, CardTemplateContext, render_card, render_template
from ....helper.maps import resolve_map, resolve_role_meta
from ....api.dakanu.models.ranking import (
    DakanuMapSide,
    DakanuMapStat,
    DakanuRolesRankingBoard,
)

_TOP_ROLES_LIMIT = 3
_DARK_FACTION_COLORS: dict[int, str] = {
    1: "#7cb4ff",
    2: "#ff7a80",
    4: "#ffd24d",
}


@dataclass(frozen=True)
class MapRankingAssets:
    map_images: Mapping[int, str] = field(default_factory=dict)
    role_images: Mapping[int, str] = field(default_factory=dict)
    camp_logos: Mapping[int, str] = field(default_factory=dict)
    position_logos: Mapping[int, str] = field(default_factory=dict)
    atk_logo_uri: str = ""
    def_logo_uri: str = ""


@dataclass(frozen=True)
class MapRankingRowItem:
    position: int
    rank_class: str
    map_name: str
    map_uri: str
    games_text: str
    wins_text: str
    losses_text: str
    atk_rate_text: str
    def_rate_text: str
    atk_bar_pct: str
    def_bar_pct: str
    atk_lead: bool
    def_lead: bool
    atk_top_roles: tuple[str, ...]
    def_top_roles: tuple[str, ...]


@dataclass(frozen=True)
class MapRankingTemplateContext(CardTemplateContext):
    day_text: str = ""
    atk_logo_uri: str = ""
    def_logo_uri: str = ""
    avg_atk_text: str = "50.00%"
    avg_def_text: str = "50.00%"
    best_atk_map_name: str = ""
    best_atk_map_rate: str = ""
    best_atk_map_uri: str = ""
    best_def_map_name: str = ""
    best_def_map_rate: str = ""
    best_def_map_uri: str = ""
    rows: tuple[MapRankingRowItem, ...] = ()


@dataclass(frozen=True)
class MapDetailRoleItem:
    position: int
    rank_class: str
    portrait: str
    name: str
    faction_logo: str
    faction_name: str
    faction_text_color: str
    position_logo: str
    has_meta_tag: bool
    pick_rate_text: str
    pick_bar_pct: str
    win_rate_text: str
    win_class: str
    games_text: str


@dataclass(frozen=True)
class MapDetailSideItem:
    title: str
    side_class: str
    logo_uri: str
    roles: tuple[MapDetailRoleItem, ...]


@dataclass(frozen=True)
class MapDetailTemplateContext(CardTemplateContext):
    map_name: str = ""
    map_uri: str = ""
    day_text: str = ""
    atk_logo_uri: str = ""
    def_logo_uri: str = ""
    atk_rate_text: str = "50.00%"
    def_rate_text: str = "50.00%"
    atk_bar_pct: str = "50.00"
    def_bar_pct: str = "50.00"
    sides: tuple[MapDetailSideItem, ...] = ()


def _lookup_str(mapping: Mapping[int, str], key: int) -> str:
    return mapping[key] if key in mapping else ""


def _rank_class(position: int) -> str:
    if position == 1:
        return "is-top1"
    if position == 2:
        return "is-top2"
    if position == 3:
        return "is-top3"
    return ""


def _win_class(rate: float) -> str:
    if rate >= 0.52:
        return "is-high"
    if rate < 0.48:
        return "is-low"
    return ""


def _map_display_name(map_id: int) -> str:
    info = resolve_map(map_id)
    return info.name if info is not None else f"地图 {map_id}"


def calc_map_side_rates(stat: DakanuMapStat) -> tuple[float, float]:
    """按站点口径计算排位爆破攻/守方胜率（忽略平局）。"""
    denom = stat.wins + stat.losses
    if denom <= 0:
        return 0.5, 0.5
    return stat.wins / denom, stat.losses / denom


def _top_role_uris(
    side: DakanuMapSide | None,
    role_images: Mapping[int, str],
) -> tuple[str, ...]:
    if side is None:
        return ()
    ordered = sorted(side.roles, key=lambda item: (item.pickRate, item.games), reverse=True)
    uris: list[str] = []
    for role in ordered[:_TOP_ROLES_LIMIT]:
        uri = _lookup_str(role_images, role.roleId)
        if uri:
            uris.append(uri)
    return tuple(uris)


def _resolve_role_tag(
    role_id: int,
    assets: MapRankingAssets,
) -> tuple[str, str, str, str, bool]:
    meta = resolve_role_meta(role_id)
    if meta is None:
        return "", "", "#e2e8f0", "", False
    faction_logo = _lookup_str(assets.camp_logos, meta.faction_code)
    position_logo = _lookup_str(assets.position_logos, meta.position_code)
    text_color = _DARK_FACTION_COLORS[meta.faction_code] if meta.faction_code in _DARK_FACTION_COLORS else "#e2e8f0"
    has_meta_tag = bool(faction_logo or meta.faction_name or position_logo)
    return faction_logo, meta.faction_name, text_color, position_logo, has_meta_tag


def _build_overview_context(
    board: DakanuRolesRankingBoard,
    assets: MapRankingAssets,
) -> MapRankingTemplateContext:
    ordered_maps = sorted(board.mapStats, key=lambda item: item.games, reverse=True)
    if not ordered_maps:
        return MapRankingTemplateContext(
            day_text=board.day,
            atk_logo_uri=assets.atk_logo_uri,
            def_logo_uri=assets.def_logo_uri,
        )

    total_wins = sum(item.wins for item in ordered_maps)
    total_losses = sum(item.losses for item in ordered_maps)
    denom = total_wins + total_losses
    avg_atk = total_wins / denom if denom > 0 else 0.5
    avg_def = total_losses / denom if denom > 0 else 0.5
    best_atk = max(ordered_maps, key=lambda item: calc_map_side_rates(item)[0])
    best_def = max(ordered_maps, key=lambda item: calc_map_side_rates(item)[1])

    rows: list[MapRankingRowItem] = []
    for idx, stat in enumerate(ordered_maps, start=1):
        atk_rate, def_rate = calc_map_side_rates(stat)
        sides_by_key = {side.side: side for side in stat.sides}
        rows.append(
            MapRankingRowItem(
                position=idx,
                rank_class=_rank_class(idx),
                map_name=_map_display_name(stat.mapId),
                map_uri=_lookup_str(assets.map_images, stat.mapId),
                games_text=f"{stat.games:,}",
                wins_text=f"{stat.wins:,}",
                losses_text=f"{stat.losses:,}",
                atk_rate_text=f"{atk_rate * 100:.2f}%",
                def_rate_text=f"{def_rate * 100:.2f}%",
                atk_bar_pct=f"{atk_rate * 100:.2f}",
                def_bar_pct=f"{def_rate * 100:.2f}",
                atk_lead=atk_rate > def_rate,
                def_lead=def_rate > atk_rate,
                atk_top_roles=_top_role_uris(sides_by_key.get("attack"), assets.role_images),
                def_top_roles=_top_role_uris(sides_by_key.get("defense"), assets.role_images),
            )
        )

    return MapRankingTemplateContext(
        day_text=board.day,
        atk_logo_uri=assets.atk_logo_uri,
        def_logo_uri=assets.def_logo_uri,
        avg_atk_text=f"{avg_atk * 100:.2f}%",
        avg_def_text=f"{avg_def * 100:.2f}%",
        best_atk_map_name=_map_display_name(best_atk.mapId),
        best_atk_map_rate=f"{calc_map_side_rates(best_atk)[0] * 100:.2f}%",
        best_atk_map_uri=_lookup_str(assets.map_images, best_atk.mapId),
        best_def_map_name=_map_display_name(best_def.mapId),
        best_def_map_rate=f"{calc_map_side_rates(best_def)[1] * 100:.2f}%",
        best_def_map_uri=_lookup_str(assets.map_images, best_def.mapId),
        rows=tuple(rows),
    )


def _build_detail_context(
    stat: DakanuMapStat,
    day: str,
    role_names: Mapping[int, str],
    assets: MapRankingAssets,
) -> MapDetailTemplateContext:
    atk_rate, def_rate = calc_map_side_rates(stat)
    sides_by_key = {side.side: side for side in stat.sides}
    side_items: list[MapDetailSideItem] = []
    for side_key, side_title, side_class, logo_uri in (
        ("attack", "进攻方阵容", "is-atk", assets.atk_logo_uri),
        ("defense", "防守方阵容", "is-def", assets.def_logo_uri),
    ):
        side = sides_by_key.get(side_key)
        if side is None:
            continue
        ordered_roles = sorted(side.roles, key=lambda item: (item.pickRate, item.games), reverse=True)
        role_rows: list[MapDetailRoleItem] = []
        for idx, role in enumerate(ordered_roles, start=1):
            role_id = role.roleId
            faction_logo, faction_name, text_color, position_logo, has_meta_tag = _resolve_role_tag(role_id, assets)
            name = role_names[role_id] if role_id in role_names else f"角色 {role_id}"
            pick_pct = min(100.0, max(0.0, role.pickRate * 100.0))
            role_rows.append(
                MapDetailRoleItem(
                    position=idx,
                    rank_class=_rank_class(idx),
                    portrait=_lookup_str(assets.role_images, role_id),
                    name=name,
                    faction_logo=faction_logo,
                    faction_name=faction_name,
                    faction_text_color=text_color,
                    position_logo=position_logo,
                    has_meta_tag=has_meta_tag,
                    pick_rate_text=f"{role.pickRate * 100:.2f}%",
                    pick_bar_pct=f"{pick_pct:.1f}",
                    win_rate_text=f"{role.winRate * 100:.2f}%",
                    win_class=_win_class(role.winRate),
                    games_text=f"{role.games:,}",
                )
            )
        side_items.append(
            MapDetailSideItem(
                title=side_title,
                side_class=side_class,
                logo_uri=logo_uri,
                roles=tuple(role_rows),
            )
        )

    return MapDetailTemplateContext(
        map_name=_map_display_name(stat.mapId),
        map_uri=_lookup_str(assets.map_images, stat.mapId),
        day_text=day,
        atk_logo_uri=assets.atk_logo_uri,
        def_logo_uri=assets.def_logo_uri,
        atk_rate_text=f"{atk_rate * 100:.2f}%",
        def_rate_text=f"{def_rate * 100:.2f}%",
        atk_bar_pct=f"{atk_rate * 100:.2f}",
        def_bar_pct=f"{def_rate * 100:.2f}",
        sides=tuple(side_items),
    )


def render_map_ranking_html(
    board: DakanuRolesRankingBoard,
    assets: MapRankingAssets,
) -> str:
    """生成地图胜率排行总览 HTML 文档。"""
    return render_template("map_ranking_card.html", _build_overview_context(board, assets))


async def render_map_ranking_card(
    board: DakanuRolesRankingBoard,
    assets: MapRankingAssets,
) -> bytes:
    """把地图胜率排行总览渲染成 PNG 卡片。"""
    return await render_card(
        "map_ranking_card.html",
        _build_overview_context(board, assets),
        width=CARD_WIDTH,
        default_font_size=14,
    )


def render_map_detail_html(
    stat: DakanuMapStat,
    day: str,
    role_names: Mapping[int, str],
    assets: MapRankingAssets,
) -> str:
    """生成单图攻守方阵容详情 HTML 文档。"""
    return render_template("map_detail_card.html", _build_detail_context(stat, day, role_names, assets))


async def render_map_detail_card(
    stat: DakanuMapStat,
    day: str,
    role_names: Mapping[int, str],
    assets: MapRankingAssets,
) -> bytes:
    """把单图攻守方阵容详情渲染成 PNG 卡片。"""
    return await render_card(
        "map_detail_card.html",
        _build_detail_context(stat, day, role_names, assets),
        width=CARD_WIDTH,
        default_font_size=14,
    )
