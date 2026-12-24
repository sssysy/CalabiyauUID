"""晶源感染卡牌本地检索与渲染服务。"""

import re
import json
from typing import Literal
from pathlib import Path
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError

from gsuid_core.pool import to_thread
from gsuid_core.logger import logger

from ..utils.utils.paths import ZOMBIE_CARDS_JSON, ZOMBIE_CARD_ASSET_DIR
from ..utils.helper.assets import image_data_uri
from ..utils.render.html.renderer.zombie_card import (
    CardDeckView,
    CardLevelView,
    CardWeightView,
    CardTextSegment,
    CardExclusionView,
    ZombieCardListContext,
    ZombieCardListItemView,
    ZombieCardDetailContext,
    render_zombie_card_list,
    render_zombie_card_detail,
)

_LOG_TAG = "[卡拉彼丘·卡牌查询]"
_USAGE_TEXT = "用法：kq卡牌查询 <卡牌名 / 关键词 / 卡牌ID>"
_MAX_LIST_ITEMS = 12
_PLACEHOLDER_RE = re.compile(r"\{(\d+)\}")

_TEAM_LABELS: dict[str, str] = {
    "human": "超弦体",
    "zombie": "晶源体",
    "all": "全局",
}
_QUALITY_LABELS: dict[str, str] = {
    "blue": "稀有",
    "purple": "史诗",
    "orange": "传说",
    "none": "规则",
}
_CATEGORY_LABELS: dict[str, str] = {
    "weapon": "武器强化",
    "role": "角色强化",
    "skill": "技能强化",
    "rule": "机制规则",
    "global": "全局规则",
    "hextech": "海克斯词条",
}

CardTeam = Literal["human", "zombie", "all"]
CardQuality = Literal["blue", "purple", "orange", "none"]
CardCategory = Literal["weapon", "role", "skill", "rule", "global", "hextech"]


class ZombieCardLevel(BaseModel):
    level: int
    params: list[float]
    desc: str


class ZombieCardDeckRef(BaseModel):
    name: str
    is_core: bool


class ZombieCardEntry(BaseModel):
    card_id: str
    name: str
    team: CardTeam
    quality: CardQuality
    category: CardCategory
    max_level: int
    desc_template: str
    levels: list[ZombieCardLevel]
    has_icon: bool
    is_zombie_chase: bool
    group_id: int | None
    personal_count: int
    global_count: int
    weights: list[float]
    exclusions: list[str]
    decks: list[ZombieCardDeckRef]
    enabled: bool
    hex_weight: float
    hex_number: int


class ZombieCardCatalog(BaseModel):
    schema_version: int
    generated_at: str
    cards: list[ZombieCardEntry]


@dataclass(frozen=True)
class CardQueryResult:
    image: bytes | None
    error: str | None


_catalog_cache: tuple[int, list[ZombieCardEntry], dict[str, ZombieCardEntry]] | None = None
_ui_uri_cache: dict[str, tuple[int, str]] = {}


def parse_card_query(raw_text: str) -> tuple[str, str | None]:
    """清洗并校验卡牌查询关键词。"""
    query = raw_text.strip()
    if not query:
        return "", _USAGE_TEXT
    return query, None


def _fmt_num(val: float) -> str:
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    return f"{val:.2f}".rstrip("0").rstrip(".")


def _build_segments(template: str, params: list[float]) -> tuple[CardTextSegment, ...]:
    if not template:
        return ()
    segments: list[CardTextSegment] = []
    pos = 0
    for match in _PLACEHOLDER_RE.finditer(template):
        start, end = match.span()
        if start > pos:
            segments.append(CardTextSegment(text=template[pos:start], highlight=False))
        idx = int(match.group(1))
        if 0 <= idx < len(params):
            segments.append(CardTextSegment(text=_fmt_num(params[idx]), highlight=True))
        else:
            segments.append(CardTextSegment(text=match.group(0), highlight=False))
        pos = end
    if pos < len(template):
        segments.append(CardTextSegment(text=template[pos:], highlight=False))
    return tuple(segments)


