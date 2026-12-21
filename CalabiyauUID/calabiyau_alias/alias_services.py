"""卡拉彼丘角色自定义别名增删查服务。"""

import re

from gsuid_core.pool import to_thread

from ..utils.helper.maps import (
    ROLE_NAMES,
    RoleAliasDetail,
    resolve_role_alias,
    get_role_alias_detail,
    get_role_display_names,
    add_custom_role_aliases,
    remove_custom_role_aliases,
)

_ADD_USAGE = "用法：kq添加别名 <角色> <别名1,别名2...>\n示例：kq增加别名 糖猫 小猫,喵喵，喵呜"
_DEL_USAGE = "用法：kq删除别名 <角色> <别名1,别名2...>\n示例：kq移除别名 糖猫 小猫,喵喵"
_LIST_USAGE = "用法：kq别名 [角色] 或 kq别名列表 [角色]"
_SPLIT_RE = re.compile(r"[,，\s]+")


def parse_alias_mutation_args(raw_text: str, usage: str) -> tuple[str, list[str], str | None]:
    """拆分角色查询词与批量别名参数（支持逗号、中文逗号与空白分隔）。"""
    parts = raw_text.strip().split(None, 1)
    if len(parts) < 2:
        return "", [], usage
    role_query = parts[0].strip()
    aliases = [item.strip() for item in _SPLIT_RE.split(parts[1].strip()) if item.strip()]
    if not role_query or not aliases:
        return "", [], usage
    return role_query, aliases, None


def parse_alias_list_query(raw_text: str) -> tuple[str, str | None]:
    """解析别名列表命令参数，支持留空或单个角色查询词。"""
    tokens = raw_text.strip().split()
    if not tokens:
        return "", None
    if len(tokens) > 1:
        return "", _LIST_USAGE
    return tokens[0], None


def _resolve_target_role_id(query: str) -> int | None:
    display_names = get_role_display_names()
    cleaned = query.strip()
    if not cleaned:
        return None
    if cleaned.isascii() and cleaned.isdigit():
        role_id = int(cleaned)
        return role_id if role_id in display_names else None
    return resolve_role_alias(cleaned)


def _refresh_ai_aliases() -> None:
    # 延迟导入以避免插件初始化阶段抢跑加载 calabiyau_ai
    from ..calabiyau_ai.knowledge.aliases import register_calabiyau_aliases

    register_calabiyau_aliases()


def _format_quoted_list(items: tuple[str, ...]) -> str:
    return "、".join(f'"{item}"' for item in items)


def _add_aliases_sync(raw_text: str) -> tuple[str, bool]:
    role_query, aliases, parse_error = parse_alias_mutation_args(raw_text, _ADD_USAGE)
    if parse_error is not None:
        return parse_error, False

    role_id = _resolve_target_role_id(role_query)
    if role_id is None:
        return f'未找到角色 "{role_query}"，请检查输入后重试。', False

    role_name = ROLE_NAMES[role_id][0] if role_id in ROLE_NAMES and ROLE_NAMES[role_id] else str(role_id)
    result = add_custom_role_aliases(role_id, aliases)
    if result.error is not None:
        return result.error, False

    lines: list[str] = []
    if result.added:
        lines.append(f'已为 "{role_name}" 添加别名：{_format_quoted_list(result.added)}')
    if result.restored:
        lines.append(f'已为 "{role_name}" 恢复内置别名：{_format_quoted_list(result.restored)}')
    if result.skipped_self:
        lines.append(f'已跳过（已属于 "{role_name}"）：{_format_quoted_list(result.skipped_self)}')
    for alias, owner_name in result.conflicts:
        lines.append(f'"{alias}" 已被 "{owner_name}" 占用')
    for alias, reason in result.invalid:
        lines.append(f'"{alias}" 无效：{reason}')

    changed = bool(result.added or result.restored)
    if not lines:
        return "未执行任何别名变更。", False
    return "\n".join(lines), changed


def _remove_aliases_sync(raw_text: str) -> str:
    role_query, aliases, parse_error = parse_alias_mutation_args(raw_text, _DEL_USAGE)
    if parse_error is not None:
        return parse_error

    role_id = _resolve_target_role_id(role_query)
    if role_id is None:
        return f'未找到角色 "{role_query}"，请检查输入后重试。'

    role_name = ROLE_NAMES[role_id][0] if role_id in ROLE_NAMES and ROLE_NAMES[role_id] else str(role_id)
    result = remove_custom_role_aliases(role_id, aliases)
    if result.error is not None:
        return result.error

    lines: list[str] = []
    if result.removed_custom:
        lines.append(f'已为 "{role_name}" 删除自定义别名：{_format_quoted_list(result.removed_custom)}')
    if result.muted_builtin:
        lines.append(f'已为 "{role_name}" 屏蔽内置别名：{_format_quoted_list(result.muted_builtin)}')
    for name in result.protected:
        lines.append(f'"{name}" 为默认展示名，不可删除')
    if result.not_found:
        lines.append(f'未在 "{role_name}" 中找到：{_format_quoted_list(result.not_found)}')

    if not lines:
        return "未执行任何别名变更。"
    return "\n".join(lines)


def _format_single_detail(detail: RoleAliasDetail) -> str:
    builtin_text = "、".join(detail.builtin_aliases) if detail.builtin_aliases else "无"
    custom_text = "、".join(detail.custom_aliases) if detail.custom_aliases else "无"
    muted_text = "、".join(detail.muted_builtin_aliases) if detail.muted_builtin_aliases else "无"
    return (
        f'角色："{detail.display_name}"（ID：{detail.role_id}）\n'
        f"内置别名：{builtin_text}\n"
        f"自定义别名：{custom_text}\n"
        f"已屏蔽内置：{muted_text}"
    )


def _format_all_line(detail: RoleAliasDetail) -> str:
    active_aliases = [*detail.builtin_aliases, *detail.custom_aliases]
    alias_text = "、".join(active_aliases) if active_aliases else "无"
    parts = [f'{detail.role_id} "{detail.display_name}"：{alias_text}']
    if detail.custom_aliases:
        parts.append(f"自定义：{'、'.join(detail.custom_aliases)}")
    if detail.muted_builtin_aliases:
        parts.append(f"已屏蔽：{'、'.join(detail.muted_builtin_aliases)}")
    return " | ".join(parts)


def _list_aliases_sync(raw_text: str) -> str:
    query, parse_error = parse_alias_list_query(raw_text)
    if parse_error is not None:
        return parse_error

    if not query:
        display_names = get_role_display_names()
        details = [
            detail for role_id in sorted(display_names) if (detail := get_role_alias_detail(role_id)) is not None
        ]
        if not details:
            return "当前暂无角色别名数据。"
        lines = [f"角色别名列表（共 {len(details)} 名）："]
        lines.extend(_format_all_line(detail) for detail in details)
        return "\n".join(lines)

    role_id = _resolve_target_role_id(query)
    if role_id is None:
        return f'未找到角色 "{query}"，请检查输入后重试。'
    detail = get_role_alias_detail(role_id)
    if detail is None:
        return f'未找到角色 "{query}"，请检查输入后重试。'
    return _format_single_detail(detail)


async def add_role_aliases_message(raw_text: str) -> str:
    message, changed = await to_thread(_add_aliases_sync)(raw_text)
    if changed:
        _refresh_ai_aliases()
    return message


async def remove_role_aliases_message(raw_text: str) -> str:
    return await to_thread(_remove_aliases_sync)(raw_text)


async def list_role_aliases_message(raw_text: str) -> str:
    return await to_thread(_list_aliases_sync)(raw_text)
