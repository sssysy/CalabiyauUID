"""从 resources/maps.json 组装地图与角色基础 ID 映射关系。"""

import itertools
from pathlib import Path
from functools import lru_cache
from dataclasses import dataclass
from collections.abc import Mapping, Callable

from pydantic import Field, BaseModel, RootModel, ConfigDict, ValidationError
from pypinyin import Style, pinyin, lazy_pinyin

from gsuid_core.logger import logger

from ..utils.paths import RESOURCE_DIR, CUSTOM_ROLE_ALIAS_PATH

MAPS_JSON_PATH: Path = RESOURCE_DIR / "maps.json"
ROLE_DESCS_JSON_PATH: Path = RESOURCE_DIR / "role_descs.json"
_LOG_TAG = "[卡拉彼丘·地图角色配置]"


class MapInfo(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore", frozen=True)

    slug: str
    name: str
    mode: str


@dataclass(frozen=True)
class RoleMeta:
    role_id: int
    faction_code: int
    faction_name: str
    faction_dot_color: str
    faction_text_color: str
    position_code: int
    position_name: str


class _RoleFactionRaw(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    name: str
    dot_color: str
    text_color: str


class _RoleMetaCodeRaw(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    faction_code: int
    position_code: int


class _MapsPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    maps: list[MapInfo] = Field(default_factory=list)
    explicit_map_slugs: dict[int, str] = Field(default_factory=dict)
    explicit_map_names: dict[int, str] = Field(default_factory=dict)
    mode_names: dict[int, str] = Field(default_factory=dict)
    role_names: dict[int, list[str]] = Field(default_factory=dict)
    role_factions: dict[int, _RoleFactionRaw] = Field(default_factory=dict)
    role_positions: dict[int, str] = Field(default_factory=dict)
    role_meta_codes: dict[int, _RoleMetaCodeRaw] = Field(default_factory=dict)


class _RoleAliasOverride(BaseModel):
    model_config = ConfigDict(extra="ignore")

    add: list[str] = Field(default_factory=list)
    remove: list[str] = Field(default_factory=list)


class _RoleAliasFile(RootModel[dict[int, _RoleAliasOverride]]):
    pass


class _RoleDescsFile(RootModel[dict[int, str]]):
    pass


@dataclass(frozen=True)
class RoleAliasAddResult:
    added: tuple[str, ...] = ()
    restored: tuple[str, ...] = ()
    skipped_self: tuple[str, ...] = ()
    conflicts: tuple[tuple[str, str], ...] = ()
    invalid: tuple[tuple[str, str], ...] = ()
    error: str | None = None


@dataclass(frozen=True)
class RoleAliasRemoveResult:
    removed_custom: tuple[str, ...] = ()
    muted_builtin: tuple[str, ...] = ()
    protected: tuple[str, ...] = ()
    not_found: tuple[str, ...] = ()
    error: str | None = None


@dataclass(frozen=True)
class RoleAliasDetail:
    role_id: int
    display_name: str
    builtin_aliases: tuple[str, ...]
    custom_aliases: tuple[str, ...]
    muted_builtin_aliases: tuple[str, ...]


_MAPS: list[MapInfo] = []
_MAP_BY_SLUG: dict[str, MapInfo] = {}
_EXPLICIT_MAP_SLUGS: dict[int, str] = {}
_EXPLICIT_MAP_NAMES: dict[int, str] = {}
_MODE_NAMES: dict[int, str] = {}
_BASE_ROLE_NAMES: dict[int, list[str]] = {}
_CUSTOM_ROLE_OVERRIDES: dict[int, _RoleAliasOverride] = {}

# 保持模块级字典引用不变，重载时原地更新以兼容外部直接 import
ROLE_NAMES: dict[int, list[str]] = {}
ROLE_FACTIONS: dict[int, tuple[str, str, str]] = {}
ROLE_POSITIONS: dict[int, str] = {}
_ROLE_META_CODES: dict[int, tuple[int, int]] = {}
_ROLE_DESCS: dict[int, str] = {}

_loaded_path: Path | None = None
_loaded_mtime_ns: int | None = None
_loaded_alias_path: Path | None = None
_loaded_alias_mtime_ns: int | None = None
_loaded_descs_mtime_ns: int | None = None


def _get_file_mtime_ns(path: Path) -> int | None:
    if not path.is_file():
        return None
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def _read_custom_alias_file(path: Path) -> tuple[dict[int, _RoleAliasOverride] | None, int | None, str | None]:
    if not path.is_file():
        return {}, None, None
    try:
        stat_result = path.stat()
        parsed = _RoleAliasFile.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        logger.warning(f"{_LOG_TAG} 读取 {path.name} 失败：{exc}")
        return None, None, f"自定义别名文件 {path.name} 读取或解析失败，请检查文件格式后再试。"
    return parsed.root, stat_result.st_mtime_ns, None


def _write_custom_alias_file(path: Path, overrides: dict[int, _RoleAliasOverride]) -> str | None:
    cleaned: dict[int, _RoleAliasOverride] = {}
    for role_id in sorted(overrides):
        entry = overrides[role_id]
        add_list = [item.strip() for item in entry.add if item.strip()]
        remove_list = [item.strip() for item in entry.remove if item.strip()]
        if add_list or remove_list:
            cleaned[role_id] = _RoleAliasOverride(add=add_list, remove=remove_list)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_RoleAliasFile(root=cleaned).model_dump_json(indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        logger.warning(f"{_LOG_TAG} 写入 {path.name} 失败：{exc}")
        return f"写入自定义别名文件 {path.name} 失败，请检查目录权限。"
    return None


def _merge_role_names(
    base_roles: Mapping[int, list[str]],
    overrides: Mapping[int, _RoleAliasOverride],
) -> dict[int, list[str]]:
    merged_roles: dict[int, list[str]] = {}
    for role_id, base_list in base_roles.items():
        if not base_list:
            continue
        primary_name = base_list[0].strip()
        if not primary_name:
            continue
        override = overrides.get(role_id)
        remove_norms = (
            {_normalize_role_token(item) for item in override.remove if _normalize_role_token(item)}
            if override is not None
            else set()
        )
        result: list[str] = [primary_name]
        seen_norms: set[str] = {_normalize_role_token(primary_name)}
        for builtin_name in base_list[1:]:
            cleaned = builtin_name.strip()
            norm = _normalize_role_token(cleaned)
            if not cleaned or not norm or norm in remove_norms or norm in seen_norms:
                continue
            result.append(cleaned)
            seen_norms.add(norm)
        if override is not None:
            for custom_name in override.add:
                cleaned = custom_name.strip()
                norm = _normalize_role_token(cleaned)
                if not cleaned or not norm or norm in seen_norms:
                    continue
                result.append(cleaned)
                seen_norms.add(norm)
        merged_roles[role_id] = result
    return merged_roles


def reload_maps_data(path: Path | None = None, alias_path: Path | None = None) -> bool:
    """从 resources/maps.json 与 role_alias.json 重新装载并合并配置表。"""
    global _loaded_path, _loaded_mtime_ns, _loaded_alias_path, _loaded_alias_mtime_ns
    target = path if path is not None else MAPS_JSON_PATH
    alias_target = alias_path if alias_path is not None else CUSTOM_ROLE_ALIAS_PATH
    if not target.is_file():
        logger.warning(f"{_LOG_TAG} 配置文件不存在：{target.name}")
        return False
    try:
        stat_result = target.stat()
        payload = _MapsPayload.model_validate_json(target.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        logger.warning(f"{_LOG_TAG} 读取 {target.name} 失败：{exc}")
        return False

    overrides, alias_mtime_ns, alias_error = _read_custom_alias_file(alias_target)
    if alias_error is not None or overrides is None:
        overrides = {}
        alias_mtime_ns = _get_file_mtime_ns(alias_target)

    maps_list = payload.maps
    explicit_slugs = {map_id: slug for map_id, slug in payload.explicit_map_slugs.items() if slug}
    explicit_names = {map_id: name for map_id, name in payload.explicit_map_names.items() if name}
    mode_names = {mode_code: mode_name for mode_code, mode_name in payload.mode_names.items() if mode_name}
    base_role_names = {
        role_id: cleaned
        for role_id, names in payload.role_names.items()
        if (cleaned := [name.strip() for name in names if name.strip()])
    }
    role_factions = {
        code: (faction.name, faction.dot_color, faction.text_color) for code, faction in payload.role_factions.items()
    }
    role_positions = {code: pos_name for code, pos_name in payload.role_positions.items() if pos_name}
    role_meta_codes = {
        role_id: (meta.faction_code, meta.position_code) for role_id, meta in payload.role_meta_codes.items()
    }
    merged_role_names = _merge_role_names(base_role_names, overrides)

    _MAPS.clear()
    _MAPS.extend(maps_list)
    _MAP_BY_SLUG.clear()
    _MAP_BY_SLUG.update({map_info.slug: map_info for map_info in maps_list})
    _EXPLICIT_MAP_SLUGS.clear()
    _EXPLICIT_MAP_SLUGS.update(explicit_slugs)
    _EXPLICIT_MAP_NAMES.clear()
    _EXPLICIT_MAP_NAMES.update(explicit_names)
    _MODE_NAMES.clear()
    _MODE_NAMES.update(mode_names)
    _BASE_ROLE_NAMES.clear()
    _BASE_ROLE_NAMES.update(base_role_names)
    _CUSTOM_ROLE_OVERRIDES.clear()
    _CUSTOM_ROLE_OVERRIDES.update(overrides)
    ROLE_NAMES.clear()
    ROLE_NAMES.update(merged_role_names)
    ROLE_FACTIONS.clear()
    ROLE_FACTIONS.update(role_factions)
    ROLE_POSITIONS.clear()
    ROLE_POSITIONS.update(role_positions)
    _ROLE_META_CODES.clear()
    _ROLE_META_CODES.update(role_meta_codes)

    _loaded_path = target
    _loaded_mtime_ns = stat_result.st_mtime_ns
    _loaded_alias_path = alias_target
    _loaded_alias_mtime_ns = alias_mtime_ns
    return True


def _ensure_loaded() -> None:
    target = _loaded_path if _loaded_path is not None else MAPS_JSON_PATH
    alias_target = _loaded_alias_path if _loaded_alias_path is not None else CUSTOM_ROLE_ALIAS_PATH
    if not target.is_file():
        return
    current_mtime_ns = _get_file_mtime_ns(target)
    if current_mtime_ns is None:
        return
    current_alias_mtime_ns = _get_file_mtime_ns(alias_target)
    if _loaded_mtime_ns != current_mtime_ns or _loaded_alias_mtime_ns != current_alias_mtime_ns:
        reload_maps_data(target, alias_target)


def resolve_map(map_id: int) -> MapInfo | None:
    """按站点规则解析地图；无法识别时返回 None。"""
    _ensure_loaded()
    base_map: MapInfo | None = None
    if map_id in _EXPLICIT_MAP_SLUGS:
        slug = _EXPLICIT_MAP_SLUGS[map_id]
        if slug in _MAP_BY_SLUG:
            base_map = _MAP_BY_SLUG[slug]
    elif map_id > 0:
        mode_code = map_id // 100
        if mode_code in _MODE_NAMES:
            mode_name = _MODE_NAMES[mode_code]
            mode_maps = [map_info for map_info in _MAPS if map_info.mode == mode_name]
            if mode_maps:
                index = (map_id % 100 - 1) % len(mode_maps)
                base_map = mode_maps[index]

    if map_id in _EXPLICIT_MAP_NAMES:
        explicit_name = _EXPLICIT_MAP_NAMES[map_id]
        if base_map is not None:
            if base_map.name == explicit_name:
                return base_map
            return MapInfo(slug=base_map.slug, name=explicit_name, mode=base_map.mode)
        return MapInfo(slug="", name=explicit_name, mode="")

    return base_map


def _reload_role_descs() -> None:
    global _loaded_descs_mtime_ns
    current_mtime = _get_file_mtime_ns(ROLE_DESCS_JSON_PATH)
    if current_mtime is None:
        _ROLE_DESCS.clear()
        _loaded_descs_mtime_ns = None
        return
    if _loaded_descs_mtime_ns == current_mtime:
        return
    try:
        parsed = _RoleDescsFile.model_validate_json(ROLE_DESCS_JSON_PATH.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        logger.warning(f"{_LOG_TAG} 读取 {ROLE_DESCS_JSON_PATH.name} 失败：{exc}")
        return
    _ROLE_DESCS.clear()
    _ROLE_DESCS.update({role_id: text.strip() for role_id, text in parsed.root.items() if text.strip()})
    _loaded_descs_mtime_ns = current_mtime


def resolve_role_desc(role_id: int) -> str:
    """按角色 ID 读取官方一句话简介；未收录时返回空串。"""
    _reload_role_descs()
    return _ROLE_DESCS[role_id] if role_id in _ROLE_DESCS else ""


def resolve_role_name(role_id: int) -> str | None:
    """按角色 ID 解析基础角色名；未收录时返回 None。"""
    _ensure_loaded()
    if role_id in ROLE_NAMES and ROLE_NAMES[role_id]:
        name = ROLE_NAMES[role_id][0].strip()
        return name if name else None
    return None


def resolve_role_meta(role_id: int) -> RoleMeta | None:
    """按角色 ID 解析阵营与定位展示信息。"""
    _ensure_loaded()
    if role_id not in _ROLE_META_CODES:
        return None
    faction_code, position_code = _ROLE_META_CODES[role_id]
    faction_name = ""
    faction_dot_color = ""
    faction_text_color = ""
    if faction_code in ROLE_FACTIONS:
        faction_name, faction_dot_color, faction_text_color = ROLE_FACTIONS[faction_code]
    position_name = ROLE_POSITIONS[position_code] if position_code in ROLE_POSITIONS else ""
    return RoleMeta(
        role_id=role_id,
        faction_code=faction_code,
        faction_name=faction_name,
        faction_dot_color=faction_dot_color,
        faction_text_color=faction_text_color,
        position_code=position_code,
        position_name=position_name,
    )


def get_role_display_names() -> dict[int, str]:
    """提取基础角色 ID 到正式展示名的映射。"""
    _ensure_loaded()
    display_names: dict[int, str] = {}
    for role_id, names in ROLE_NAMES.items():
        if not names:
            continue
        name = names[0].strip()
        if name:
            display_names[role_id] = name
    return display_names


@dataclass(frozen=True)
class _PinyinVariants:
    default_full: str
    default_initials: str
    heteronym_full: tuple[str, ...]
    heteronym_initials: tuple[str, ...]


def _normalize_role_token(text: str) -> str:
    return "".join(text.split()).replace("·", "").replace("•", "").casefold()


def _expand_pinyin(syllables: list[list[str]], *, limit: int = 64) -> tuple[str, ...]:
    unique_slots = [list(dict.fromkeys(item.casefold() for item in slot if item)) for slot in syllables]
    if not unique_slots or any(not slot for slot in unique_slots):
        return ()
    combos = ("".join(parts) for parts in itertools.product(*unique_slots))
    return tuple(itertools.islice(combos, limit))


@lru_cache(maxsize=512)
def _extract_pinyin_variants(normalized: str) -> _PinyinVariants:
    default_full = "".join(lazy_pinyin(normalized)).casefold()
    default_initials = "".join(lazy_pinyin(normalized, style=Style.FIRST_LETTER)).casefold()
    heteronym_full = _expand_pinyin(pinyin(normalized, style=Style.NORMAL, heteronym=True))
    heteronym_initials = _expand_pinyin(pinyin(normalized, style=Style.FIRST_LETTER, heteronym=True))
    return _PinyinVariants(
        default_full=default_full,
        default_initials=default_initials,
        heteronym_full=heteronym_full,
        heteronym_initials=heteronym_initials,
    )


def _build_role_candidates(raw_names: list[str]) -> tuple[str, ...]:
    candidates: list[str] = []
    for raw_name in raw_names:
        cleaned = raw_name.strip()
        if not cleaned:
            continue
        raw_variants = [cleaned]
        if "·" in cleaned:
            prefix = cleaned.split("·", 1)[0].strip()
            if prefix:
                raw_variants.append(prefix)
        for variant in raw_variants:
            normalized = _normalize_role_token(variant)
            if normalized and normalized not in candidates:
                candidates.append(normalized)
    return tuple(candidates)


def _collect_role_entries(
    extra_roles: Mapping[int, str] | None,
) -> list[tuple[int, tuple[str, ...]]]:
    entries: list[tuple[int, tuple[str, ...]]] = []
    if extra_roles is None:
        for role_id, names in ROLE_NAMES.items():
            entries.append((role_id, _build_role_candidates(names)))
        return entries

    for role_id, names in ROLE_NAMES.items():
        if role_id not in extra_roles:
            continue
        merged = list(names)
        remote_name = extra_roles[role_id].strip()
        if remote_name and remote_name not in merged:
            merged.append(remote_name)
        entries.append((role_id, _build_role_candidates(merged)))
    for role_id, role_name in extra_roles.items():
        if role_id not in ROLE_NAMES:
            entries.append((role_id, _build_role_candidates([role_name])))
    return entries


def _dedupe_aliases(raw_aliases: list[str]) -> list[str]:
    result: list[str] = []
    seen_norms: set[str] = set()
    for raw in raw_aliases:
        cleaned = raw.strip()
        if not cleaned:
            continue
        norm = _normalize_role_token(cleaned)
        if not norm or norm in seen_norms:
            continue
        seen_norms.add(norm)
        result.append(cleaned)
    return result


def _build_explicit_owner_index(effective_roles: Mapping[int, list[str]]) -> dict[str, int]:
    owners: dict[str, int] = {}
    for role_id, names in effective_roles.items():
        for candidate in _build_role_candidates(names):
            if candidate not in owners:
                owners[candidate] = role_id
    return owners


def get_role_alias_detail(role_id: int) -> RoleAliasDetail | None:
    """获取角色默认展示名、当前内置别名、自定义别名与已屏蔽内置别名。"""
    _ensure_loaded()
    base_list = _BASE_ROLE_NAMES.get(role_id)
    if not base_list:
        return None
    primary_name = base_list[0]
    primary_norm = _normalize_role_token(primary_name)
    override = _CUSTOM_ROLE_OVERRIDES.get(role_id)
    remove_norms = (
        {_normalize_role_token(item) for item in override.remove if _normalize_role_token(item)}
        if override is not None
        else set()
    )
    builtin_aliases: list[str] = []
    muted_builtin: list[str] = []
    seen_builtin_norms: set[str] = {primary_norm}
    for name in base_list[1:]:
        norm = _normalize_role_token(name)
        if not norm or norm in seen_builtin_norms:
            continue
        seen_builtin_norms.add(norm)
        if norm in remove_norms:
            muted_builtin.append(name)
        else:
            builtin_aliases.append(name)

    custom_aliases: list[str] = []
    if override is not None:
        seen_custom_norms = set(seen_builtin_norms) - set(remove_norms)
        for name in override.add:
            cleaned = name.strip()
            norm = _normalize_role_token(cleaned)
            if not cleaned or not norm or norm in seen_custom_norms:
                continue
            seen_custom_norms.add(norm)
            custom_aliases.append(cleaned)

    return RoleAliasDetail(
        role_id=role_id,
        display_name=primary_name,
        builtin_aliases=tuple(builtin_aliases),
        custom_aliases=tuple(custom_aliases),
        muted_builtin_aliases=tuple(muted_builtin),
    )


def add_custom_role_aliases(
    role_id: int,
    aliases: list[str],
    alias_path: Path | None = None,
) -> RoleAliasAddResult:
    """批量为指定角色添加自定义别名或恢复已屏蔽的内置别名。"""
    _ensure_loaded()
    if role_id not in _BASE_ROLE_NAMES or not _BASE_ROLE_NAMES[role_id]:
        return RoleAliasAddResult(error=f'未找到角色 ID "{role_id}"。')

    target = alias_path if alias_path is not None else (_loaded_alias_path or CUSTOM_ROLE_ALIAS_PATH)
    overrides, _, read_error = _read_custom_alias_file(target)
    if read_error is not None or overrides is None:
        return RoleAliasAddResult(error=read_error or "读取自定义别名文件失败。")

    effective_roles = _merge_role_names(_BASE_ROLE_NAMES, overrides)
    owners = _build_explicit_owner_index(effective_roles)
    base_list = _BASE_ROLE_NAMES[role_id]
    base_extra_norms = {_normalize_role_token(item) for item in base_list[1:] if _normalize_role_token(item)}
    entry = overrides.setdefault(role_id, _RoleAliasOverride())

    added: list[str] = []
    restored: list[str] = []
    skipped_self: list[str] = []
    conflicts: list[tuple[str, str]] = []
    invalid: list[tuple[str, str]] = []

    for alias in _dedupe_aliases(aliases):
        norm = _normalize_role_token(alias)
        if alias.isascii() and alias.isdigit():
            invalid.append((alias, "不能为纯数字"))
            continue
        owner_id = owners.get(norm)
        if owner_id is not None:
            if owner_id == role_id:
                skipped_self.append(alias)
            else:
                owner_name = effective_roles[owner_id][0] if owner_id in effective_roles else str(owner_id)
                conflicts.append((alias, owner_name))
            continue

        # 新增候选若含间隔号，同时拦截同批次内碰撞其前缀的条目
        candidates = _build_role_candidates([alias])
        prefix_conflict_owner: int | None = None
        for cand in candidates:
            existing_owner = owners.get(cand)
            if existing_owner is not None and existing_owner != role_id:
                prefix_conflict_owner = existing_owner
                break
        if prefix_conflict_owner is not None:
            owner_name = (
                effective_roles[prefix_conflict_owner][0]
                if prefix_conflict_owner in effective_roles
                else str(prefix_conflict_owner)
            )
            conflicts.append((alias, owner_name))
            continue

        removed_norms = {_normalize_role_token(item) for item in entry.remove if _normalize_role_token(item)}
        if norm in base_extra_norms and norm in removed_norms:
            entry.remove = [item for item in entry.remove if _normalize_role_token(item) != norm]
            restored.append(alias)
        else:
            entry.add.append(alias)
            added.append(alias)
        for cand in candidates:
            if cand not in owners:
                owners[cand] = role_id

    if added or restored:
        write_error = _write_custom_alias_file(target, overrides)
        if write_error is not None:
            return RoleAliasAddResult(error=write_error)
        reload_maps_data(_loaded_path, target)

    return RoleAliasAddResult(
        added=tuple(added),
        restored=tuple(restored),
        skipped_self=tuple(skipped_self),
        conflicts=tuple(conflicts),
        invalid=tuple(invalid),
    )


def remove_custom_role_aliases(
    role_id: int,
    aliases: list[str],
    alias_path: Path | None = None,
) -> RoleAliasRemoveResult:
    """批量删除自定义别名，或将非默认展示名的内置别名记入屏蔽列表。"""
    _ensure_loaded()
    if role_id not in _BASE_ROLE_NAMES or not _BASE_ROLE_NAMES[role_id]:
        return RoleAliasRemoveResult(error=f'未找到角色 ID "{role_id}"。')

    target = alias_path if alias_path is not None else (_loaded_alias_path or CUSTOM_ROLE_ALIAS_PATH)
    overrides, _, read_error = _read_custom_alias_file(target)
    if read_error is not None or overrides is None:
        return RoleAliasRemoveResult(error=read_error or "读取自定义别名文件失败。")

    base_list = _BASE_ROLE_NAMES[role_id]
    primary_name = base_list[0]
    primary_norm = _normalize_role_token(primary_name)
    base_extra_by_norm: dict[str, str] = {}
    for item in base_list[1:]:
        norm = _normalize_role_token(item)
        if norm and norm not in base_extra_by_norm:
            base_extra_by_norm[norm] = item

    entry = overrides.setdefault(role_id, _RoleAliasOverride())
    removed_custom: list[str] = []
    muted_builtin: list[str] = []
    protected: list[str] = []
    not_found: list[str] = []

    for alias in _dedupe_aliases(aliases):
        norm = _normalize_role_token(alias)
        matched_custom = [item for item in entry.add if _normalize_role_token(item) == norm]
        remove_norms = {_normalize_role_token(item) for item in entry.remove if _normalize_role_token(item)}

        if matched_custom:
            entry.add = [item for item in entry.add if _normalize_role_token(item) != norm]
            # 若上游后来也收录了同名内置别名，一并屏蔽以保证删除生效
            if norm in base_extra_by_norm and norm != primary_norm and norm not in remove_norms:
                entry.remove.append(base_extra_by_norm[norm])
            removed_custom.append(matched_custom[0])
            continue

        if norm == primary_norm:
            protected.append(primary_name)
            continue

        if norm in base_extra_by_norm and norm not in remove_norms:
            original_builtin = base_extra_by_norm[norm]
            entry.remove.append(original_builtin)
            muted_builtin.append(original_builtin)
            continue

        not_found.append(alias)

    if removed_custom or muted_builtin:
        write_error = _write_custom_alias_file(target, overrides)
        if write_error is not None:
            return RoleAliasRemoveResult(error=write_error)
        reload_maps_data(_loaded_path, target)

    return RoleAliasRemoveResult(
        removed_custom=tuple(removed_custom),
        muted_builtin=tuple(muted_builtin),
        protected=tuple(protected),
        not_found=tuple(not_found),
    )


def resolve_role_alias(
    query: str,
    extra_roles: Mapping[int, str] | None = None,
) -> int | None:
    """按正式名、别名、拼音或首字母解析角色 ID；冲突时取首个命中。"""
    _ensure_loaded()
    normalized_query = _normalize_role_token(query)
    if not normalized_query:
        return None

    entries = _collect_role_entries(extra_roles)
    for role_id, candidates in entries:
        if normalized_query in candidates:
            return role_id

    pinyin_pairs = [
        (role_id, _extract_pinyin_variants(candidate))
        for role_id, candidates in entries
        for candidate in candidates
        if not candidate.isascii()
    ]
    matchers: tuple[Callable[[_PinyinVariants], bool], ...] = (
        lambda variants: normalized_query == variants.default_full,
        lambda variants: normalized_query == variants.default_initials,
        lambda variants: normalized_query in variants.heteronym_full,
        lambda variants: normalized_query in variants.heteronym_initials,
    )
    for matcher in matchers:
        for role_id, variants in pinyin_pairs:
            if matcher(variants):
                return role_id
    return None


reload_maps_data()
