"""HTML 卡片模板加载与统一 pytakumi 渲染入口。"""

from pathlib import Path
from dataclasses import replace, dataclass

import jinja2

from gsuid_core.pool import to_thread
from gsuid_core.utils.html_render import render_html_to_bytes

from ...helper.fonts import CALABIYAU_FONT_FAMILY, register_calabiyau_fonts
from ...helper.assets import load_card_bg_data_uri, load_ui_texture_data_uri

CARD_WIDTH = 1200
CARD_DPI = 192
CARD_FOOTER_TEXT = "Create by GsCore & Power by sssysy/CalabiyauUID & Data by 白泉幽奈"

_TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"

_ENV = jinja2.Environment(
    loader=jinja2.FileSystemLoader(str(_TEMPLATE_DIR)),
    autoescape=True,
    trim_blocks=True,
    lstrip_blocks=True,
)


@dataclass(frozen=True)
class CardTemplateContext:
    """HTML 卡片模板上下文基类。"""

    footer_text: str = CARD_FOOTER_TEXT
    bg_uri: str = ""
    ui_topbar_bg: str = ""


def render_template(template_name: str, context: CardTemplateContext) -> str:
    """加载指定单 HTML 模板并渲染为完整文档字符串。"""
    resolved_context = context
    if not resolved_context.bg_uri:
        resolved_context = replace(resolved_context, bg_uri=load_card_bg_data_uri())
    if not resolved_context.ui_topbar_bg:
        resolved_context = replace(resolved_context, ui_topbar_bg=load_ui_texture_data_uri("topbar_bg.png"))
    template = _ENV.get_template(template_name)
    return template.render(data=resolved_context)


async def render_html(
    html_content: str,
    *,
    width: int = CARD_WIDTH,
    default_font_size: float = 14.0,
) -> bytes:
    """按统一 2x DPI 与逻辑宽度参数将 HTML 渲染为 PNG 字节。"""
    await to_thread(register_calabiyau_fonts)()
    return await render_html_to_bytes(
        html_content,
        max_width=width * 2,
        dpi=CARD_DPI,
        root_max_width=width,
        default_font_size=default_font_size,
        font_families=(CALABIYAU_FONT_FAMILY,),
        allow_refit=True,
        image_format="png",
        lang="zh",
    )


async def render_card(
    template_name: str,
    context: CardTemplateContext,
    *,
    width: int = CARD_WIDTH,
    default_font_size: float = 14.0,
) -> bytes:
    """渲染单 HTML 模板并输出 PNG 图片字节。"""
    resolved_context = context
    if not resolved_context.bg_uri:
        bg_uri = await to_thread(load_card_bg_data_uri)()
        resolved_context = replace(resolved_context, bg_uri=bg_uri)
    if not resolved_context.ui_topbar_bg:
        topbar_bg = await to_thread(load_ui_texture_data_uri)("topbar_bg.png")
        resolved_context = replace(resolved_context, ui_topbar_bg=topbar_bg)
    html_content = render_template(template_name, resolved_context)
    return await render_html(
        html_content,
        width=width,
        default_font_size=default_font_size,
    )