def _load_catalog_sync() -> tuple[list[ZombieCardEntry], dict[str, ZombieCardEntry]] | None:
    global _catalog_cache
    if not ZOMBIE_CARDS_JSON.is_file():
        return None
    stat = ZOMBIE_CARDS_JSON.stat()
    if _catalog_cache is not None and _catalog_cache[0] == stat.st_mtime_ns:
        return _catalog_cache[1], _catalog_cache[2]

    try:
        raw_text = ZOMBIE_CARDS_JSON.read_text(encoding="utf-8")
        catalog = ZombieCardCatalog.model_validate(json.loads(raw_text))
    except (OSError, json.JSONDecodeError, ValidationError):
        logger.exception(f"{_LOG_TAG} 读取或校验卡牌数据失败：{ZOMBIE_CARDS_JSON}")
        return None

    by_id = {entry.card_id: entry for entry in catalog.cards}
    _catalog_cache = (stat.st_mtime_ns, catalog.cards, by_id)
    return catalog.cards, by_id


def _load_asset_uri_sync(path: Path) -> str:
    if not path.is_file():
        return ""
    stat = path.stat()
    cache_key = str(path)
    cached = _ui_uri_cache.get(cache_key)
    if cached is not None and cached[0] == stat.st_mtime_ns:
        return cached[1]
    try:
        data = path.read_bytes()
    except OSError:
        logger.exception(f"{_LOG_TAG} 读取卡牌素材失败：{path}")
        return ""
    if not data:
        return ""
    uri = image_data_uri(data, path.suffix)
    _ui_uri_cache[cache_key] = (stat.st_mtime_ns, uri)
    return uri


def _ui_path(filename: str) -> Path:
    return ZOMBIE_CARD_ASSET_DIR / "ui" / filename


def _icon_path(card_id: str) -> Path:
    return ZOMBIE_CARD_ASSET_DIR / "icons" / f"{card_id}.png"


def _search_cards(cards: list[ZombieCardEntry], query: str) -> list[ZombieCardEntry]:
    q_lower = query.lower()
    id_matches = [c for c in cards if c.card_id == query]
    if id_matches:
        return id_matches

    exact_name = [c for c in cards if c.name.lower() == q_lower]
    if exact_name:
        return exact_name

    def sort_key(entry: ZombieCardEntry) -> tuple[int, int, str]:
        is_rule = 1 if entry.category in ("global", "hextech") else 0
        return (is_rule, len(entry.name), entry.card_id)

    name_matches = [c for c in cards if q_lower in c.name.lower()]
    if name_matches:
        return sorted(name_matches, key=sort_key)

    desc_matches = [c for c in cards if any(q_lower in lv.desc.lower() for lv in c.levels)]
    return sorted(desc_matches, key=sort_key)


def _accent_slug(entry: ZombieCardEntry) -> str:
    if entry.category == "hextech":
        return "blue" if entry.team == "human" else "red"
    if entry.quality in ("blue", "purple", "orange"):
        return entry.quality
    return "orange"


