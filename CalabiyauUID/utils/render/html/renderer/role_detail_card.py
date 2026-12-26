"""超弦体数据详情 HTML 卡片渲染模块。"""

import time
from dataclasses import field, dataclass
from collections.abc import Mapping

from ..render import CARD_WIDTH, CardTemplateContext, render_card, render_template
from .summary_card import tier_display
from ....helper.maps import resolve_map, resolve_role_desc, resolve_role_meta
from ....api.dakanu.models.ranking import (
    DakanuRoleHistory,
    DakanuRoleTopPlayers,
    DakanuRoleHistoryPoint,
    DakanuRoleRecentMatches,
    DakanuRolesRankingBoard,
    DakanuRolesRankingEntry,
)

_WEAK_AGAINST_LIMIT = 3
_TOP_PLAYERS_LIMIT = 5
_RECENT_MATCHES_LIMIT = 5

_DARK_FACTION_COLORS: dict[int, str] = {
    1: "#7cb4ff",
    2: "#ff7a80",
    4: "#ffd24d",
}
_DARK_FACTION_GLOWS: dict[int, str] = {
    1: "rgba(56, 108, 244, 0.24)",
    2: "rgba(224, 82, 91, 0.24)",
    4: "rgba(240, 198, 61, 0.22)",
}
_RESULT_BADGES: dict[str, tuple[str, str]] = {
    "win": ("胜利", "is-win"),
    "loss": ("失败", "is-loss"),
    "draw": ("平局", "is-draw"),
}


@dataclass(frozen=True)
class RoleDetailAssets:
    fullbody_uri: str = ""
    portrait_uri: str = ""
    role_images: Mapping[int, str] = field(default_factory=dict)
    avatar_images: Mapping[int, str] = field(default_factory=dict)
    map_banners: Mapping[int, str] = field(default_factory=dict)
    tier_images: Mapping[int, str] = field(default_factory=dict)
    camp_logos: Mapping[int, str] = field(default_factory=dict)
    position_logos: Mapping[int, str] = field(default_factory=dict)
    atk_logo_uri: str = ""
    def_logo_uri: str = ""


@dataclass(frozen=True)
class DualChartGridLine:
    y: str
    label_y: str
    left_label: str
    right_label: str


@dataclass(frozen=True)
class DualChartTick:
    x: str
    label: str
    anchor: str


@dataclass(frozen=True)
class DualChartDot:
    cx: str
    cy: str


@dataclass(frozen=True)
class RoleDualChart:
    width: int
    height: int
    pad_left: int
    plot_right: int
    axis_y: int
    left_label_x: int
    right_label_x: int
    x_label_y: int
    grid_lines: tuple[DualChartGridLine, ...]
    x_ticks: tuple[DualChartTick, ...]
    wr_latest: str
    app_latest: str
    wr_line: str
    app_line: str
    wr_area: str
    app_area: str
    wr_dots: tuple[DualChartDot, ...]
    app_dots: tuple[DualChartDot, ...]
    wr_last: DualChartDot
    app_last: DualChartDot


@dataclass(frozen=True)
class RoleWeakItem:
    portrait: str
    initial: str
    name: str
    faction_logo: str
    faction_name: str
    faction_color: str
    position_logo: str
    win_rate_text: str
    bar_pct: str
    games_text: str


@dataclass(frozen=True)
class RoleMapRowItem:
    map_name: str
    map_uri: str
    atk_has: bool
    atk_rate_text: str
    def_has: bool
    def_rate_text: str
    total_games_text: str


@dataclass(frozen=True)
class RoleTopPlayerItem:
    position: int
    rank_class: str
    avatar_uri: str
    initial: str
    nickname: str
    player_id: str
    tier_uri: str
    tier_text: str
    tier_color: str
    score_text: str
    win_rate_text: str
    high_wr: bool
    kda_text: str
    dpr_text: str
    games_text: str


@dataclass(frozen=True)
class RoleRecentMatchItem:
    result_text: str
    result_class: str
    map_name: str
    map_uri: str
    avatar_uri: str
    initial: str
    nickname: str
    tier_label: str
    tier_color: str
    tier_uri: str
    score_text: str
    kda_text: str
    dmg_text: str
    time_text: str


