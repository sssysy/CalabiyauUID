"""晶源感染卡牌查询命令。"""

from gsuid_core.sv import SV
from gsuid_core.bot import Bot
from gsuid_core.models import Event

from .card_services import parse_card_query, query_zombie_card

sv_card = SV("卡拉彼丘卡牌查询")


@sv_card.on_prefix("卡牌查询", block=True)
async def calabiyau_card_query(bot: Bot, ev: Event) -> None:
    query, parse_error = parse_card_query(ev.text)
    if parse_error is not None:
        await bot.send(parse_error)
        return

    result = await query_zombie_card(query)
    if result.error is not None or result.image is None:
        await bot.send(result.error or "查询卡牌失败，请稍后再试。")
        return
    await bot.send(result.image)
