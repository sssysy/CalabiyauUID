"""向 GsCore HTML 渲染器增量注册资源仓库中的官方字体。"""

from typing import Literal

from gsuid_core.logger import logger
from gsuid_core.utils.html_render import register_html_font

from .assets import local_font_file

CALABIYAU_FONT_FAMILY = "CalabiyauUID-Sans"
_PLUGIN_NAME = "CalabiyauUID"
_LOG_TAG = "[卡拉彼丘·卡片渲染]"

_FONT_SPECS: tuple[tuple[str, float, Literal["normal", "italic"]], ...] = (
    ("Calabiyau-Regular.ttf", 400.0, "normal"),
    ("Calabiyau-Bold.ttf", 700.0, "normal"),
    ("Calabiyau-Regular-Italic.ttf", 400.0, "italic"),
    ("Calabiyau-Bold-Italic.ttf", 700.0, "italic"),
)

_fonts_registered = False


def register_calabiyau_fonts(*, force: bool = False) -> bool:
    """读取 resources/assets/fonts/ 下的官方字体并注册到共享渲染器。"""
    global _fonts_registered
    if _fonts_registered and not force:
        return True

    registered_count = 0
    for filename, weight, style in _FONT_SPECS:
        font_path = local_font_file(filename)
        if font_path is None:
            continue
        ok = register_html_font(
            font_path,
            name=CALABIYAU_FONT_FAMILY,
            weight=weight,
            style=style,
            plugin=_PLUGIN_NAME,
        )
        if ok:
            registered_count += 1

    if registered_count > 0:
        _fonts_registered = True
        logger.info(f"{_LOG_TAG} 已注册官方字体 {CALABIYAU_FONT_FAMILY}（{registered_count} 项）")
        return True

    # 首次同步未完成前不置位，允许后续资源拉取完成后重试
    return False