@dataclass(frozen=True)
class RoleDetailTemplateContext(CardTemplateContext):
    role_name: str = ""
    role_desc: str = ""
    day_text: str = ""
    fullbody_uri: str = ""
    portrait_uri: str = ""
    faction_logo: str = ""
    faction_name: str = ""
    faction_color: str = "#e2e8f0"
    faction_glow: str = "rgba(58, 65, 76, 0.35)"
    position_logo: str = ""
    position_name: str = ""
    win_rate_text: str = "—"
    win_pos_rank_text: str = ""
    app_rate_text: str = "—"
    app_pos_rank_text: str = ""
    chart: RoleDualChart | None = None
    weak_against: tuple[RoleWeakItem, ...] = ()
    atk_logo_uri: str = ""
    def_logo_uri: str = ""
    map_rows: tuple[RoleMapRowItem, ...] = ()
    top_players: tuple[RoleTopPlayerItem, ...] = ()
    recent_matches: tuple[RoleRecentMatchItem, ...] = ()


def _lookup_str(mapping: Mapping[int, str], key: int) -> str:
    return mapping[key] if key in mapping else ""


def _scale_bounds(values: list[float]) -> tuple[float, float]:
    v_min, v_max = min(values), max(values)
    span = v_max - v_min
    if span < 0.12:
        mid = (v_min + v_max) / 2.0
        return mid - 0.10, mid + 0.10
    pad = span * 0.28
    return v_min - pad, v_max + pad