def _build_detail_context_sync(
    entry: ZombieCardEntry,
    by_id: dict[str, ZombieCardEntry],
) -> ZombieCardDetailContext:
    is_global = entry.category == "global"
    is_hextech = entry.category == "hextech"
    is_rule = is_global or is_hextech

    levels: list[CardLevelView] = []
    for lv in entry.levels:
        if is_global:
            label = "规则"
        elif is_hextech:
            label = "词条"
        else:
            label = f"Lv.{lv.level}"
        levels.append(
            CardLevelView(
                label=label,
                segments=_build_segments(entry.desc_template, lv.params),
            )
        )

    preview_desc = entry.levels[0].desc if entry.levels else entry.desc_template
    max_desc = entry.levels[-1].desc if entry.levels else preview_desc

    frame_uri = ""
    icon_uri = ""
    hex_frame_uri = ""
    hex_banner_uri = ""
    strinova_emblem = ""
    event_hex_glow = ""
    event_hex_core = ""
    event_bell = ""

    if is_global:
        event_hex_glow = _load_asset_uri_sync(_ui_path("event_hex_glow.png"))
        event_hex_core = _load_asset_uri_sync(_ui_path("event_hex_core.png"))
        event_bell = _load_asset_uri_sync(_ui_path("event_bell.png"))
    elif is_hextech:
        hex_name = "hex_red.png" if entry.team == "zombie" else "hex_blue.png"
        hex_frame_uri = _load_asset_uri_sync(_ui_path(hex_name))
        hex_banner_uri = _load_asset_uri_sync(_ui_path("hex_banner.png"))
        strinova_emblem = _load_asset_uri_sync(_ui_path("strinova_emblem.png"))
    else:
        if entry.quality in ("blue", "purple", "orange"):
            frame_uri = _load_asset_uri_sync(_ui_path(f"card_frame_{entry.quality}.png"))
        if entry.has_icon:
            icon_uri = _load_asset_uri_sync(_icon_path(entry.card_id))

    exclusions: list[CardExclusionView] = []
    if entry.exclusions:
        hex_banner_uri = hex_banner_uri or _load_asset_uri_sync(_ui_path("hex_banner.png"))
        default_emblem = _load_asset_uri_sync(_ui_path("strinova_emblem.png"))
        for ex_id in entry.exclusions:
            ex_entry = by_id.get(ex_id)
            if ex_entry is None:
                continue
            ex_desc = ex_entry.levels[0].desc if ex_entry.levels else ex_entry.desc_template
            if ex_entry.category == "hextech":
                ex_frame_name = "hex_red.png" if ex_entry.team == "zombie" else "hex_blue.png"
                ex_frame = _load_asset_uri_sync(_ui_path(ex_frame_name))
                ex_emblem = default_emblem
            elif ex_entry.quality in ("blue", "purple", "orange"):
                ex_frame = _load_asset_uri_sync(_ui_path(f"card_frame_{ex_entry.quality}.png"))
                ex_emblem = _load_asset_uri_sync(_icon_path(ex_entry.card_id)) if ex_entry.has_icon else ""
            else:
                ex_frame = _load_asset_uri_sync(_ui_path("hex_red.png"))
                ex_emblem = default_emblem
            exclusions.append(
                CardExclusionView(
                    name=ex_entry.name,
                    desc=ex_desc,
                    frame_uri=ex_frame,
                    emblem_uri=ex_emblem,
                )
            )

    weights = tuple(
        CardWeightView(stage=f"阶段 {idx}", value=_fmt_num(val)) for idx, val in enumerate(entry.weights, start=1)
    )
    personal_limit = f"{entry.personal_count} 张" if entry.personal_count >= 0 else "无限制"
    global_limit = f"{entry.global_count} 张" if entry.global_count >= 0 else "无限制"
    group_text = f"分组 {entry.group_id}" if entry.group_id is not None else "—"
    hex_number_text = f"{entry.hex_number} 次" if entry.hex_number > 0 else "—"

    return ZombieCardDetailContext(
        card_id=entry.card_id,
        name=entry.name,
        team_label=_TEAM_LABELS[entry.team],
        team_slug=entry.team,
        quality_label=_QUALITY_LABELS[entry.quality],
        quality_slug=entry.quality,
        category_label=_CATEGORY_LABELS[entry.category],
        accent_slug=_accent_slug(entry),
        max_level=entry.max_level,
        star_slots=tuple(range(entry.max_level)),
        is_global=is_global,
        is_hextech=is_hextech,
        is_zombie_chase=entry.is_zombie_chase,
        enabled=entry.enabled,
        hex_weight_text=_fmt_num(entry.hex_weight),
        hex_number_text=hex_number_text,
        frame_uri=frame_uri,
        hex_frame_uri=hex_frame_uri,
        hex_banner_uri=hex_banner_uri,
        strinova_emblem=strinova_emblem,
        event_hex_glow=event_hex_glow,
        event_hex_core=event_hex_core,
        event_bell=event_bell,
        icon_uri=icon_uri,
        preview_desc=preview_desc,
        max_desc=max_desc,
        levels=tuple(levels),
        show_meta=(not is_rule) and bool(entry.weights),
        personal_limit=personal_limit,
        global_limit=global_limit,
        group_text=group_text,
        weights=weights,
        exclusions=tuple(exclusions),
        decks=tuple(CardDeckView(name=d.name, is_core=d.is_core) for d in entry.decks),
    )


