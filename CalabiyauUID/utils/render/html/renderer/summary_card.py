"""战绩总览静态卡片。"""

import math
import asyncio
from datetime import datetime
from dataclasses import field, dataclass
from collections.abc import Mapping

from ..render import CARD_WIDTH, CardTemplateContext, render_card, render_template
from .matches_card import MatchCardItem, MatchCardAssets, build_match_card_item
from ....helper.maps import ROLE_POSITIONS, resolve_role_meta, get_role_display_names
from ....helper.assets import read_svg_path_data, local_position_icon, read_ui_texture_data_uri
from ....helper.recent_matches import MatchView
from ....api.dakanu.models.match import DakanuMatch
from ....api.dakanu.models.player import (
    DakanuMode,
    DakanuRole,
    DakanuMedal,
    DakanuRival,
    DakanuPlayer,
    DakanuTeamUp,
    DakanuLeisure,
    DakanuProfile,
    DakanuSummary,
    DakanuPresence,
)

SUMMARY_CARD_WIDTH = 1200

_TREND_POINTS = 20
_RECENT_FORM_LIMIT = 20
_ACTIVITY_HOURS_LIMIT = 100
_SEASON_RECENT_MATCHES_LIMIT = 5

_TREND_WIDTH = 576.0
_TREND_HEIGHT = 224.0
_TREND_PAD_LEFT = 48.0
_TREND_PAD_RIGHT = 18.0
_TREND_PAD_TOP = 32.0
_TREND_PAD_BOTTOM = 46.0
_TREND_PLOT_WIDTH = _TREND_WIDTH - _TREND_PAD_LEFT - _TREND_PAD_RIGHT
_TREND_PLOT_HEIGHT = _TREND_HEIGHT - _TREND_PAD_TOP - _TREND_PAD_BOTTOM
_TREND_AXIS_Y = _TREND_PAD_TOP + _TREND_PLOT_HEIGHT

_PRESENCE_LABELS: dict[str, str] = {
    "online": "在线",
    "away": "离开",
    "busy": "忙碌",
    "invisible": "隐身",
    "offline": "离线",
}

_TIERS = (
    ("至纯物质", 1, 3, ("III", "II", "I"), "#6c7178", 1),
    ("升格分子", 4, 6, ("III", "II", "I"), "#c07a52", 2),
    ("虚空原子", 7, 10, ("IV", "III", "II", "I"), "#9aa7b5", 3),
    ("聚变质子", 11, 14, ("IV", "III", "II", "I"), "#d0a63c", 4),
    ("自由中子", 15, 18, ("IV", "III", "II", "I"), "#28b3a4", 5),
    ("束缚电子", 19, 23, ("V", "IV", "III", "II", "I"), "#3f8fd6", 6),
    ("禁闭夸克", 24, 28, ("V", "IV", "III", "II", "I"), "#9b5cd6", 7),
    ("无限超弦", 29, 29, (), "#d94a44", 8),
    ("奇点", 30, 30, (), "#d84a4a", 9),
)

_DARK_TIER_COLORS: dict[int, str] = {
    1: "#b4bcc8",
    2: "#e09a72",
    3: "#bcc8d6",
    4: "#f0c659",
    5: "#4dd8c8",
    6: "#6cb4f5",
    7: "#c084fc",
    8: "#ff7b7b",
    9: "#ff7b7b",
}

_DARK_CHALLENGE_COLORS: dict[int, str] = {
    1: "#d49472",
    2: "#cbd2dc",
    3: "#f0c659",
    4: "#e8e4de",
    5: "#68cc7c",
    6: "#72c4ec",
    7: "#c084fc",
    8: "#ff7b7b",
    9: "#f0c63d",
}

_FACTION_STYLE_CLASSES: dict[int, str] = {
    1: "is-pus",
    2: "is-scissors",
    4: "is-urbino",
}

_CAMP_TEXTURE_FILES: tuple[tuple[int, str], ...] = (
    (1, "camp_1.png"),
    (2, "camp_2.png"),
    (4, "camp_4.png"),
)

_POSITION_CODES: tuple[int, ...] = (1, 2, 3, 4, 6)

_CHALLENGE_TABLE: tuple[tuple[int, str, str, int, int, tuple[tuple[str, int, int, int], ...]], ...] = (
    (
        1,
        "青铜",
        "#b97859",
        0,
        1099,
        (("V", 0, 199, 40), ("IV", 200, 399, 40), ("III", 400, 599, 40), ("II", 600, 799, 40), ("I", 800, 1099, 60)),
    ),
    (
        2,
        "白银",
        "#b8bcc4",
        1100,
        2749,
        (
            ("V", 1100, 1399, 60),
            ("IV", 1400, 1699, 60),
            ("III", 1700, 1999, 60),
            ("II", 2000, 2299, 60),
            ("I", 2300, 2749, 90),
        ),
    ),
    (
        3,
        "黄金",
        "#d5ab50",
        2750,
        5199,
        (
            ("V", 2750, 3199, 90),
            ("IV", 3200, 3649, 90),
            ("III", 3650, 4099, 90),
            ("II", 4100, 4549, 90),
            ("I", 4550, 5199, 130),
        ),
    ),
    (
        4,
        "铂金",
        "#e2ddd7",
        5200,
        8699,
        (
            ("V", 5200, 5849, 130),
            ("IV", 5850, 6499, 130),
            ("III", 6500, 7149, 130),
            ("II", 7150, 7799, 130),
            ("I", 7800, 8699, 180),
        ),
    ),
    (
        5,
        "翡翠",
        "#59a968",
        8700,
        13449,
        (
            ("V", 8700, 9599, 180),
            ("IV", 9600, 10499, 180),
            ("III", 10500, 11399, 180),
            ("II", 11400, 12299, 180),
            ("I", 12300, 13449, 230),
        ),
    ),
    (
        6,
        "钻石",
        "#68b5dc",
        13450,
        19499,
        (
            ("V", 13450, 14599, 230),
            ("IV", 14600, 15749, 230),
            ("III", 15750, 16899, 230),
            ("II", 16900, 18049, 230),
            ("I", 18050, 19499, 290),
        ),
    ),
    (
        7,
        "大师",
        "#a35ed3",
        19500,
        27099,
        (
            ("V", 19500, 20949, 290),
            ("IV", 20950, 22399, 290),
            ("III", 22400, 23849, 290),
            ("II", 23850, 25299, 290),
            ("I", 25300, 27099, 360),
        ),
    ),
    (
        8,
        "传奇",
        "#d65358",
        27100,
        36099,
        (
            ("V", 27100, 28899, 360),
            ("IV", 28900, 30699, 360),
            ("III", 30700, 32499, 360),
            ("II", 32500, 34299, 360),
            ("I", 34300, 36099, 360),
        ),
    ),
    (9, "王者", "#d7b15c", 36100, 10**9, ()),
)


