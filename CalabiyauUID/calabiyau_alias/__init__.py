"""卡拉彼丘角色自定义别名管理与查询命令。"""

from gsuid_core.sv import SV
from gsuid_core.bot import Bot
from gsuid_core.models import Event

from .alias_services import (
    add_role_aliases_message,
    list_role_aliases_message,
    remove_role_aliases_message,
)

sv_alias_manage = SV("卡拉彼丘角色别名管理", pm=1)
sv_alias_list = SV("卡拉彼丘角色别名")


@sv_alias_manage.on_command(("添加别名", "增加别名"), block=True)
async def calabiyau_add_role_alias(bot: Bot, ev: Event) -> None:
    await bot.send(await add_role_aliases_message(ev.text))


@sv_alias_manage.on_command(("删除别名", "移除别名"), block=True)
async def calabiyau_remove_role_alias(bot: Bot, ev: Event) -> None:
    await bot.send(await remove_role_aliases_message(ev.text))


@sv_alias_list.on_command(("别名列表", "别名"), block=True)
async def calabiyau_list_role_alias(bot: Bot, ev: Event) -> None:
    await bot.send(await list_role_aliases_message(ev.text))
