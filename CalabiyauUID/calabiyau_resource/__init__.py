"""卡拉彼丘资源强制更新命令。"""

from gsuid_core.sv import SV
from gsuid_core.bot import Bot
from gsuid_core.logger import logger
from gsuid_core.models import Event

from ..utils.helper.resource_sync import update_resources

sv_resource = SV("卡拉彼丘资源", pm=1)


@sv_resource.on_fullmatch("下载全部资源", block=True)
async def calabiyau_download_all_resources(bot: Bot, ev: Event) -> None:
    await bot.send("正在下载卡拉彼丘资源，可能需要较久的时间，请稍候...")
    try:
        result = await update_resources()
    except OSError as exc:
        logger.exception(f"[卡拉彼丘·资源更新] 更新失败：{exc}")
        await bot.send("资源更新失败，请确认服务器已安装 git 后重试。")
        return
    await bot.send(f"资源更新结果：{result.message}")