@dataclass(frozen=True)
class SummaryUiTextures:
    combat_center: str = ""
    combat_winrate: str = ""
    combat_kills: str = ""
    combat_damage: str = ""
    combat_kd: str = ""
    combat_headshot: str = ""
    combat_avg_kill: str = ""
    icon_like: str = ""
    camp_logos: Mapping[int, str] = field(default_factory=dict)
    position_paths: Mapping[int, str] = field(default_factory=dict)


_CACHED_UI_TEXTURES: SummaryUiTextures | None = None


async def load_summary_ui_textures() -> SummaryUiTextures:
    """异步加载并缓存 resources/assets/ui/ 与 factions/ 下的静态 UI 纹理。"""
    global _CACHED_UI_TEXTURES
    if _CACHED_UI_TEXTURES is not None:
        return _CACHED_UI_TEXTURES

    (
        combat_center,
        combat_winrate,
        combat_kills,
        combat_damage,
        combat_kd,
        combat_headshot,
        combat_avg_kill,
        icon_like,
    ) = await asyncio.gather(
        read_ui_texture_data_uri("combat_center.png"),
        read_ui_texture_data_uri("combat_winrate.png"),
        read_ui_texture_data_uri("combat_kills.png"),
        read_ui_texture_data_uri("combat_damage.png"),
        read_ui_texture_data_uri("combat_kd.png"),
        read_ui_texture_data_uri("combat_headshot.png"),
        read_ui_texture_data_uri("combat_avg_kill.png"),
        read_ui_texture_data_uri("icon_like.png"),
    )
    camp_values = await asyncio.gather(*(read_ui_texture_data_uri(name) for _, name in _CAMP_TEXTURE_FILES))
    pos_values = await asyncio.gather(*(read_svg_path_data(local_position_icon(code)) for code in _POSITION_CODES))
    camp_logos = {code: uri for (code, _), uri in zip(_CAMP_TEXTURE_FILES, camp_values) if uri}
    position_paths = {code: path_d for code, path_d in zip(_POSITION_CODES, pos_values) if path_d}
    loaded = SummaryUiTextures(
        combat_center=combat_center,
        combat_winrate=combat_winrate,
        combat_kills=combat_kills,
        combat_damage=combat_damage,
        combat_kd=combat_kd,
        combat_headshot=combat_headshot,
        combat_avg_kill=combat_avg_kill,
        icon_like=icon_like,
        camp_logos=camp_logos,
        position_paths=position_paths,
    )
    if combat_center and camp_logos and position_paths:
        _CACHED_UI_TEXTURES = loaded
    return loaded


@dataclass(frozen=True)
class SummaryAssets:
    avatar: str
    tier_icon: str
    top_tier_icon: str
    challenge_icon: str
    baseplate: str
    frame: str
    role_images: Mapping[int, str]
    clan_name: str
    leisure: DakanuLeisure | None
    avatar_frame: str = ""
    tier_icons: Mapping[int, str] = field(default_factory=dict)
    medal_images: Mapping[int, str] = field(default_factory=dict)
    avatar_images: Mapping[int, str] = field(default_factory=dict)
    map_images: Mapping[str, str] = field(default_factory=dict)
    recent_match_views: tuple[MatchView, ...] = ()
    is_season_view: bool = False
    ui_textures: SummaryUiTextures | None = None


@dataclass(frozen=True)
class EmptySummaryTemplateContext(CardTemplateContext):
    message: str = ""


@dataclass(frozen=True)
class ChallengeBlock:
    icon: str
    name: str
    color: str
    score: int
    win_rate: str
    star: int
    has_detail: bool
    progress_label: str
    progress_text: str
    progress_pct: str


@dataclass(frozen=True)
class MedalItem:
    image: str
    left_pct: str
    top_pct: str
    width_pct: str
    transform: str


@dataclass(frozen=True)
class RankedStripBlock:
    rounds: int
    wins: int
    win_rate: str
    kda: str
    kd: str
    round_avg_damage: str


@dataclass(frozen=True)
class RecentRoleItem:
    image: str
    name: str
    record_text: str
    win_rate: str
    kda: str


@dataclass(frozen=True)
class PositionDistItem:
    name: str
    count: int
    bar_pct: str


@dataclass(frozen=True)
class RecentFormBlock:
    has_data: bool
    games: int
    wins: int
    losses: int
    draws: int
    win_rate_pct: int
    win_rate_text: str
    avg_kda_line: str
    kda_ratio: str
    kill_participation: str
    top_roles: tuple[RecentRoleItem, ...]
    positions: tuple[PositionDistItem, ...]


@dataclass(frozen=True)
class HourCellItem:
    hour_label: str
    level: int


@dataclass(frozen=True)
class ActivityHoursBlock:
    has_data: bool
    sample_count: int
    peak_text: str
    morning_cells: tuple[HourCellItem, ...]
    afternoon_cells: tuple[HourCellItem, ...]


@dataclass(frozen=True)
class RelationshipItem:
    avatar: str
    initial: str
    nickname: str
    meta_text: str
    win_rate: str


@dataclass(frozen=True)
class TrendDot:
    x: str
    y: str


@dataclass(frozen=True)
class TrendGridLine:
    y: str
    label_y: str
    label: str
    show_label: bool = True


@dataclass(frozen=True)
class TrendXTick:
    x: str
    y1: str
    y2: str
    left_pct: str
    top_pct: str
    label: str


@dataclass(frozen=True)
class TrendExtrema:
    line_y: str
    cx: str
    cy: str
    label_y: str
    val_text: str
    show_label: bool = True


@dataclass(frozen=True)
class TrendBlock:
    has_chart: bool
    chart_width: str
    chart_height: str
    pad_left: str
    pad_top: str
    plot_right: str
    axis_y: str
    grid_lines: tuple[TrendGridLine, ...]
    x_ticks: tuple[TrendXTick, ...]
    area_points: str
    line_points: str
    dots: tuple[TrendDot, ...]
    max_extrema: TrendExtrema | None
    min_extrema: TrendExtrema | None
    match_count: int
    tier_icon: str
    tier_display: str
    tier_color: str
    range_low_icon: str
    range_low_label: str
    range_low_color: str
    range_high_icon: str
    range_high_label: str
    range_high_color: str
    range_same: bool
    net_class: str
    net_text: str
    wins: int
    losses: int
    draws: int


