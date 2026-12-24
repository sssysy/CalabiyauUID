"""晶源感染卡牌详情与匹配列表 HTML 卡片渲染器。"""

from dataclasses import dataclass

from ..render import CARD_WIDTH, CardTemplateContext, render_card


@dataclass(frozen=True)
class CardTextSegment:
    text: str
    highlight: bool


@dataclass(frozen=True)
class CardLevelView:
    label: str
    segments: tuple[CardTextSegment, ...]


@dataclass(frozen=True)
class CardWeightView:
    stage: str
    value: str


@dataclass(frozen=True)
class CardExclusionView:
    name: str
    desc: str
    frame_uri: str
    emblem_uri: str


@dataclass(frozen=True)
class CardDeckView:
    name: str
    is_core: bool


@dataclass(frozen=True)
class ZombieCardDetailContext(CardTemplateContext):
    card_id: str = ""
    name: str = ""
    team_label: str = ""
    team_slug: str = "human"
    quality_label: str = ""
    quality_slug: str = "blue"
    category_label: str = ""
    accent_slug: str = "blue"
    max_level: int = 1
    star_slots: tuple[int, ...] = ()
    is_global: bool = False
    is_hextech: bool = False
    is_zombie_chase: bool = False
    enabled: bool = True
    hex_weight_text: str = "0"
    hex_number_text: str = "—"
    frame_uri: str = ""
    hex_frame_uri: str = ""
    hex_banner_uri: str = ""
    strinova_emblem: str = ""
    event_hex_glow: str = ""
    event_hex_core: str = ""
    event_bell: str = ""
    icon_uri: str = ""
    preview_desc: str = ""
    max_desc: str = ""
    levels: tuple[CardLevelView, ...] = ()
    show_meta: bool = False
    personal_limit: str = "无限制"
    global_limit: str = "无限制"
    group_text: str = "—"
    weights: tuple[CardWeightView, ...] = ()
    exclusions: tuple[CardExclusionView, ...] = ()
    decks: tuple[CardDeckView, ...] = ()


@dataclass(frozen=True)
class ZombieCardListItemView:
    name: str
    team_label: str
    badge_label: str
    max_level: int
    short_desc: str
    is_global: bool
    is_hextech: bool
    style_class: str
    strip_uri: str
    icon_uri: str


@dataclass(frozen=True)
class ZombieCardListContext(CardTemplateContext):
    query: str = ""
    total: int = 0
    items_view: tuple[ZombieCardListItemView, ...] = ()
    strinova_emblem: str = ""
    event_hex_core: str = ""
    event_bell: str = ""


async def render_zombie_card_detail(context: ZombieCardDetailContext) -> bytes:
    """渲染单张晶源感染卡牌 / 海克斯词条 / 全局规则 PNG 卡片。"""
    return await render_card(
        "zombie_card_detail.html",
        context,
        width=CARD_WIDTH,
        default_font_size=14,
    )


async def render_zombie_card_list(context: ZombieCardListContext) -> bytes:
    """渲染晶源感染卡牌查询多条匹配列表 PNG 卡片。"""
    return await render_card(
        "zombie_card_list.html",
        context,
        width=CARD_WIDTH,
        default_font_size=14,
    )
