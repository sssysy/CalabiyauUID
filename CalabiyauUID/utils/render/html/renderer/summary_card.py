"""战绩总览静态卡片。"""

import math
import time
import asyncio
from datetime import datetime
from dataclasses import field, dataclass
from collections.abc import Mapping

from ..render import CARD_WIDTH, CardTemplateContext, render_card, render_template
from .matches_card import MatchCardItem, MatchCardAssets, build_match_card_item
from ....helper.maps import ROLE_POSITIONS, resolve_role_meta, get_role_display_names
from ....helper.assets import read_ui_texture_data_uri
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
    DakanuCareerCollect,
)
from ....api.dakanu.models.baseline import DakanuBaseline, DakanuBaselineBucket, DakanuBaselineMetric

SUMMARY_CARD_WIDTH = CARD_WIDTH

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

_HOURS_WIDTH = 660.0
_HOURS_HEIGHT = 144.0
_HOURS_PAD_LEFT = 32.0
_HOURS_PAD_RIGHT = 10.0
_HOURS_PAD_TOP = 18.0
_HOURS_PAD_BOTTOM = 24.0
_HOURS_PLOT_WIDTH = _HOURS_WIDTH - _HOURS_PAD_LEFT - _HOURS_PAD_RIGHT
_HOURS_PLOT_HEIGHT = _HOURS_HEIGHT - _HOURS_PAD_TOP - _HOURS_PAD_BOTTOM
_HOURS_AXIS_Y = _HOURS_PAD_TOP + _HOURS_PLOT_HEIGHT

_PRESENCE_LABELS: dict[str, str] = {
    "online": "在线",
    "away": "离开",
    "busy": "忙碌",
    "invisible": "隐身",
    "offline": "离线",
}

_LIVE_STATUS_LABELS: dict[str, str] = {
    "room": "在房间",
    "match": "匹配中",
    "practice": "训练场",
    "watch": "观战中",
    "replay": "看回放",
    "settle": "结算中",
}

_PLAYER_TAG_LABELS: dict[str, str] = {
    "banned_ten_years": "已封禁十年",
    "cheat_confirmed": "作弊者",
    "cheat_suspected": "疑似作弊者",
    "reported_abnormal": "举报记录较多",
    "reported_many": "举报记录较多",
}

_TIER_BASELINE_KEYS: tuple[tuple[str, int, int, str], ...] = (
    ("substance", 1, 3, "至纯物质"),
    ("molecule", 4, 6, "升格分子"),
    ("atom", 7, 10, "虚空原子"),
    ("proton", 11, 14, "聚变质子"),
    ("neutron", 15, 18, "自由中子"),
    ("electron", 19, 23, "束缚电子"),
    ("quark", 24, 28, "禁闭夸克"),
    ("superstring", 29, 29, "无限超弦"),
    ("singularity", 30, 30, "奇点"),
)

_RADAR_SPECS: tuple[tuple[str, str, bool, bool, int, float], ...] = (
    ("winRate", "胜率", True, True, 1, 1.0),
    ("kda", "KDA", True, False, 2, 100.0),
    ("roundAveDamage", "回合均伤", True, False, 0, 100000.0),
    ("avgKill", "场均击杀", True, False, 2, 1000.0),
    ("avgAssist", "场均助攻", True, False, 2, 1000.0),
    ("avgDeath", "场均死亡", False, False, 2, 1000.0),
)

_RADAR_CX = 190.0
_RADAR_CY = 130.0
_RADAR_RADIUS = 84.0
_RADAR_LABEL_RADIUS = 110.0