@dataclass(frozen=True)
class RoleItem:
    image: str
    name: str
    faction_name: str
    faction_cls: str
    faction_logo: str
    position_name: str
    position_svg_path: str
    win_rate: str
    count: int
    kd: str
    avg_damage: str
    max_kill: int


@dataclass(frozen=True)
class ModeItem:
    label: str
    rounds: int
    win_rate: str
    kd: str
    avg_damage: str
    round_avg_damage: str
    avg_kill: str
    headshot_rate: str
    mvp_rate: str


@dataclass(frozen=True)
class SummaryTemplateContext(CardTemplateContext):
    nickname: str = ""
    uid: str = ""
    season: str = ""
    is_season_view: bool = False
    avatar: str = ""
    avatar_frame: str = ""
    region_label: str = ""
    presence_text: str = ""
    presence_online: bool = False
    clan_name: str = ""
    level: int = 0
    laud: int = 0
    previous_names: str = "无"
    like_count: int = 0
    tier_icon: str = ""
    cur_tier_display: str = ""
    cur_tier_color: str = ""
    cur_rank_pos_tag: str = ""
    season_top_icon: str = ""
    season_top_display: str = ""
    season_top_color: str = ""
    historical_season: int = 0
    top_tier_icon: str = ""
    hist_top_display: str = ""
    hist_top_color: str = ""
    challenge: ChallengeBlock | None = None
    baseplate: str = ""
    frame: str = ""
    medals: tuple[MedalItem, ...] = ()
    rounds: int = 0
    wins: int = 0
    losses: int = 0
    win_rate_text: str = ""
    kills: int = 0
    deaths: int = 0
    assists: int = 0
    kd_text: str = ""
    kda_text: str = ""
    total_damage: str = ""
    avg_damage: str = ""
    round_avg_damage: str = ""
    avg_kill: str = ""
    avg_death: str = ""
    avg_assist: str = ""
    headshot_rate: str = ""
    mvp_rate: str = ""
    mvp_count: int = 0
    ranked_strip: RankedStripBlock | None = None
    recent_form: RecentFormBlock | None = None
    trend: TrendBlock | None = None
    activity_hours: ActivityHoursBlock | None = None
    roles: tuple[RoleItem, ...] = ()
    modes: tuple[ModeItem, ...] = ()
    recent_matches: tuple[MatchCardItem, ...] = ()
    team_ups: tuple[RelationshipItem, ...] = ()
    rivals: tuple[RelationshipItem, ...] = ()
    ui_combat_center: str = ""
    ui_combat_winrate: str = ""
    ui_combat_kills: str = ""
    ui_combat_damage: str = ""
    ui_combat_kd: str = ""
    ui_combat_headshot: str = ""
    ui_combat_avg_kill: str = ""
    ui_icon_like: str = ""


def _tier(segment: int) -> tuple[str, str, str]:
    for name, start, end, divisions, color, tier_idx in _TIERS:
        if start <= segment <= end:
            division = divisions[segment - start] if divisions else ""
            label = f"{name} {division}" if division else name
            return label, color, str(tier_idx)
    return "未定级", "#94a3b8", ""


def tier_display(segment: int) -> tuple[str, str, int]:
    """返回段位展示名、主题色与图标编号；未定级时图标编号为 0。"""
    label, color, index_text = _tier(segment)
    return label, color, int(index_text) if index_text else 0


def tier_index(segment: int) -> int:
    """按段位返回素材目录里的段位图标编号；未定级返回 0。"""
    _, _, idx_text = _tier(segment)
    return int(idx_text) if idx_text else 0


def _dark_tier_color(tier_idx: int, fallback: str) -> str:
    return _DARK_TIER_COLORS[tier_idx] if tier_idx in _DARK_TIER_COLORS else fallback


def _format_rank_title(segment: int, score: int, pos: int | None = None) -> tuple[str, str]:
    """29 段以上把段位分或排名直接拼在段位名后，其余保留罗马数字小段位。"""
    label, color, idx = tier_display(segment)
    bright_color = _dark_tier_color(idx, color)
    if segment >= 29:
        if score > 0:
            return f"{label} {score}", bright_color
        if pos is not None and pos > 0:
            return f"{label} #{pos}", bright_color
    return label, bright_color