def _build_dual_chart(points: list[DakanuRoleHistoryPoint]) -> RoleDualChart | None:
    if len(points) < 2:
        return None
    width, height = 656, 224
    pad_left, pad_right, pad_top, pad_bottom = 54, 54, 14, 28
    plot_w = width - pad_left - pad_right
    plot_h = height - pad_top - pad_bottom
    axis_y = pad_top + plot_h
    plot_right = pad_left + plot_w

    wr_vals = [point.winRate * 100.0 for point in points]
    app_vals = [point.appearanceRate * 100.0 for point in points]
    wr_min, wr_max = _scale_bounds(wr_vals)
    app_min, app_max = _scale_bounds(app_vals)

    def to_xy(idx: int, val: float, lo: float, hi: float) -> tuple[float, float]:
        x = pad_left + plot_w * idx / (len(points) - 1)
        y = axis_y - ((val - lo) / (hi - lo)) * plot_h
        return x, y

    grid_lines = tuple(
        DualChartGridLine(
            y=f"{axis_y - plot_h * (i / 3.0):.1f}",
            label_y=f"{axis_y - plot_h * (i / 3.0) + 3.5:.1f}",
            left_label=f"{wr_min + (wr_max - wr_min) * (i / 3.0):.2f}%",
            right_label=f"{app_min + (app_max - app_min) * (i / 3.0):.2f}%",
        )
        for i in range(4)
    )

    wr_coords = [to_xy(i, v, wr_min, wr_max) for i, v in enumerate(wr_vals)]
    app_coords = [to_xy(i, v, app_min, app_max) for i, v in enumerate(app_vals)]
    wr_line = " ".join(f"{x:.1f},{y:.1f}" for x, y in wr_coords)
    app_line = " ".join(f"{x:.1f},{y:.1f}" for x, y in app_coords)
    wr_area = f"{wr_coords[0][0]:.1f},{axis_y:.1f} {wr_line} {wr_coords[-1][0]:.1f},{axis_y:.1f}"
    app_area = f"{app_coords[0][0]:.1f},{axis_y:.1f} {app_line} {app_coords[-1][0]:.1f},{axis_y:.1f}"

    if len(points) <= 6:
        tick_indices = list(range(len(points)))
    else:
        step = max(1, (len(points) - 1) // 4)
        tick_indices = list(range(0, len(points), step))
        if tick_indices[-1] != len(points) - 1:
            if len(points) - 1 - tick_indices[-1] < step:
                tick_indices[-1] = len(points) - 1
            else:
                tick_indices.append(len(points) - 1)

    x_ticks: list[DualChartTick] = []
    for idx in tick_indices:
        x = wr_coords[idx][0]
        raw_day = points[idx].day
        label = raw_day[5:].replace("-", "/") if len(raw_day) >= 10 else raw_day
        anchor = "start" if idx == 0 else ("end" if idx == len(points) - 1 else "middle")
        x_ticks.append(DualChartTick(x=f"{x:.1f}", label=label, anchor=anchor))

    return RoleDualChart(
        width=width,
        height=height,
        pad_left=pad_left,
        plot_right=plot_right,
        axis_y=axis_y,
        left_label_x=pad_left - 8,
        right_label_x=plot_right + 8,
        x_label_y=height - 6,
        grid_lines=grid_lines,
        x_ticks=tuple(x_ticks),
        wr_latest=f"{wr_vals[-1]:.2f}%",
        app_latest=f"{app_vals[-1]:.2f}%",
        wr_line=wr_line,
        app_line=app_line,
        wr_area=wr_area,
        app_area=app_area,
        wr_dots=tuple(DualChartDot(cx=f"{x:.1f}", cy=f"{y:.1f}") for x, y in wr_coords[:-1]),
        app_dots=tuple(DualChartDot(cx=f"{x:.1f}", cy=f"{y:.1f}") for x, y in app_coords[:-1]),
        wr_last=DualChartDot(cx=f"{wr_coords[-1][0]:.1f}", cy=f"{wr_coords[-1][1]:.1f}"),
        app_last=DualChartDot(cx=f"{app_coords[-1][0]:.1f}", cy=f"{app_coords[-1][1]:.1f}"),
    )


def _format_relative_time(played_at: int, now_ts: int) -> str:
    if played_at <= 0:
        return "—"
    diff = max(0, now_ts - played_at)
    if diff < 60:
        return "刚刚"
    if diff < 3600:
        return f"{diff // 60} 分钟前"
    if diff < 86400:
        return f"{diff // 3600} 小时前"
    return f"{diff // 86400} 天前"


def _compute_position_ranks(
    board: DakanuRolesRankingBoard,
    role_id: int,
    position_code: int,
) -> tuple[str, str]:
    same_pos = [
        item
        for item in board.entries
        if (meta := resolve_role_meta(item.roleId)) is not None and meta.position_code == position_code
    ]
    if not same_pos:
        return "", ""
    pos_name = resolve_role_meta(role_id)
    label = pos_name.position_name if pos_name is not None else ""
    if not label:
        return "", ""
    wr_ordered = sorted(same_pos, key=lambda item: (item.winRate, item.games), reverse=True)
    app_ordered = sorted(same_pos, key=lambda item: (item.appearanceRate, item.games), reverse=True)
    wr_rank = next((idx for idx, item in enumerate(wr_ordered, start=1) if item.roleId == role_id), 0)
    app_rank = next((idx for idx, item in enumerate(app_ordered, start=1) if item.roleId == role_id), 0)
    wr_text = f"{label}第 {wr_rank} / {len(same_pos)} 名" if wr_rank > 0 else ""
    app_text = f"{label}第 {app_rank} / {len(same_pos)} 名" if app_rank > 0 else ""
    return wr_text, app_text


def _build_weak_items(
    entry: DakanuRolesRankingEntry,
    role_names: Mapping[int, str],
    assets: RoleDetailAssets,
) -> tuple[RoleWeakItem, ...]:
    rows: list[RoleWeakItem] = []
    for weak in entry.weakAgainst[:_WEAK_AGAINST_LIMIT]:
        weak_id = weak.roleId
        weak_name = role_names[weak_id] if weak_id in role_names else f"角色 {weak_id}"
        wm = resolve_role_meta(weak_id)
        rows.append(
            RoleWeakItem(
                portrait=_lookup_str(assets.role_images, weak_id),
                initial=weak_name[0] if weak_name else "?",
                name=weak_name,
                faction_logo=_lookup_str(assets.camp_logos, wm.faction_code) if wm is not None else "",
                faction_name=wm.faction_name if wm is not None else "",
                faction_color=_DARK_FACTION_COLORS[wm.faction_code]
                if wm is not None and wm.faction_code in _DARK_FACTION_COLORS
                else "#cbd5e1",
                position_logo=_lookup_str(assets.position_logos, wm.position_code) if wm is not None else "",
                win_rate_text=f"{weak.winRate * 100:.2f}%",
                bar_pct=f"{min(100.0, max(0.0, weak.winRate * 100.0)):.1f}",
                games_text=f"{weak.games:,}",
            )
        )
    return tuple(rows)


def _build_map_rows(
    board: DakanuRolesRankingBoard,
    role_id: int,
    assets: RoleDetailAssets,
) -> tuple[RoleMapRowItem, ...]:
    ranked_rows: list[tuple[int, RoleMapRowItem]] = []
    for stat in board.mapStats:
        sides_by_key = {side.side: side for side in stat.sides}
        atk_role = (
            next((role for role in sides_by_key["attack"].roles if role.roleId == role_id), None)
            if "attack" in sides_by_key
            else None
        )
        def_role = (
            next((role for role in sides_by_key["defense"].roles if role.roleId == role_id), None)
            if "defense" in sides_by_key
            else None
        )
        total = (atk_role.games if atk_role is not None else 0) + (def_role.games if def_role is not None else 0)
        if total <= 0:
            continue
        info = resolve_map(stat.mapId)
        ranked_rows.append(
            (
                total,
                RoleMapRowItem(
                    map_name=info.name if info is not None else f"地图 {stat.mapId}",
                    map_uri=_lookup_str(assets.map_banners, stat.mapId),
                    atk_has=atk_role is not None,
                    atk_rate_text=f"{atk_role.winRate * 100:.2f}%" if atk_role is not None else "",
                    def_has=def_role is not None,
                    def_rate_text=f"{def_role.winRate * 100:.2f}%" if def_role is not None else "",
                    total_games_text=f"{total:,}",
                ),
            )
        )
    ranked_rows.sort(key=lambda pair: pair[0], reverse=True)
    return tuple(item for _, item in ranked_rows)


def _build_top_players(
    top_players: DakanuRoleTopPlayers | None,
    assets: RoleDetailAssets,
) -> tuple[RoleTopPlayerItem, ...]:
    if top_players is None:
        return ()
    rows: list[RoleTopPlayerItem] = []
    for player in top_players.entries[:_TOP_PLAYERS_LIMIT]:
        if player.segment is not None:
            tier_label, tier_color, tier_idx = tier_display(player.segment)
            tier_uri = _lookup_str(assets.tier_images, tier_idx) if tier_idx > 0 else ""
            tier_text = f"{tier_label} · {player.divisionScore:,}" if player.divisionScore is not None else tier_label
        else:
            tier_text, tier_color, tier_uri = "—", "#94a3b8", ""
        pos = player.position
        rows.append(
            RoleTopPlayerItem(
                position=pos,
                rank_class=f"is-top{pos}" if pos in {1, 2, 3} else "",
                avatar_uri=_lookup_str(assets.avatar_images, player.avatarId),
                initial=player.nickname[0] if player.nickname else "?",
                nickname=player.nickname,
                player_id=player.playerId,
                tier_uri=tier_uri,
                tier_text=tier_text,
                tier_color=tier_color,
                score_text=f"{player.score:.2f}",
                win_rate_text=f"{player.winRate * 100:.1f}%",
                high_wr=player.winRate >= 0.60,
                kda_text=f"{player.kda:.2f}",
                dpr_text=f"{player.damagePerRound:.0f}",
                games_text=f"{player.games:,}",
            )
        )
    return tuple(rows)


def extract_role_recent_room_ids(recent_matches: DakanuRoleRecentMatches | None) -> tuple[str, ...]:
    """按卡片实际渲染行提取近期排位爆破对局 ID 顺序。"""
    if recent_matches is None:
        return ()
    return tuple(match.roomId.strip() for match in recent_matches.matches[:_RECENT_MATCHES_LIMIT] if match.players)


def _build_recent_matches(
    recent_matches: DakanuRoleRecentMatches | None,
    assets: RoleDetailAssets,
    *,
    now_ts: int,
) -> tuple[RoleRecentMatchItem, ...]:
    if recent_matches is None:
        return ()
    rows: list[RoleRecentMatchItem] = []
    for match in recent_matches.matches[:_RECENT_MATCHES_LIMIT]:
        if not match.players:
            continue
        player = match.players[0]
        res_text, res_class = _RESULT_BADGES[player.result] if player.result in _RESULT_BADGES else ("—", "is-draw")
        if player.rankSegment is not None:
            tier_label, tier_color, tier_idx = tier_display(player.rankSegment)
            tier_uri = _lookup_str(assets.tier_images, tier_idx) if tier_idx > 0 else ""
        else:
            tier_label, tier_color, tier_uri = "", "#94a3b8", ""
        info = resolve_map(match.mapId)
        rows.append(
            RoleRecentMatchItem(
                result_text=res_text,
                result_class=res_class,
                map_name=info.name if info is not None else f"地图 {match.mapId}",
                map_uri=_lookup_str(assets.map_banners, match.mapId),
                avatar_uri=_lookup_str(assets.avatar_images, player.avatarId),
                initial=player.nickname[0] if player.nickname else "?",
                nickname=player.nickname,
                tier_label=tier_label,
                tier_color=tier_color,
                tier_uri=tier_uri,
                score_text=f"{player.myScore} : {player.opponentScore}",
                kda_text=f"{player.kills} / {player.deaths} / {player.assists}",
                dmg_text=f"{player.damage:,}",
                time_text=_format_relative_time(match.playedAt, now_ts),
            )
        )
    return tuple(rows)


def _build_role_detail_context(
    board: DakanuRolesRankingBoard,
    entry: DakanuRolesRankingEntry,
    role_names: Mapping[int, str],
    history: DakanuRoleHistory | None,
    top_players: DakanuRoleTopPlayers | None,
    recent_matches: DakanuRoleRecentMatches | None,
    assets: RoleDetailAssets,
    *,
    now_ts: int | None = None,
) -> RoleDetailTemplateContext:
    role_id = entry.roleId
    role_name = role_names[role_id] if role_id in role_names else f"角色 {role_id}"
    meta = resolve_role_meta(role_id)
    win_pos_rank, app_pos_rank = _compute_position_ranks(
        board,
        role_id,
        meta.position_code if meta is not None else 0,
    )
    resolved_now = now_ts if now_ts is not None else int(time.time())
    return RoleDetailTemplateContext(
        role_name=role_name,
        role_desc=resolve_role_desc(role_id),
        day_text=board.day,
        fullbody_uri=assets.fullbody_uri,
        portrait_uri=assets.portrait_uri,
        faction_logo=_lookup_str(assets.camp_logos, meta.faction_code) if meta is not None else "",
        faction_name=meta.faction_name if meta is not None else "",
        faction_color=_DARK_FACTION_COLORS[meta.faction_code]
        if meta is not None and meta.faction_code in _DARK_FACTION_COLORS
        else "#e2e8f0",
        faction_glow=_DARK_FACTION_GLOWS[meta.faction_code]
        if meta is not None and meta.faction_code in _DARK_FACTION_GLOWS
        else "rgba(58, 65, 76, 0.35)",
        position_logo=_lookup_str(assets.position_logos, meta.position_code) if meta is not None else "",
        position_name=meta.position_name if meta is not None else "",
        win_rate_text=f"{entry.winRate * 100:.2f}%",
        win_pos_rank_text=win_pos_rank,
        app_rate_text=f"{entry.appearanceRate * 100:.2f}%",
        app_pos_rank_text=app_pos_rank,
        chart=_build_dual_chart(history.points) if history is not None else None,
        weak_against=_build_weak_items(entry, role_names, assets),
        atk_logo_uri=assets.atk_logo_uri,
        def_logo_uri=assets.def_logo_uri,
        map_rows=_build_map_rows(board, role_id, assets),
        top_players=_build_top_players(top_players, assets),
        recent_matches=_build_recent_matches(recent_matches, assets, now_ts=resolved_now),
    )


def render_role_detail_html(
    board: DakanuRolesRankingBoard,
    entry: DakanuRolesRankingEntry,
    role_names: Mapping[int, str],
    history: DakanuRoleHistory | None,
    top_players: DakanuRoleTopPlayers | None,
    recent_matches: DakanuRoleRecentMatches | None,
    assets: RoleDetailAssets,
    *,
    now_ts: int | None = None,
) -> str:
    """生成超弦体数据详情完整 HTML 文档。"""
    context = _build_role_detail_context(
        board,
        entry,
        role_names,
        history,
        top_players,
        recent_matches,
        assets,
        now_ts=now_ts,
    )
    return render_template("role_detail_card.html", context)


async def render_role_detail_card(
    board: DakanuRolesRankingBoard,
    entry: DakanuRolesRankingEntry,
    role_names: Mapping[int, str],
    history: DakanuRoleHistory | None,
    top_players: DakanuRoleTopPlayers | None,
    recent_matches: DakanuRoleRecentMatches | None,
    assets: RoleDetailAssets,
    *,
    now_ts: int | None = None,
) -> bytes:
    """把超弦体数据详情渲染成 PNG 卡片。"""
    context = _build_role_detail_context(
        board,
        entry,
        role_names,
        history,
        top_players,
        recent_matches,
        assets,
        now_ts=now_ts,
    )
    return await render_card(
        "role_detail_card.html",
        context,
        width=CARD_WIDTH,
        default_font_size=14,
    )