_PLATFORM_META: dict[str, tuple[str, str, str, str]] = {
    "bilibili": (
        "M17.813 4.653h.854c1.51.054 2.769.578 3.773 1.574 1.004.995 1.524 2.249 1.56 3.76v7.36c-.036 1.51-.556 2.769-1.56 3.773s-2.262 1.524-3.773 1.56H5.333c-1.51-.036-2.769-.556-3.773-1.56S.036 18.858 0 17.347v-7.36c.036-1.511.556-2.765 1.56-3.76 1.004-.996 2.262-1.52 3.773-1.574h.774l-1.174-1.12a1.234 1.234 0 0 1-.373-.906c0-.356.124-.658.373-.907l.027-.027c.267-.249.573-.373.92-.373.347 0 .653.124.92.373L9.653 4.44c.071.071.134.142.187.213h4.267a.836.836 0 0 1 .16-.213l2.853-2.747c.267-.249.573-.373.92-.373.347 0 .662.151.929.4.267.249.391.551.391.907 0 .355-.124.657-.373.906zM5.333 7.24c-.746.018-1.373.276-1.88.773-.506.498-.769 1.13-.786 1.894v7.52c.017.764.28 1.395.786 1.893.507.498 1.134.756 1.88.773h13.334c.746-.017 1.373-.275 1.88-.773.506-.498.769-1.129.786-1.893v-7.52c-.017-.765-.28-1.396-.786-1.894-.507-.497-1.134-.755-1.88-.773zM8 11.107c.373 0 .684.124.933.373.25.249.383.569.4.96v1.173c-.017.391-.15.711-.4.96-.249.25-.56.374-.933.374s-.684-.125-.933-.374c-.25-.249-.383-.569-.4-.96V12.44c0-.373.129-.689.386-.947.258-.257.574-.386.947-.386zm8 0c.373 0 .684.124.933.373.25.249.383.569.4.96v1.173c-.017.391-.15.711-.4.96-.249.25-.56.374-.933.374s-.684-.125-.933-.374c-.25-.249-.383-.569-.4-.96V12.44c.017-.391.15-.711.4-.96.249-.249.56-.373.933-.373Z",
        "B站",
        "#00aeec",
        "rgba(0, 174, 236, 0.16)",
    ),
    "douyin": (
        "M19.6 7.4a5.5 5.5 0 0 1-3.9-1.7v7.7a6.2 6.2 0 1 1-5.3-6.1v3.2a3.1 3.1 0 1 0 2.2 3V1.5h3.1a5.5 5.5 0 0 0 5.4 5v2.9h-1.5Z",
        "抖音",
        "#f8fafc",
        "rgba(15, 23, 42, 0.72)",
    ),
    "kuaishou": (
        "M18.315 12.264c2.33 0 4.218 1.88 4.218 4.2V19.8c0 2.32-1.888 4.2-4.218 4.2h-6.202a4.218 4.218 0 0 1-4.023-2.938l-3.676 1.833a2.04 2.04 0 0 1-2.731-.903 2.015 2.015 0 0 1-.216-.907v-5.94a2.03 2.03 0 0 1 2.035-2.024 2.044 2.044 0 0 1 .919.218l3.673 1.85a4.218 4.218 0 0 1 4.02-2.925zm-.062 2.162h-6.078c-1.153 0-2.09.921-2.108 2.065v3.247c0 1.148.925 2.081 2.073 2.1h6.113c1.153 0 2.09-.922 2.109-2.065v-3.247a2.104 2.104 0 0 0-2.074-2.1zM4.18 15.72a.554.554 0 0 0-.555.542v3.734a.556.556 0 0 0 .798.496l.01-.004 3.463-1.756V17.51l-3.467-1.73a.557.557 0 0 0-.249-.06zM9.28 0a5.667 5.667 0 0 1 4.98 2.965 4.921 4.921 0 0 1 3.36-1.317c2.714 0 4.913 2.177 4.913 4.863 0 2.686-2.2 4.863-4.912 4.863a4.921 4.921 0 0 1-3.996-2.034 5.651 5.651 0 0 1-4.345 2.034c-3.131 0-5.67-2.546-5.67-5.687C3.61 2.546 6.149 0 9.28 0Zm8.34 3.926c-1.441 0-2.61 1.157-2.61 2.585s1.169 2.585 2.61 2.585c1.443 0 2.612-1.157 2.612-2.585s-1.169-2.585-2.611-2.585zM9.28 2.287a3.395 3.395 0 0 0-3.39 3.4c0 1.877 1.518 3.4 3.39 3.4a3.395 3.395 0 0 0 3.39-3.4c0-1.878-1.518-3.4-3.39-3.4z",
        "快手",
        "#ff5a1f",
        "rgba(255, 90, 31, 0.16)",
    ),
    "youtube": (
        "M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z",
        "YT",
        "#ff3b30",
        "rgba(255, 59, 48, 0.16)",
    ),
    "twitch": (
        "M11.571 4.714h1.715v5.143H11.57zm4.715 0H18v5.143h-1.714zM6 0L1.714 4.286v15.428h5.143V24l4.286-4.286h3.428L22.286 12V0zm14.571 11.143l-3.428 3.428h-3.429l-3 3v-3H6.857V1.714h13.714Z",
        "Twitch",
        "#a855f7",
        "rgba(168, 85, 247, 0.18)",
    ),
    "douyu": ("", "斗鱼", "#ff6d38", "rgba(255, 93, 35, 0.22)"),
    "huya": ("", "虎牙", "#f5b041", "rgba(240, 160, 32, 0.22)"),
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
    rank_pedestal: str = ""
    rank_pill: str = ""
    combat_bg_lines: str = ""
    combat_center_pill: str = ""
    progress_fill: str = ""
    nameplate_bg: str = ""
    collect_skin: str = ""
    collect_weapon: str = ""
    badge_mvp: str = ""
    badge_svp: str = ""
    camp_logos: Mapping[int, str] = field(default_factory=dict)
    position_icons: Mapping[int, str] = field(default_factory=dict)


async def load_summary_ui_textures() -> SummaryUiTextures:
    """异步加载 resources/assets/ui/ 下的原生静态 UI 纹理。"""
    (
        combat_center,
        combat_winrate,
        combat_kills,
        combat_damage,
        combat_kd,
        combat_headshot,
        combat_avg_kill,
        icon_like,
        rank_pedestal,
        rank_pill,
        combat_bg_lines,
        combat_center_pill,
        progress_fill,
        nameplate_bg,
        collect_skin,
        collect_weapon,
        badge_mvp,
        badge_svp,
    ) = await asyncio.gather(
        read_ui_texture_data_uri("combat_center.png"),
        read_ui_texture_data_uri("combat_winrate.png"),
        read_ui_texture_data_uri("combat_kills.png"),
        read_ui_texture_data_uri("combat_damage.png"),
        read_ui_texture_data_uri("combat_kd.png"),
        read_ui_texture_data_uri("combat_headshot.png"),
        read_ui_texture_data_uri("combat_avg_kill.png"),
        read_ui_texture_data_uri("icon_like.png"),
        read_ui_texture_data_uri("rank_pedestal.png"),
        read_ui_texture_data_uri("rank_pill.png"),
        read_ui_texture_data_uri("combat_bg_lines.png"),
        read_ui_texture_data_uri("combat_center_pill.png"),
        read_ui_texture_data_uri("progress_fill.png"),
        read_ui_texture_data_uri("nameplate_bg.png"),
        read_ui_texture_data_uri("collect_skin.png"),
        read_ui_texture_data_uri("collect_weapon.png"),
        read_ui_texture_data_uri("badge_mvp.png"),
        read_ui_texture_data_uri("badge_svp.png"),
    )
    camp_values = await asyncio.gather(*(read_ui_texture_data_uri(name) for _, name in _CAMP_TEXTURE_FILES))
    pos_values = await asyncio.gather(*(read_ui_texture_data_uri(f"position_{code}.png") for code in _POSITION_CODES))
    camp_logos = {code: uri for (code, _), uri in zip(_CAMP_TEXTURE_FILES, camp_values) if uri}
    position_icons = {code: uri for code, uri in zip(_POSITION_CODES, pos_values) if uri}
    return SummaryUiTextures(
        combat_center=combat_center,
        combat_winrate=combat_winrate,
        combat_kills=combat_kills,
        combat_damage=combat_damage,
        combat_kd=combat_kd,
        combat_headshot=combat_headshot,
        combat_avg_kill=combat_avg_kill,
        icon_like=icon_like,
        rank_pedestal=rank_pedestal,
        rank_pill=rank_pill,
        combat_bg_lines=combat_bg_lines,
        combat_center_pill=combat_center_pill,
        progress_fill=progress_fill,
        nameplate_bg=nameplate_bg,
        collect_skin=collect_skin,
        collect_weapon=collect_weapon,
        badge_mvp=badge_mvp,
        badge_svp=badge_svp,
        camp_logos=camp_logos,
        position_icons=position_icons,
    )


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
    baseline: DakanuBaseline | None = None
    singularity_floor_score: int | None = None


@dataclass(frozen=True)
class PlatformMarkItem:
    svg_path: str
    short_label: str
    color: str
    bg_color: str


@dataclass(frozen=True)
class PlayerBadgeItem:
    label: str
    tone: str


@dataclass(frozen=True)
class CollectionItem:
    label: str
    own_text: str
    max_text: str
    icon: str
    unavailable: bool


@dataclass(frozen=True)
class CollectionBlock:
    primary_items: tuple[CollectionItem, ...]


@dataclass(frozen=True)
class RadarAxisPoint:
    x: str
    y: str


@dataclass(frozen=True)
class RadarLabelItem:
    x: str
    y: str
    anchor: str
    label: str


@dataclass(frozen=True)
class RadarSeriesItem:
    label: str
    points: str
    color: str
    fill: str
    dasharray: str
    stroke_width: str


@dataclass(frozen=True)
class RadarBlock:
    grid_polygons: tuple[str, ...]
    spokes: tuple[RadarAxisPoint, ...]
    baseline_series: tuple[RadarSeriesItem, ...]
    player_points: str
    player_dots: tuple[RadarAxisPoint, ...]
    labels: tuple[RadarLabelItem, ...]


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
class HourBarItem:
    hour_label: str
    count: int
    x: str
    y: str
    width: str
    height: str
    center_x: str
    label_y: str
    fill: str
    is_peak: bool


@dataclass(frozen=True)
class HourGridLine:
    y: str
    label_y: str
    label: str


@dataclass(frozen=True)
class ActivityHoursBlock:
    has_data: bool
    sample_count: int
    peak_text: str
    chart_width: str
    chart_height: str
    pad_left: str
    pad_top: str
    plot_right: str
    axis_y: str
    x_label_y: str
    grid_lines: tuple[HourGridLine, ...]
    bars: tuple[HourBarItem, ...]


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
    position_icon: str
    win_rate: str
    count: int
    kd: str
    kda: str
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
    presence_sub: str = ""
    presence_online: bool = False
    clan_name: str = ""
    level: int = 0
    laud: int = 0
    previous_names: str = "无"
    platform_mark: PlatformMarkItem | None = None
    player_tags: tuple[PlayerBadgeItem, ...] = ()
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
    collection: CollectionBlock | None = None
    rounds: int = 0
    wins: int = 0
    draws: int = 0
    losses: int = 0
    has_assist_data: bool = True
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
    radar: RadarBlock | None = None
    recent_form: RecentFormBlock | None = None
    trend: TrendBlock | None = None
    activity_hours: ActivityHoursBlock | None = None
    roles: tuple[RoleItem, ...] = ()
    roles_has_kda: bool = False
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
    ui_rank_pedestal: str = ""
    ui_rank_pill: str = ""
    ui_combat_bg_lines: str = ""
    ui_combat_center_pill: str = ""
    ui_progress_fill: str = ""
    ui_nameplate_bg: str = ""


def _tier(segment: int) -> tuple[str, str, str]:
    for name, start, end, divisions, color, tier_idx in _TIERS:
        if start <= segment <= end:
            division = divisions[segment - start] if divisions else ""
            label = f"{name} {division}" if division else name
            return label, color, str(tier_idx)
    return "未定级", "#94a3b8", ""


def tier_display(segment: int) -> tuple[str, str, int]:
    """返回段位展示名、暗底主题色与图标编号；未定级时图标编号为 0。"""
    label, color, index_text = _tier(segment)
    tier_idx = int(index_text) if index_text else 0
    return label, _dark_tier_color(tier_idx, color), tier_idx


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
    """返回挑战赛段位名、暗底主题色与图标编号；范围外返回空串与 0。"""
    tiers = (
        ("青铜", "#d49472", ("V", "IV", "III", "II", "I")),
        ("白银", "#cbd2dc", ("V", "IV", "III", "II", "I")),
        ("黄金", "#f0c659", ("V", "IV", "III", "II", "I")),
        ("铂金", "#e8e4de", ("V", "IV", "III", "II", "I")),
        ("翡翠", "#68cc7c", ("V", "IV", "III", "II", "I")),
        ("钻石", "#72c4ec", ("V", "IV", "III", "II", "I")),
        ("大师", "#c084fc", ("V", "IV", "III", "II", "I")),
        ("传奇", "#ff7b7b", ("V", "IV", "III", "II", "I")),
        ("王者", "#f0c63d", ()),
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


def _score_to_segment(score: int, singularity_floor: int | None = None) -> int:
    if score <= 0:
        return 0
    if score >= 2800:
        if singularity_floor is not None and singularity_floor >= 0 and score >= 2800 + singularity_floor:
            return 30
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


def collect_summary_tier_indices(
    profile: DakanuProfile,
    *,
    is_season_view: bool = False,
    singularity_floor_score: int | None = None,
) -> list[int]:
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
            _add(_score_to_segment(min(scores), singularity_floor_score))
            _add(_score_to_segment(max(scores), singularity_floor_score))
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
        coords.append((match.playedAt or 0, score, x_pos, y_pos))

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

    low_lbl, low_col, low_idx = tier_display(_score_to_segment(int(raw_min), assets.singularity_floor_score))
    high_lbl, high_col, high_idx = tier_display(_score_to_segment(int(raw_max), assets.singularity_floor_score))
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
    pos_icon = ui.position_icons[pos_code] if pos_code in ui.position_icons else ""
    kda_text = ""
    if role.assists is not None:
        kda_val = (role.kills + role.assists) / role.deaths if role.deaths > 0 else float(role.kills + role.assists)
        kda_text = f"{kda_val:.2f}"
    return RoleItem(
        image=image,
        name=role.name,
        faction_name=meta.faction_name if meta is not None else "",
        faction_cls=faction_cls,
        faction_logo=faction_logo,
        position_name=meta.position_name if meta is not None else "",
        position_icon=pos_icon,
        win_rate=_pct(role.winRate),
        count=role.count,
        kd=f"{role.kd:.2f}",
        kda=kda_text,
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


def _nice_bar_y_ticks(max_count: int) -> tuple[int, tuple[int, ...]]:
    if max_count <= 3:
        y_max = max(2, max_count)
        return y_max, tuple(range(0, y_max + 1))
    step = max(1, math.ceil(max_count / 3.0))
    if step > 5:
        step = math.ceil(step / 5.0) * 5
    elif step == 4:
        step = 5
    ticks: list[int] = [0]
    current = step
    while current < max_count:
        ticks.append(current)
        current += step
    ticks.append(current)
    return current, tuple(ticks)


def _build_activity_hours(matches: list[DakanuMatch]) -> ActivityHoursBlock:
    counts = [0] * 24
    sample = 0
    for match in matches[:_ACTIVITY_HOURS_LIMIT]:
        played_at = match.playedAt
        if played_at is not None and played_at > 0:
            counts[datetime.fromtimestamp(played_at).hour] += 1
            sample += 1
    if sample == 0:
        return ActivityHoursBlock(
            has_data=False,
            sample_count=0,
            peak_text="—",
            chart_width=f"{_HOURS_WIDTH:.0f}",
            chart_height=f"{_HOURS_HEIGHT:.0f}",
            pad_left=f"{_HOURS_PAD_LEFT:.1f}",
            pad_top=f"{_HOURS_PAD_TOP:.1f}",
            plot_right=f"{_HOURS_WIDTH - _HOURS_PAD_RIGHT:.1f}",
            axis_y=f"{_HOURS_AXIS_Y:.1f}",
            x_label_y=f"{_HOURS_AXIS_Y + 15.0:.1f}",
            grid_lines=(),
            bars=(),
        )
    max_count = max(1, *counts)
    y_max, y_ticks = _nice_bar_y_ticks(max_count)
    grid_lines = tuple(
        HourGridLine(
            y=f"{_HOURS_PAD_TOP + _HOURS_PLOT_HEIGHT * (1.0 - val / y_max):.1f}",
            label_y=f"{_HOURS_PAD_TOP + _HOURS_PLOT_HEIGHT * (1.0 - val / y_max) + 3.5:.1f}",
            label=str(val),
        )
        for val in y_ticks
    )

    slot_w = _HOURS_PLOT_WIDTH / 24.0
    bar_w = 15.0
    bars: list[HourBarItem] = []
    for hour, cnt in enumerate(counts):
        cx = _HOURS_PAD_LEFT + (hour + 0.5) * slot_w
        bx = cx - bar_w / 2.0
        is_peak = cnt == max_count and cnt > 0
        if cnt > 0:
            bh = max(3.0, _HOURS_PLOT_HEIGHT * (cnt / y_max))
            by = _HOURS_AXIS_Y - bh
            ratio = cnt / max_count
            if is_peak:
                fill = "#f0c63d"
            elif ratio >= 0.65:
                fill = "rgba(240, 198, 61, 0.76)"
            elif ratio >= 0.35:
                fill = "rgba(240, 198, 61, 0.52)"
            else:
                fill = "rgba(240, 198, 61, 0.32)"
        else:
            bh = 2.0
            by = _HOURS_AXIS_Y - bh
            fill = "rgba(255, 255, 255, 0.10)"
        bars.append(
            HourBarItem(
                hour_label=f"{hour:02d}",
                count=cnt,
                x=f"{bx:.1f}",
                y=f"{by:.1f}",
                width=f"{bar_w:.1f}",
                height=f"{bh:.1f}",
                center_x=f"{cx:.1f}",
                label_y=f"{by - 4.0:.1f}",
                fill=fill,
                is_peak=is_peak,
            )
        )
    peak_hour = max(range(24), key=lambda h: counts[h])
    peak_text = f"{peak_hour:02d}:00 ({counts[peak_hour]} 场)"
    return ActivityHoursBlock(
        has_data=True,
        sample_count=sample,
        peak_text=peak_text,
        chart_width=f"{_HOURS_WIDTH:.0f}",
        chart_height=f"{_HOURS_HEIGHT:.0f}",
        pad_left=f"{_HOURS_PAD_LEFT:.1f}",
        pad_top=f"{_HOURS_PAD_TOP:.1f}",
        plot_right=f"{_HOURS_WIDTH - _HOURS_PAD_RIGHT:.1f}",
        axis_y=f"{_HOURS_AXIS_Y:.1f}",
        x_label_y=f"{_HOURS_AXIS_Y + 15.0:.1f}",
        grid_lines=grid_lines,
        bars=tuple(bars),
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


def _build_recent_matches(assets: SummaryAssets, ui: SummaryUiTextures) -> tuple[MatchCardItem, ...]:
    if not assets.recent_match_views:
        return ()
    match_assets = MatchCardAssets(
        player_avatar=assets.avatar,
        avatar_images=assets.avatar_images,
        role_images=assets.role_images,
        map_images=assets.map_images,
        clan_name=assets.clan_name,
        badge_mvp=ui.badge_mvp,
        badge_svp=ui.badge_svp,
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


def _live_mode_label(raw_mode: str) -> str:
    upper = raw_mode.upper()
    if not upper:
        return ""
    if "RANK_PUSH_CAR" in upper:
        return "排位推进"
    if "RANK_TEAM" in upper:
        return "排位乱斗"
    if "ZOMBIE_RANK" in upper:
        return "排位感染"
    if "RANK_BOMB" in upper:
        return "排位爆破"
    if "LEISURE_BOMB" in upper:
        return "一般爆破"
    if "BOMB" in upper:
        return "爆破模式"
    if "ZOMBIE" in upper or "INFECTION" in upper:
        return "晶源感染"
    if "PUSH" in upper or "PAYLOAD" in upper:
        return "极限推进"
    if "TEAM" in upper:
        return "团队乱斗"
    if "CRYSTAL" in upper or "MINE" in upper:
        return "晶矿抢攻"
    if "ROOMMODE_ROOM" in upper:
        return "自定义房间"
    return ""


def _format_relative_ago(timestamp: int) -> str:
    delta = max(0, int(time.time()) - timestamp)
    if delta < 60:
        return "刚刚"
    if delta < 3600:
        return f"{delta // 60}分钟前"
    if delta < 86400:
        return f"{delta // 3600}小时前"
    return f"{delta // 86400}天前"


def _build_presence_line(presence: DakanuPresence | None) -> tuple[str, str, bool]:
    if presence is None:
        return "未知", "", False
    state = presence.state
    is_online = state in {"online", "away", "busy", "invisible"}
    prefix = "隐身 · " if state == "invisible" else ""
    live = presence.live
    if is_online and live is not None and live.status and live.status != "none":
        if live.status == "fight" and live.battle is not None and not live.battle.stale:
            mode_label = _live_mode_label(live.battle.mode) or "进行中"
            scores = live.battle.scores.strip()
            score_part = f" {scores}" if scores and scores != "0-0" else ""
            return f"{prefix}对局中 · {mode_label}{score_part}", "", True
        if live.status in _LIVE_STATUS_LABELS:
            return f"{prefix}{_LIVE_STATUS_LABELS[live.status]}", "", True
    label = _PRESENCE_LABELS[state] if state in _PRESENCE_LABELS else state or "未知"
    last_at = presence.lastOnlineAt if presence.lastOnlineAt is not None else presence.lastActiveAt
    if not is_online and last_at is not None and last_at > 0:
        return label, _format_relative_ago(last_at), False
    return label, "", is_online


def _build_platform_mark(player: DakanuPlayer) -> PlatformMarkItem | None:
    mark = player.mark
    if mark is None:
        return None
    platform = mark.platform.strip().lower()
    if platform in _PLATFORM_META:
        svg_path, short_label, color, bg_color = _PLATFORM_META[platform]
        return PlatformMarkItem(svg_path=svg_path, short_label=short_label, color=color, bg_color=bg_color)
    fallback_label = mark.label.strip() or platform
    if not fallback_label:
        return None
    return PlatformMarkItem(
        svg_path="",
        short_label=fallback_label,
        color="#93c5fd",
        bg_color="rgba(59, 130, 246, 0.24)",
    )


def _build_player_badges(player: DakanuPlayer) -> tuple[PlayerBadgeItem, ...]:
    badges: list[PlayerBadgeItem] = []
    seen_labels: set[str] = set()

    def _push(label: str, tone: str) -> None:
        cleaned = label.strip()
        if cleaned and cleaned not in seen_labels:
            seen_labels.add(cleaned)
            badges.append(PlayerBadgeItem(label=cleaned, tone=tone))

    if player.cheatMark is not None:
        if player.cheatMark.status == "confirmed":
            _push("作弊者", "danger")
        elif player.cheatMark.status == "suspected":
            _push("疑似作弊者", "warning")

    for tag in player.tags:
        label = _PLAYER_TAG_LABELS[tag.id] if tag.id in _PLAYER_TAG_LABELS else tag.label
        if tag.id in {"banned_ten_years", "cheat_confirmed"} or tag.tone in {"danger", "severe"}:
            tone = "danger"
        elif tag.id in {"cheat_suspected", "reported_abnormal", "reported_many"} or tag.tone == "warning":
            tone = "warning"
        else:
            tone = "info"
        _push(label, tone)

    return tuple(badges[:4])


def _build_collection_block(
    collect: DakanuCareerCollect | None,
    ui: SummaryUiTextures,
) -> CollectionBlock | None:
    if collect is None:
        return None

    def _make_item(label: str, own: int | None, maximum: int | None, icon: str) -> CollectionItem | None:
        if own is None and maximum is None:
            return None
        unavailable = own == 0 and maximum is not None and maximum > 0
        if unavailable:
            return CollectionItem(
                label=label,
                own_text="未统计",
                max_text="",
                icon=icon,
                unavailable=True,
            )
        own_text = str(own) if own is not None else "—"
        max_text = f"/ {maximum}" if maximum is not None else ""
        return CollectionItem(
            label=label,
            own_text=own_text,
            max_text=max_text,
            icon=icon,
            unavailable=False,
        )

    primary: list[CollectionItem] = []
    for label, own, maximum, icon in (
        ("武器皮肤数量", collect.weaponSkinOwn, collect.weaponSkinMax, ui.collect_weapon),
        ("超弦体皮肤数量", collect.skinOwn, collect.skinMax, ui.collect_skin),
    ):
        item = _make_item(label, own, maximum, icon)
        if item is not None:
            primary.append(item)

    if not primary:
        return None
    return CollectionBlock(primary_items=tuple(primary))


def select_summary_roles(profile: DakanuProfile, *, is_season_view: bool = False) -> list[DakanuRole]:
    """优先取 roleScopes.all 以补全助攻/平局字段，无数据时回退 roles。"""
    if not is_season_view and profile.roleScopes is not None and profile.roleScopes.all:
        return profile.roleScopes.all
    return profile.roles


def _tier_baseline_index(segment: int) -> int | None:
    for idx, (_, start, end, _) in enumerate(_TIER_BASELINE_KEYS):
        if start <= segment <= end:
            return idx
    return None


def _radar_scale(value: float | None, low: float, high: float) -> float:
    if value is None or not math.isfinite(value):
        return 0.0
    if high <= low:
        return 50.0
    return max(0.0, min(100.0, (value - low) / (high - low) * 100.0))


def _radar_coord(index: int, total: int, score_pct: float, radius: float = _RADAR_RADIUS) -> tuple[float, float]:
    angle = 2.0 * math.pi * index / total - math.pi / 2.0
    dist = radius * (score_pct / 100.0)
    return _RADAR_CX + math.cos(angle) * dist, _RADAR_CY + math.sin(angle) * dist


def _summary_metric_value(summary: DakanuSummary, key: str) -> float | None:
    if not summary.hasAssistData and key in {"kda", "avgAssist"}:
        return None
    mapping: dict[str, float] = {
        "winRate": summary.winRate,
        "kda": summary.kda,
        "roundAveDamage": summary.roundAveDamage,
        "avgKill": summary.avgKill,
        "avgAssist": summary.avgAssist,
        "avgDeath": summary.avgDeath,
    }
    if key not in mapping:
        return None
    val = float(mapping[key])
    return val if math.isfinite(val) else None


def _bucket_mean_points(
    bucket: DakanuBaselineBucket,
    scale_bounds: list[tuple[float, float]],
) -> str:
    total = len(_RADAR_SPECS)
    coords: list[tuple[float, float]] = []
    for idx, (key, _, _, _, _, max_valid) in enumerate(_RADAR_SPECS):
        metric: DakanuBaselineMetric | None = bucket.metrics.get(key)
        mean_val: float | None = None
        if metric is not None and metric.mean is not None and 0.0 <= metric.mean <= max_valid:
            mean_val = metric.mean
        low, high = scale_bounds[idx]
        coords.append(_radar_coord(idx, total, _radar_scale(mean_val, low, high)))
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)


def _build_radar_block(profile: DakanuProfile, baseline: DakanuBaseline | None) -> RadarBlock | None:
    if baseline is None or profile.summary.rounds <= 0:
        return None
    all_tiers = baseline.tierBaselines.get("all") or {}
    tier_idx = _tier_baseline_index(profile.rank.segment)

    # 收集上个段位、当前段位、下个段位三个基准序列（无匹配时回退全站均值）
    selected: list[tuple[str, DakanuBaselineBucket, str, str, str, str]] = []
    scale_bucket: DakanuBaselineBucket | None = None

    if tier_idx is not None:
        prev_entry: tuple[str, DakanuBaselineBucket] | None = None
        for idx in range(tier_idx - 1, -1, -1):
            key, _, _, label = _TIER_BASELINE_KEYS[idx]
            cand = all_tiers.get(key)
            if cand is not None and cand.metrics:
                prev_entry = (f"{label}均值", cand)
                break

        curr_key, _, _, curr_label = _TIER_BASELINE_KEYS[tier_idx]
        curr_bucket = all_tiers.get(curr_key)
        if curr_bucket is not None and curr_bucket.metrics:
            scale_bucket = curr_bucket

        next_entry: tuple[str, DakanuBaselineBucket] | None = None
        for idx in range(tier_idx + 1, len(_TIER_BASELINE_KEYS)):
            key, _, _, label = _TIER_BASELINE_KEYS[idx]
            cand = all_tiers.get(key)
            if cand is not None and cand.metrics:
                next_entry = (f"{label}均值", cand)
                break

        if prev_entry is not None:
            selected.append((prev_entry[0], prev_entry[1], "#34d399", "rgba(52,211,153,0.06)", "3 3", "1.5"))
        if curr_bucket is not None and curr_bucket.metrics:
            selected.append((f"{curr_label}均值", curr_bucket, "#60a5fa", "rgba(96,165,250,0.12)", "5 3", "1.8"))
        if next_entry is not None:
            selected.append((next_entry[0], next_entry[1], "#f472b6", "rgba(244,114,182,0.06)", "6 2 2 2", "1.6"))

    if not selected:
        fallback = baseline.baselines.get("all")
        if fallback is None or not fallback.metrics:
            return None
        selected.append(("全站均值", fallback, "#60a5fa", "rgba(96,165,250,0.12)", "5 3", "1.8"))
        scale_bucket = fallback

    if scale_bucket is None:
        scale_bucket = baseline.baselines.get("all") or selected[0][1]

    total = len(_RADAR_SPECS)
    scale_bounds: list[tuple[float, float]] = []
    player_coords: list[tuple[float, float]] = []
    labels: list[RadarLabelItem] = []
    has_any_player = False

    for idx, (key, label, _, _, _, _) in enumerate(_RADAR_SPECS):
        m_obj = scale_bucket.metrics.get(key)
        if m_obj is not None:
            raw_low = m_obj.min if m_obj.min is not None else m_obj.p10
            raw_high = m_obj.max if m_obj.max is not None else m_obj.p90
            low = min(raw_low or 0.0, raw_high or 0.0)
            high = max(raw_low or 0.0, raw_high or 0.0)
        else:
            low, high = 0.0, 1.0
        scale_bounds.append((low, high))

        p_val = _summary_metric_value(profile.summary, key)
        if p_val is not None:
            has_any_player = True
        player_coords.append(_radar_coord(idx, total, _radar_scale(p_val, low, high)))

        angle = 2.0 * math.pi * idx / total - math.pi / 2.0
        cos_a = math.cos(angle)
        sin_a = math.sin(angle)
        lx = _RADAR_CX + cos_a * _RADAR_LABEL_RADIUS
        ly = _RADAR_CY + sin_a * _RADAR_LABEL_RADIUS + (4.0 if sin_a > -0.5 else -1.0)
        anchor = "start" if cos_a > 0.25 else ("end" if cos_a < -0.25 else "middle")
        labels.append(RadarLabelItem(x=f"{lx:.1f}", y=f"{ly:.1f}", anchor=anchor, label=label))

    if not has_any_player:
        return None

    baseline_series = tuple(
        RadarSeriesItem(
            label=s_label,
            points=_bucket_mean_points(s_bucket, scale_bounds),
            color=color,
            fill=fill,
            dasharray=dasharray,
            stroke_width=stroke_width,
        )
        for s_label, s_bucket, color, fill, dasharray, stroke_width in selected
    )
    grid_polygons = tuple(
        " ".join(f"{x:.1f},{y:.1f}" for x, y in (_radar_coord(i, total, float(level)) for i in range(total)))
        for level in (25, 50, 75, 100)
    )
    spokes = tuple(
        RadarAxisPoint(x=f"{x:.1f}", y=f"{y:.1f}") for x, y in (_radar_coord(i, total, 100.0) for i in range(total))
    )
    return RadarBlock(
        grid_polygons=grid_polygons,
        spokes=spokes,
        baseline_series=baseline_series,
        player_points=" ".join(f"{x:.1f},{y:.1f}" for x, y in player_coords),
        player_dots=tuple(RadarAxisPoint(x=f"{x:.1f}", y=f"{y:.1f}") for x, y in player_coords),
        labels=tuple(labels),
    )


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
    presence_text, presence_sub, presence_online = _build_presence_line(presence)

    selected_roles = select_summary_roles(profile, is_season_view=assets.is_season_view)
    roles = tuple(
        _build_role_item(
            role,
            assets.role_images[role.roleId] if role.roleId in assets.role_images else "",
            ui,
        )
        for role in selected_roles[:5]
    )
    roles_has_kda = any(bool(item.kda) for item in roles)
    modes = tuple(_build_mode_item(mode) for mode in profile.modes[:3])
    total_damage = _num(summary.damage)
    has_assist_data = summary.hasAssistData

    return SummaryTemplateContext(
        nickname=player.nickname,
        uid=player.id,
        season=profile.meta.currentSeason,
        is_season_view=assets.is_season_view,
        avatar=assets.avatar,
        avatar_frame=assets.avatar_frame,
        region_label=region_label,
        presence_text=presence_text,
        presence_sub=presence_sub,
        presence_online=presence_online,
        clan_name=assets.clan_name,
        level=player.level,
        laud=player.laud,
        previous_names=previous,
        platform_mark=_build_platform_mark(player),
        player_tags=_build_player_badges(player),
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
        collection=_build_collection_block(profile.careerCollect, ui),
        rounds=summary.rounds,
        wins=summary.wins,
        draws=summary.draws,
        losses=summary.losses,
        has_assist_data=has_assist_data,
        win_rate_text=_pct(summary.winRate),
        kills=summary.kills,
        deaths=summary.deaths,
        assists=summary.assists,
        kd_text=f"{summary.kd:.2f}",
        kda_text=f"{summary.kda:.2f}" if has_assist_data else "—",
        total_damage=total_damage,
        avg_damage=_num(summary.avgDamage),
        round_avg_damage=f"{summary.roundAveDamage:.1f}",
        avg_kill=f"{summary.avgKill:.2f}",
        avg_death=f"{summary.avgDeath:.2f}",
        avg_assist=f"{summary.avgAssist:.2f}" if has_assist_data else "—",
        headshot_rate=_pct(summary.headshotRate),
        mvp_rate=_pct(summary.mvpRate),
        mvp_count=summary.mvpCount,
        ranked_strip=_build_ranked_strip(profile.modes),
        radar=_build_radar_block(profile, assets.baseline),
        recent_form=None if assets.is_season_view else _build_recent_form(profile, assets.role_images),
        trend=None if assets.is_season_view else _build_trend(profile, assets),
        activity_hours=None if assets.is_season_view else _build_activity_hours(profile.matches),
        roles=roles,
        roles_has_kda=roles_has_kda,
        modes=modes,
        recent_matches=() if assets.is_season_view else _build_recent_matches(assets, ui),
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
        ui_rank_pedestal=ui.rank_pedestal,
        ui_rank_pill=ui.rank_pill,
        ui_combat_bg_lines=ui.combat_bg_lines,
        ui_combat_center_pill=ui.combat_center_pill,
        ui_progress_fill=ui.progress_fill,
        ui_nameplate_bg=ui.nameplate_bg,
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
            baseline=assets.baseline,
            singularity_floor_score=assets.singularity_floor_score,
        )
    return await render_card(
        "summary_card.html",
        _build_summary_context(profile, resolved_assets),
        width=SUMMARY_CARD_WIDTH,
        default_font_size=14,
    )