def _build_list_context_sync(
    query: str,
    matches: list[ZombieCardEntry],
) -> ZombieCardListContext:
    shown = matches[:_MAX_LIST_ITEMS]
    items_view: list[ZombieCardListItemView] = []
    has_hex = any(c.category == "hextech" for c in shown)
    has_global = any(c.category == "global" for c in shown)

    for entry in shown:
        is_global = entry.category == "global"
        is_hextech = entry.category == "hextech"
        short_desc = entry.levels[0].desc if entry.levels else entry.desc_template
        if is_global:
            style_class = "is-rule is-global"
            strip_uri = ""
            icon_uri = ""
            badge_label = "全局规则"
        elif is_hextech:
            style_class = "is-rule is-hex-zombie" if entry.team == "zombie" else "is-rule is-hex-human"
            strip_uri = ""
            icon_uri = ""
            badge_label = "海克斯词条"
        else:
            style_class = ""
            strip_uri = (
                _load_asset_uri_sync(_ui_path(f"strip_{entry.quality}.png"))
                if entry.quality in ("blue", "purple", "orange")
                else ""
            )
            icon_uri = _load_asset_uri_sync(_icon_path(entry.card_id)) if entry.has_icon else ""
            badge_label = _QUALITY_LABELS[entry.quality]
        items_view.append(
            ZombieCardListItemView(
                name=entry.name,
                team_label=_TEAM_LABELS[entry.team],
                badge_label=badge_label,
                max_level=entry.max_level,
                short_desc=short_desc,
                is_global=is_global,
                is_hextech=is_hextech,
                style_class=style_class,
                strip_uri=strip_uri,
                icon_uri=icon_uri,
            )
        )

    return ZombieCardListContext(
        query=query,
        total=len(matches),
        items_view=tuple(items_view),
        strinova_emblem=_load_asset_uri_sync(_ui_path("strinova_emblem.png")) if has_hex else "",
        event_hex_core=_load_asset_uri_sync(_ui_path("event_hex_core.png")) if has_global else "",
        event_bell=_load_asset_uri_sync(_ui_path("event_bell.png")) if has_global else "",
    )


async def query_zombie_card(query: str) -> CardQueryResult:
    """检索晶源感染卡牌并渲染详情卡或匹配列表卡。"""
    loaded = await to_thread(_load_catalog_sync)()
    if loaded is None:
        return CardQueryResult(
            image=None,
            error="卡牌数据尚未同步或读取失败，请先执行资源同步后再试。",
        )

    cards, by_id = loaded
    matches = _search_cards(cards, query)
    if not matches:
        return CardQueryResult(
            image=None,
            error=f"未找到与「{query}」匹配的晶源感染卡牌或词条。",
        )

    logger.info(f"{_LOG_TAG} 关键词「{query}」命中 {len(matches)} 条")
    if len(matches) == 1:
        detail_ctx = await to_thread(_build_detail_context_sync)(matches[0], by_id)
        image = await render_zombie_card_detail(detail_ctx)
        return CardQueryResult(image=image, error=None)

    list_ctx = await to_thread(_build_list_context_sync)(query, matches)
    image = await render_zombie_card_list(list_ctx)
    return CardQueryResult(image=image, error=None)