def challenge_tier_index(segment: int) -> int:
    """挑战赛段位图标编号；段位范围 1..41。"""
    if segment < 1 or segment > 41:
        return 0
    return min(9, ((segment - 1) // 5) + 1)


def challenge_tier_display(segment: int) -> tuple[str, str, int]:
    """返回挑战赛段位名、主题色与图标编号；范围外返回空串与 0。"""
    tiers = (
        ("青铜", "#b97859", ("V", "IV", "III", "II", "I")),
        ("白银", "#b8bcc4", ("V", "IV", "III", "II", "I")),
        ("黄金", "#d5ab50", ("V", "IV", "III", "II", "I")),
        ("铂金", "#e2ddd7", ("V", "IV", "III", "II", "I")),
        ("翡翠", "#59a968", ("V", "IV", "III", "II", "I")),
        ("钻石", "#68b5dc", ("V", "IV", "III", "II", "I")),
        ("大师", "#a35ed3", ("V", "IV", "III", "II", "I")),
        ("传奇", "#d65358", ("V", "IV", "III", "II", "I")),
        ("王者", "#d7b15c", ()),
    )
    if segment < 1 or segment > 41:
        return "", "", 0
    tier_idx = min(9, ((segment - 1) // 5) + 1)
    name, color, divisions = tiers[tier_idx - 1]
    if not divisions:
        return name, color, tier_idx
    div_idx = (segment - 1) % 5
    return f"{name} {divisions[div_idx]}", color, tier_idx


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _num(value: float, digits: int = 0) -> str:
    if digits == 0:
        return f"{value:,.0f}"
    return f"{value:,.{digits}f}"


def _score_to_segment(score: int) -> int:
    if score <= 0:
        return 0
    if score >= 2800:
        return 29
    return min(28, max(1, math.ceil(score / 100.0)))


def _challenge_segment_from_score(score: int) -> int:
    if score < 0:
        return 0
    seg = 1
    for _, _, _, t_from, t_to, divisions in _CHALLENGE_TABLE:
        if not divisions:
            if score >= t_from:
                return seg
            continue
        if t_from <= score <= t_to:
            for idx, (_, d_from, d_to, _) in enumerate(divisions):
                if d_from <= score <= d_to:
                    return seg + idx
        seg += len(divisions)
    return 41 if score >= 36100 else 0


def resolve_challenge_tier(leisure: DakanuLeisure | None, presence: DakanuPresence | None) -> int:
    """按挑战赛档案或在线状态兜底计算挑战赛图标编号；无数据时返回 0。"""
    if leisure is not None and leisure.segment is not None:
        seg = leisure.segment
        if 1 <= seg <= 41:
            return challenge_tier_index(seg)
    if presence is not None:
        if presence.leisureSegment is not None:
            idx = challenge_tier_index(presence.leisureSegment)
            if idx > 0:
                return idx
        if presence.leisureScore is not None:
            seg = _challenge_segment_from_score(presence.leisureScore)
            return challenge_tier_index(seg)
    return 0


def extract_medal_ids(player: DakanuPlayer) -> list[int]:
    """提取玩家基板佩戴的勋章 ID（按出现顺序去重）。"""
    medal_ids: list[int] = []
    seen: set[int] = set()
    for item in player.medals:
        if isinstance(item, int):
            medal_id = item
        elif isinstance(item, DakanuMedal) and item.id is not None:
            medal_id = item.id
        else:
            continue
        if medal_id > 0 and medal_id not in seen:
            seen.add(medal_id)
            medal_ids.append(medal_id)
    return medal_ids


def _trend_matches(profile: DakanuProfile) -> list[DakanuMatch]:
    matches = [match for match in profile.matches if "RANK" in match.mode and match.divisionScore is not None][
        :_TREND_POINTS
    ]
    if matches:
        return list(reversed(matches))
    history = [match for match in profile.historyMatches if "RANK" in match.mode and match.divisionScore is not None][
        :_TREND_POINTS
    ]
    return list(reversed(history))


def collect_summary_tier_indices(profile: DakanuProfile, *, is_season_view: bool = False) -> list[int]:
    """收集战绩总览卡片需要加载的全部段位图标编号（去重保序）。"""
    indices: list[int] = []

    def _add(segment: int) -> None:
        idx = tier_index(segment)
        if idx > 0 and idx not in indices:
            indices.append(idx)

    _add(profile.rank.segment)
    _add(max(profile.rank.topSegment, profile.rank.segment))
    _add(profile.rank.historicalSegment)
    if not is_season_view:
        matches = _trend_matches(profile)
        scores = [match.divisionScore for match in matches if match.divisionScore is not None]
        if len(scores) >= 2:
            _add(_score_to_segment(min(scores)))
            _add(_score_to_segment(max(scores)))
    return indices


def _resolve_tier_icon(tier_idx: int, assets: SummaryAssets) -> str:
    if tier_idx <= 0:
        return ""
    if tier_idx in assets.tier_icons and assets.tier_icons[tier_idx]:
        return assets.tier_icons[tier_idx]
    return ""


def _build_trend(profile: DakanuProfile, assets: SummaryAssets) -> TrendBlock:
    matches = _trend_matches(profile)
    rank = profile.rank
    scores = [match.divisionScore for match in matches if match.divisionScore is not None]
    net = scores[-1] - scores[0] if len(scores) >= 2 else 0
    wins = sum(1 for match in matches if match.result == "win")
    losses = sum(1 for match in matches if match.result == "lose")
    draws = sum(1 for match in matches if match.result == "draw")
    cur_tier_display, cur_tier_color = _format_rank_title(rank.segment, rank.divisionScore)
    net_class = "is-up" if net >= 0 else "is-down"
    net_text = f"+{net}" if net >= 0 else str(net)

    has_chart = len(matches) >= 2 and len(scores) >= 2
    if not has_chart:
        return TrendBlock(
            has_chart=False,
            chart_width=f"{_TREND_WIDTH:.0f}",
            chart_height=f"{_TREND_HEIGHT:.0f}",
            pad_left=f"{_TREND_PAD_LEFT:.1f}",
            pad_top=f"{_TREND_PAD_TOP:.1f}",
            plot_right=f"{_TREND_WIDTH - _TREND_PAD_RIGHT:.1f}",
            axis_y=f"{_TREND_AXIS_Y:.1f}",
            grid_lines=(),
            x_ticks=(),
            area_points="",
            line_points="",
            dots=(),
            max_extrema=None,
            min_extrema=None,
            match_count=len(matches),
            tier_icon=assets.tier_icon,
            tier_display=cur_tier_display,
            tier_color=cur_tier_color,
            range_low_icon="",
            range_low_label="—",
            range_low_color="#ffffff",
            range_high_icon="",
            range_high_label="—",
            range_high_color="#ffffff",
            range_same=True,
            net_class=net_class,
            net_text=net_text,
            wins=wins,
            losses=losses,
            draws=draws,
        )

    raw_min = float(min(scores))
    raw_max = float(max(scores))
    span = raw_max - raw_min
    margin = max(10.0, span * 0.16)
    y_min = max(0.0, math.floor((raw_min - margin) / 10.0) * 10.0)
    y_max = math.ceil((raw_max + margin) / 10.0) * 10.0
    if y_max <= y_min:
        y_max = y_min + 20.0
    y_span = y_max - y_min

    coords: list[tuple[int, int, float, float]] = []
    count = len(matches)
    for index, match in enumerate(matches):
        score = match.divisionScore
        if score is None:
            continue
        x_pos = _TREND_PAD_LEFT + index * (_TREND_PLOT_WIDTH / max(1, count - 1))
        y_pos = _TREND_PAD_TOP + _TREND_PLOT_HEIGHT * (1.0 - (float(score) - y_min) / y_span)
        coords.append((match.playedAt, score, x_pos, y_pos))

    _, max_val, max_x, max_y = max(coords, key=lambda item: item[1])
    _, min_val, min_x, min_y = min(coords, key=lambda item: item[1])
    min_show_label = abs(min_y - max_y) >= 12.0

    # 隐藏距最高/最低水平线过近的灰色刻度，避免左侧数字重叠
    grid_lines: list[TrendGridLine] = []
    for idx in range(5):
        frac = idx / 4.0
        val = y_min + y_span * frac
        yy = _TREND_PAD_TOP + _TREND_PLOT_HEIGHT * (1.0 - frac)
        too_close = abs(yy - max_y) < 13.0 or (min_show_label and abs(yy - min_y) < 13.0)
        grid_lines.append(
            TrendGridLine(
                y=f"{yy:.1f}",
                label_y=f"{yy + 4.0:.1f}",
                label=f"{val:.0f}",
                show_label=not too_close,
            )
        )

    day_set = {datetime.fromtimestamp(at).strftime("%Y-%m-%d") for at, _, _, _ in coords}
    tick_fmt = "%H:%M" if len(day_set) <= 1 else "%m-%d"
    if len(coords) <= 10:
        tick_indices = list(range(len(coords)))
    else:
        tick_indices = sorted({round(i * (len(coords) - 1) / 9) for i in range(10)})
    x_ticks: list[TrendXTick] = []
    for ci in tick_indices:
        at, _, xx, _ = coords[ci]
        cx = xx + 2.0 - 20.0
        cy = _TREND_AXIS_Y + 8.0 + 18.0
        x_ticks.append(
            TrendXTick(
                x=f"{xx:.1f}",
                y1=f"{_TREND_AXIS_Y:.1f}",
                y2=f"{_TREND_AXIS_Y + 4.0:.1f}",
                left_pct=f"{cx / _TREND_WIDTH * 100.0:.2f}",
                top_pct=f"{cy / _TREND_HEIGHT * 100.0:.2f}",
                label=datetime.fromtimestamp(at).strftime(tick_fmt),
            )
        )

    line_points = " ".join(f"{x:.1f},{y:.1f}" for _, _, x, y in coords)
    area_points = f"{coords[0][2]:.1f},{_TREND_AXIS_Y:.1f} " + line_points + f" {coords[-1][2]:.1f},{_TREND_AXIS_Y:.1f}"
    dots = tuple(TrendDot(x=f"{x:.1f}", y=f"{y:.1f}") for _, _, x, y in coords)

    low_lbl, low_col, low_idx = tier_display(_score_to_segment(int(raw_min)))
    high_lbl, high_col, high_idx = tier_display(_score_to_segment(int(raw_max)))
    range_low_icon = _resolve_tier_icon(low_idx, assets)
    range_high_icon = _resolve_tier_icon(high_idx, assets)

    return TrendBlock(
        has_chart=True,
        chart_width=f"{_TREND_WIDTH:.0f}",
        chart_height=f"{_TREND_HEIGHT:.0f}",
        pad_left=f"{_TREND_PAD_LEFT:.1f}",
        pad_top=f"{_TREND_PAD_TOP:.1f}",
        plot_right=f"{_TREND_WIDTH - _TREND_PAD_RIGHT:.1f}",
        axis_y=f"{_TREND_AXIS_Y:.1f}",
        grid_lines=tuple(grid_lines),
        x_ticks=tuple(x_ticks),
        area_points=area_points,
        line_points=line_points,
        dots=dots,
        max_extrema=TrendExtrema(
            line_y=f"{max_y:.1f}",
            cx=f"{max_x:.1f}",
            cy=f"{max_y:.1f}",
            label_y=f"{max_y + 4.0:.1f}",
            val_text=str(max_val),
            show_label=True,
        ),
        min_extrema=TrendExtrema(
            line_y=f"{min_y:.1f}",
            cx=f"{min_x:.1f}",
            cy=f"{min_y:.1f}",
            label_y=f"{min_y + 4.0:.1f}",
            val_text=str(min_val),
            show_label=min_show_label,
        ),
        match_count=len(coords),
        tier_icon=assets.tier_icon,
        tier_display=cur_tier_display,
        tier_color=cur_tier_color,
        range_low_icon=range_low_icon,
        range_low_label=low_lbl,
        range_low_color=_dark_tier_color(low_idx, low_col),
        range_high_icon=range_high_icon,
        range_high_label=high_lbl,
        range_high_color=_dark_tier_color(high_idx, high_col),
        range_same=low_lbl == high_lbl,
        net_class=net_class,
        net_text=net_text,
        wins=wins,
        losses=losses,
        draws=draws,
    )


def render_empty_summary_html(message: str) -> str:
    """没有本地战绩时显示的最小卡片，避免输出空图片。"""
    return render_template(
        "empty_summary_card.html",
        EmptySummaryTemplateContext(message=message),
    )


async def render_empty_summary_card(message: str) -> bytes:
    """把空战绩提示渲染成 PNG 卡片。"""
    return await render_card(
        "empty_summary_card.html",
        EmptySummaryTemplateContext(message=message),
        width=CARD_WIDTH,
        default_font_size=15,
    )


def _build_role_item(role: DakanuRole, image: str, ui: SummaryUiTextures) -> RoleItem:
    meta = resolve_role_meta(role.roleId)
    faction_code = meta.faction_code if meta is not None else 0
    pos_code = meta.position_code if meta is not None else 0
    faction_cls = _FACTION_STYLE_CLASSES[faction_code] if faction_code in _FACTION_STYLE_CLASSES else ""
    faction_logo = ui.camp_logos[faction_code] if faction_code in ui.camp_logos else ""
    pos_path = ui.position_paths[pos_code] if pos_code in ui.position_paths else ""
    return RoleItem(
        image=image,
        name=role.name,
        faction_name=meta.faction_name if meta is not None else "",
        faction_cls=faction_cls,
        faction_logo=faction_logo,
        position_name=meta.position_name if meta is not None else "",
        position_svg_path=pos_path,
        win_rate=_pct(role.winRate),
        count=role.count,
        kd=f"{role.kd:.2f}",
        avg_damage=_num(role.avgDamage),
        max_kill=role.maxKill,
    )


def _build_mode_item(mode: DakanuMode) -> ModeItem:
    return ModeItem(
        label=mode.label,
        rounds=mode.rounds,
        win_rate=_pct(mode.winRate),
        kd=f"{mode.kd:.2f}",
        avg_damage=_num(mode.avgDamage),
        round_avg_damage=f"{mode.roundAveDamage:.1f}",
        avg_kill=f"{mode.avgKill:.2f}",
        headshot_rate=_pct(mode.headshotRate),
        mvp_rate=_pct(mode.mvpRate),
    )


def _build_challenge_block(assets: SummaryAssets, presence: DakanuPresence | None) -> ChallengeBlock | None:
    leisure = assets.leisure
    score = 0
    segment = 0
    has_detail = False
    win_rate = 0.0
    star = 0
    star_score = 0
    if leisure is not None:
        if leisure.score is not None:
            score = leisure.score
        if leisure.segment is not None:
            segment = leisure.segment
        if leisure.star is not None:
            star = leisure.star
        if leisure.starScore is not None:
            star_score = leisure.starScore
        if leisure.winRate is not None:
            win_rate = float(leisure.winRate)
        has_detail = leisure.battles is not None
    elif assets.is_season_view or presence is None:
        return None
    else:
        if presence.leisureScore is not None:
            score = presence.leisureScore
        if presence.leisureSegment is not None:
            segment = presence.leisureSegment
        if presence.stars is not None:
            star = presence.stars

    if segment <= 0 and score > 0:
        segment = _challenge_segment_from_score(score)
    if segment < 1 or segment > 41:
        return None

    challenge_name, challenge_color, tier_idx = challenge_tier_display(segment)
    if not challenge_name:
        return None
    bright_color = _DARK_CHALLENGE_COLORS[tier_idx] if tier_idx in _DARK_CHALLENGE_COLORS else challenge_color
    tier_entry = _CHALLENGE_TABLE[tier_idx - 1]
    divisions = tier_entry[5]
    if not divisions:
        progress_label = "最高段位"
        progress_text = f"{_num(score)} 分"
        progress_pct = "100"
    else:
        _, d_from, d_to, req_stars = divisions[(segment - 1) % 5]
        if leisure is not None and leisure.starScore is not None:
            progress_label = "星级进展"
            progress_text = f"{star_score} / {req_stars}"
            progress_pct = str(max(0, min(100, round(star_score / max(1, req_stars) * 100))))
        else:
            progress_label = "段位分进度"
            progress_text = f"{_num(score)} / {_num(d_to + 1)}"
            progress_pct = str(max(0, min(100, round((score - d_from) / max(1, d_to - d_from + 1) * 100))))
    return ChallengeBlock(
        icon=assets.challenge_icon,
        name=challenge_name,
        color=bright_color,
        score=score,
        win_rate=_pct(win_rate),
        star=star,
        has_detail=has_detail,
        progress_label=progress_label,
        progress_text=progress_text,
        progress_pct=progress_pct,
    )


def _build_medals(player: DakanuPlayer, medal_images: Mapping[int, str]) -> tuple[MedalItem, ...]:
    raw_medals = player.medals
    parsed: list[tuple[int, list[int] | None, float, float, bool]] = []
    for item in raw_medals:
        if isinstance(item, int):
            mid = item
            axis: list[int] | None = None
            zoom = 1.0
            rot = 0.0
            flip = False
        elif isinstance(item, DakanuMedal) and item.id is not None:
            mid = item.id
            axis = item.axis if item.axis is not None and len(item.axis) >= 2 else None
            zoom = item.zoomScale if item.zoomScale is not None and item.zoomScale > 0 else 1.0
            rot = item.rotateScale if item.rotateScale is not None else 0.0
            flip = item.levelFlip
        else:
            continue
        if mid in medal_images and medal_images[mid]:
            parsed.append((mid, axis, zoom, rot, flip))

    unplaced = [entry for entry in parsed if entry[1] is None]
    result: list[MedalItem] = []
    for entry in parsed:
        mid, axis, zoom, rot, flip = entry
        width_pct = 64.0 * zoom * 100.0 / 504.0
        if axis is not None:
            left_pct = 50.0 + 100.0 * float(axis[0]) / 200.0
            top_pct = 50.0 + 100.0 * float(axis[1]) / 500.0
        else:
            idx = unplaced.index(entry)
            step = 26.0 if len(unplaced) > 1 else 0.0
            left_pct = 50.0 + (idx - (len(unplaced) - 1) / 2.0) * step
            top_pct = 84.0
        sx = -1 if flip else 1
        scale = f" scaleX({sx})" if flip else ""
        result.append(
            MedalItem(
                image=medal_images[mid],
                left_pct=f"{left_pct:.2f}%",
                top_pct=f"{top_pct:.2f}%",
                width_pct=f"{width_pct:.2f}%",
                transform=f"translate(-50%, -50%) rotate({rot:.1f}deg){scale}",
            )
        )
    return tuple(result)


def _build_ranked_strip(modes: list[DakanuMode]) -> RankedStripBlock | None:
    active = [mode for mode in modes if mode.rounds > 0]
    if not active:
        return None
    target = next((mode for mode in active if mode.mode == "RoomMode_RANK_BOMB"), None)
    if target is None:
        bomb_modes = [mode for mode in active if "BOMB" in mode.mode.upper() and "ZOMBIE" not in mode.mode.upper()]
        if bomb_modes:
            target = max(bomb_modes, key=lambda item: item.rounds)
    if target is None:
        return None
    kda_val = float(target.kda) if target.kda is not None else target.kd
    return RankedStripBlock(
        rounds=target.rounds,
        wins=target.wins,
        win_rate=_pct(target.winRate),
        kda=f"{kda_val:.2f}",
        kd=f"{target.kd:.2f}",
        round_avg_damage=f"{target.roundAveDamage:.1f}",
    )


def _build_recent_form(profile: DakanuProfile, role_images: Mapping[int, str]) -> RecentFormBlock:
    recent = profile.matches[:_RECENT_FORM_LIMIT]
    valid = [match for match in recent if match.result != "unknown"]
    if not valid:
        return RecentFormBlock(
            has_data=False,
            games=0,
            wins=0,
            losses=0,
            draws=0,
            win_rate_pct=0,
            win_rate_text="0%",
            avg_kda_line="",
            kda_ratio="",
            kill_participation="—",
            top_roles=(),
            positions=(),
        )
    wins = sum(1 for match in valid if match.result == "win")
    losses = sum(1 for match in valid if match.result == "lose")
    draws = sum(1 for match in valid if match.result == "draw")
    games = len(valid)
    win_rate_pct = round(wins / games * 100)
    kda_matches = [
        match for match in recent if match.kills is not None and match.deaths is not None and match.assists is not None
    ]
    total_k = sum(match.kills for match in kda_matches if match.kills is not None)
    total_d = sum(match.deaths for match in kda_matches if match.deaths is not None)
    total_a = sum(match.assists for match in kda_matches if match.assists is not None)
    total_tk = sum(match.teamKills for match in kda_matches if match.teamKills is not None)
    kda_ratio = (total_k + total_a) / total_d if total_d > 0 else float(total_k + total_a)
    kp_text = f"{round((total_k + total_a) / total_tk * 100)}%" if total_tk > 0 else "—"
    match_denom = max(1, len(kda_matches))
    avg_kda_line = (
        f"{total_k / match_denom:.1f} / {total_d / match_denom:.1f} / {total_a / match_denom:.1f}"
        if kda_matches
        else "— / — / —"
    )

    role_names_map: dict[int, str] = dict(get_role_display_names())
    for role in profile.roles:
        role_names_map[role.roleId] = role.name

    role_agg: dict[int, dict[str, int]] = {}
    pos_counts: dict[int, int] = {code: 0 for code in ROLE_POSITIONS}
    for match in recent:
        rid = match.roleId
        if rid is None or rid <= 0:
            continue
        if rid not in role_agg:
            role_agg[rid] = {"games": 0, "wins": 0, "losses": 0, "draws": 0, "k": 0, "d": 0, "a": 0}
        bucket = role_agg[rid]
        bucket["games"] += 1
        if match.result == "win":
            bucket["wins"] += 1
        elif match.result == "lose":
            bucket["losses"] += 1
        elif match.result == "draw":
            bucket["draws"] += 1
        if match.kills is not None:
            bucket["k"] += match.kills
        if match.deaths is not None:
            bucket["d"] += match.deaths
        if match.assists is not None:
            bucket["a"] += match.assists
        meta = resolve_role_meta(rid)
        if meta is not None and meta.position_code in pos_counts:
            pos_counts[meta.position_code] += 1

    sorted_roles = sorted(
        role_agg.items(),
        key=lambda item: (item[1]["games"], item[1]["wins"] / max(1, item[1]["games"])),
        reverse=True,
    )[:3]
    top_roles: list[RecentRoleItem] = []
    for rid, stat in sorted_roles:
        r_name = role_names_map[rid] if rid in role_names_map else f"角色 {rid}"
        r_img = role_images[rid] if rid in role_images else ""
        r_kda = (stat["k"] + stat["a"]) / stat["d"] if stat["d"] > 0 else float(stat["k"] + stat["a"])
        draw_part = f"{stat['draws']}平" if stat["draws"] > 0 else ""
        r_rate = f"{round(stat['wins'] / max(1, stat['games']) * 100)}%"
        top_roles.append(
            RecentRoleItem(
                image=r_img,
                name=r_name,
                record_text=f"{stat['wins']}胜{stat['losses']}负{draw_part}",
                win_rate=r_rate,
                kda=f"{r_kda:.2f}",
            )
        )

    max_pos = max(1, *pos_counts.values())
    positions = tuple(
        PositionDistItem(
            name=ROLE_POSITIONS[code],
            count=cnt,
            bar_pct=str(max(8, round(cnt / max_pos * 100))) if cnt > 0 else "0",
        )
        for code, cnt in sorted(pos_counts.items(), key=lambda item: item[1], reverse=True)
    )
    return RecentFormBlock(
        has_data=True,
        games=games,
        wins=wins,
        losses=losses,
        draws=draws,
        win_rate_pct=win_rate_pct,
        win_rate_text=f"{win_rate_pct}%",
        avg_kda_line=avg_kda_line,
        kda_ratio=f"{kda_ratio:.2f}",
        kill_participation=kp_text,
        top_roles=tuple(top_roles),
        positions=positions,
    )


def _build_activity_hours(matches: list[DakanuMatch]) -> ActivityHoursBlock:
    counts = [0] * 24
    sample = 0
    for match in matches[:_ACTIVITY_HOURS_LIMIT]:
        played_at = match.playedAt
        if played_at > 0:
            counts[datetime.fromtimestamp(played_at).hour] += 1
            sample += 1
    if sample == 0:
        return ActivityHoursBlock(
            has_data=False,
            sample_count=0,
            peak_text="—",
            morning_cells=(),
            afternoon_cells=(),
        )
    max_count = max(1, *counts)
    cells = [
        HourCellItem(
            hour_label=f"{hour:02d}",
            level=0 if cnt == 0 else max(1, math.ceil(cnt / max_count * 4)),
        )
        for hour, cnt in enumerate(counts)
    ]
    peak_hour = max(range(24), key=lambda h: counts[h])
    peak_text = f"{peak_hour:02d}:00 ({counts[peak_hour]} 场)"
    return ActivityHoursBlock(
        has_data=True,
        sample_count=sample,
        peak_text=peak_text,
        morning_cells=tuple(cells[:12]),
        afternoon_cells=tuple(cells[12:]),
    )


def _season_started_at(profile: DakanuProfile) -> int | None:
    started_at = profile.meta.currentSeasonStartedAt
    if started_at is not None and started_at > 0:
        return started_at
    return None


def select_current_season_matches(
    profile: DakanuProfile,
    limit: int = _SEASON_RECENT_MATCHES_LIMIT,
) -> list[DakanuMatch]:
    """按当前赛季开赛时间筛选最近对局；缺失开赛时间时返回空列表。"""
    started_at = _season_started_at(profile)
    if started_at is None:
        return []
    seen_rooms: set[str] = set()
    candidates: list[DakanuMatch] = []
    for match in profile.matches:
        if match.playedAt is None or match.playedAt < started_at:
            continue
        room_id = match.roomId
        if room_id in seen_rooms:
            continue
        seen_rooms.add(room_id)
        candidates.append(match)
    candidates.sort(key=lambda item: item.playedAt or 0, reverse=True)
    return candidates[:limit]


def _build_recent_matches(assets: SummaryAssets) -> tuple[MatchCardItem, ...]:
    if not assets.recent_match_views:
        return ()
    match_assets = MatchCardAssets(
        player_avatar=assets.avatar,
        avatar_images=assets.avatar_images,
        role_images=assets.role_images,
        map_images=assets.map_images,
        clan_name=assets.clan_name,
    )
    return tuple(build_match_card_item(view, match_assets) for view in assets.recent_match_views)


def _build_team_ups(profile: DakanuProfile, avatar_images: Mapping[int, str]) -> tuple[RelationshipItem, ...]:
    items: list[RelationshipItem] = []
    entries: list[DakanuTeamUp] = profile.teamUps[:5]
    for entry in entries:
        aid = entry.avatarId
        avatar = avatar_images[aid] if aid in avatar_images else ""
        draw_part = f" {entry.teamedDraws}平" if entry.teamedDraws > 0 else ""
        items.append(
            RelationshipItem(
                avatar=avatar,
                initial=entry.nickname[:1] or "?",
                nickname=entry.nickname,
                meta_text=f"同队 {entry.teamedGames} 场 · {entry.teamedWins}胜 {entry.teamedLosses}负{draw_part}",
                win_rate=_pct(entry.teamedWinRate),
            )
        )
    return tuple(items)


def _build_rivals(profile: DakanuProfile, avatar_images: Mapping[int, str]) -> tuple[RelationshipItem, ...]:
    items: list[RelationshipItem] = []
    entries: list[DakanuRival] = profile.rivals[:5]
    for entry in entries:
        aid = entry.avatarId
        avatar = avatar_images[aid] if aid in avatar_images else ""
        draw_part = f" {entry.draws}平" if entry.draws > 0 else ""
        items.append(
            RelationshipItem(
                avatar=avatar,
                initial=entry.nickname[:1] or "?",
                nickname=entry.nickname,
                meta_text=f"交锋 {entry.games} 场 · {entry.wins}胜 {entry.losses}负{draw_part}",
                win_rate=_pct(entry.winRate),
            )
        )
    return tuple(items)


def _build_presence_line(presence: DakanuPresence | None) -> tuple[str, bool]:
    if presence is None:
        return "未知", False
    state = presence.state
    is_online = state in {"online", "busy", "invisible"}
    label = _PRESENCE_LABELS[state] if state in _PRESENCE_LABELS else state or "未知"
    last_at = presence.lastOnlineAt if presence.lastOnlineAt is not None else presence.lastActiveAt
    if not is_online and last_at is not None and last_at > 0:
        return f"{label} · 上次在线 {datetime.fromtimestamp(last_at).strftime('%m-%d %H:%M')}", False
    return label, is_online


def _build_summary_context(profile: DakanuProfile, assets: SummaryAssets) -> SummaryTemplateContext:
    player = profile.player
    presence = profile.presence
    rank = profile.rank
    summary: DakanuSummary = profile.summary
    ui = assets.ui_textures if assets.ui_textures is not None else SummaryUiTextures()

    cur_tier_display, cur_tier_color = _format_rank_title(rank.segment, rank.divisionScore)
    cur_rank_pos_tag = f"荣耀榜 #{rank.rankPos}" if rank.rankPos is not None else ""
    season_top_seg = max(rank.topSegment, rank.segment)
    season_top_display, season_top_color = _format_rank_title(season_top_seg, rank.topDivisionScore)
    season_top_icon = _resolve_tier_icon(tier_index(season_top_seg), assets)
    if not season_top_icon and season_top_seg == rank.segment:
        season_top_icon = assets.tier_icon
    hist_top_display, hist_top_color = _format_rank_title(rank.historicalSegment, 0, rank.historicalSegmentPos)

    previous = "、".join(player.previousNames[:2]) or "无"
    region_label = presence.regionLabel if presence is not None and presence.regionLabel else ""
    presence_text, presence_online = _build_presence_line(presence)

    roles = tuple(
        _build_role_item(
            role,
            assets.role_images[role.roleId] if role.roleId in assets.role_images else "",
            ui,
        )
        for role in profile.roles[:5]
    )
    modes = tuple(_build_mode_item(mode) for mode in profile.modes[:3])
    total_damage = _num(summary.damage)

    return SummaryTemplateContext(
        nickname=player.nickname,
        uid=player.id,
        season=profile.meta.currentSeason,
        is_season_view=assets.is_season_view,
        avatar=assets.avatar,
        avatar_frame=assets.avatar_frame,
        region_label=region_label,
        presence_text=presence_text,
        presence_online=presence_online,
        clan_name=assets.clan_name,
        level=player.level,
        laud=player.laud,
        previous_names=previous,
        like_count=rank.likeCount,
        tier_icon=assets.tier_icon,
        cur_tier_display=cur_tier_display,
        cur_tier_color=cur_tier_color,
        cur_rank_pos_tag=cur_rank_pos_tag,
        season_top_icon=season_top_icon,
        season_top_display=season_top_display,
        season_top_color=season_top_color,
        historical_season=rank.historicalSegmentSeason,
        top_tier_icon=assets.top_tier_icon,
        hist_top_display=hist_top_display,
        hist_top_color=hist_top_color,
        challenge=_build_challenge_block(assets, presence),
        baseplate=assets.baseplate,
        frame=assets.frame,
        medals=_build_medals(player, assets.medal_images),
        rounds=summary.rounds,
        wins=summary.wins,
        losses=summary.losses,
        win_rate_text=_pct(summary.winRate),
        kills=summary.kills,
        deaths=summary.deaths,
        assists=summary.assists,
        kd_text=f"{summary.kd:.2f}",
        kda_text=f"{summary.kda:.2f}",
        total_damage=total_damage,
        avg_damage=_num(summary.avgDamage),
        round_avg_damage=f"{summary.roundAveDamage:.1f}",
        avg_kill=f"{summary.avgKill:.2f}",
        avg_death=f"{summary.avgDeath:.2f}",
        avg_assist=f"{summary.avgAssist:.2f}",
        headshot_rate=_pct(summary.headshotRate),
        mvp_rate=_pct(summary.mvpRate),
        mvp_count=summary.mvpCount,
        ranked_strip=_build_ranked_strip(profile.modes),
        recent_form=None if assets.is_season_view else _build_recent_form(profile, assets.role_images),
        trend=None if assets.is_season_view else _build_trend(profile, assets),
        activity_hours=None if assets.is_season_view else _build_activity_hours(profile.matches),
        roles=roles,
        modes=modes,
        recent_matches=() if assets.is_season_view else _build_recent_matches(assets),
        team_ups=() if assets.is_season_view else _build_team_ups(profile, assets.avatar_images),
        rivals=() if assets.is_season_view else _build_rivals(profile, assets.avatar_images),
        ui_combat_center=ui.combat_center,
        ui_combat_winrate=ui.combat_winrate,
        ui_combat_kills=ui.combat_kills,
        ui_combat_damage=ui.combat_damage,
        ui_combat_kd=ui.combat_kd,
        ui_combat_headshot=ui.combat_headshot,
        ui_combat_avg_kill=ui.combat_avg_kill,
        ui_icon_like=ui.icon_like,
    )


def render_summary_html(profile: DakanuProfile, assets: SummaryAssets) -> str:
    """生成战绩总览完整 HTML 文档。"""
    return render_template("summary_card.html", _build_summary_context(profile, assets))


async def render_summary_card(profile: DakanuProfile, assets: SummaryAssets) -> bytes:
    """把总览数据渲染成 1200px 官方高仿 PNG 卡片。"""
    resolved_assets = assets
    if resolved_assets.ui_textures is None:
        ui_textures = await load_summary_ui_textures()
        resolved_assets = SummaryAssets(
            avatar=assets.avatar,
            tier_icon=assets.tier_icon,
            top_tier_icon=assets.top_tier_icon,
            challenge_icon=assets.challenge_icon,
            baseplate=assets.baseplate,
            frame=assets.frame,
            role_images=assets.role_images,
            clan_name=assets.clan_name,
            leisure=assets.leisure,
            avatar_frame=assets.avatar_frame,
            tier_icons=assets.tier_icons,
            medal_images=assets.medal_images,
            avatar_images=assets.avatar_images,
            map_images=assets.map_images,
            recent_match_views=assets.recent_match_views,
            is_season_view=assets.is_season_view,
            ui_textures=ui_textures,
        )
    return await render_card(
        "summary_card.html",
        _build_summary_context(profile, resolved_assets),
        width=SUMMARY_CARD_WIDTH,
        default_font_size=14,
    )
