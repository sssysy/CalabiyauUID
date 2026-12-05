"""直播中主播列表与主播开播提醒 HTML 卡片渲染器。"""

import io
import base64
from datetime import datetime, timezone, timedelta
from dataclasses import dataclass
from collections.abc import Mapping, Sequence

import qrcode
from PIL import Image, ImageDraw
from qrcode.constants import ERROR_CORRECT_M

from gsuid_core.pool import to_thread

from ..render import CARD_WIDTH, CardTemplateContext, render_card, render_template
from ....api.dakanu.models.streamer import AggregatedStreamer

_BEIJING_TZ = timezone(timedelta(hours=8))
_LIST_COLUMNS = 2
_LIVE_PUSH_CARD_WIDTH = 620
_QR_BORDER_MODULES = 2
_QR_SUPERSAMPLE_SCALE = 24
_QR_OUTPUT_PX = 288
_QR_BG_RGBA = (206, 216, 228, 214)
_QR_FG_RGBA = (24, 29, 38, 255)

_PLATFORM_LOGO_META: dict[str, tuple[str, str, str]] = {
    "bilibili": (
        "M17.813 4.653h.854c1.51.054 2.769.578 3.773 1.574 1.004.995 1.524 2.249 1.56 3.76v7.36c-.036 1.51-.556 2.769-1.56 3.773s-2.262 1.524-3.773 1.56H5.333c-1.51-.036-2.769-.556-3.773-1.56S.036 18.858 0 17.347v-7.36c.036-1.511.556-2.765 1.56-3.76 1.004-.996 2.262-1.52 3.773-1.574h.774l-1.174-1.12a1.234 1.234 0 0 1-.373-.906c0-.356.124-.658.373-.907l.027-.027c.267-.249.573-.373.92-.373.347 0 .653.124.92.373L9.653 4.44c.071.071.134.142.187.213h4.267a.836.836 0 0 1 .16-.213l2.853-2.747c.267-.249.573-.373.92-.373.347 0 .662.151.929.4.267.249.391.551.391.907 0 .355-.124.657-.373.906zM5.333 7.24c-.746.018-1.373.276-1.88.773-.506.498-.769 1.13-.786 1.894v7.52c.017.764.28 1.395.786 1.893.507.498 1.134.756 1.88.773h13.334c.746-.017 1.373-.275 1.88-.773.506-.498.769-1.129.786-1.893v-7.52c-.017-.765-.28-1.396-.786-1.894-.507-.497-1.134-.755-1.88-.773zM8 11.107c.373 0 .684.124.933.373.25.249.383.569.4.96v1.173c-.017.391-.15.711-.4.96-.249.25-.56.374-.933.374s-.684-.125-.933-.374c-.25-.249-.383-.569-.4-.96V12.44c0-.373.129-.689.386-.947.258-.257.574-.386.947-.386zm8 0c.373 0 .684.124.933.373.25.249.383.569.4.96v1.173c-.017.391-.15.711-.4.96-.249.25-.56.374-.933.374s-.684-.125-.933-.374c-.25-.249-.383-.569-.4-.96V12.44c.017-.391.15-.711.4-.96.249-.249.56-.373.933-.373Z",
        "#00aeec",
        "B站",
    ),
    "douyin": (
        "M19.6 7.4a5.5 5.5 0 0 1-3.9-1.7v7.7a6.2 6.2 0 1 1-5.3-6.1v3.2a3.1 3.1 0 1 0 2.2 3V1.5h3.1a5.5 5.5 0 0 0 5.4 5v2.9h-1.5Z",
        "#f8fafc",
        "抖音",
    ),
    "kuaishou": (
        "M18.315 12.264c2.33 0 4.218 1.88 4.218 4.2V19.8c0 2.32-1.888 4.2-4.218 4.2h-6.202a4.218 4.218 0 0 1-4.023-2.938l-3.676 1.833a2.04 2.04 0 0 1-2.731-.903 2.015 2.015 0 0 1-.216-.907v-5.94a2.03 2.03 0 0 1 2.035-2.024 2.044 2.044 0 0 1 .919.218l3.673 1.85a4.218 4.218 0 0 1 4.02-2.925zm-.062 2.162h-6.078c-1.153 0-2.09.921-2.108 2.065v3.247c0 1.148.925 2.081 2.073 2.1h6.113c1.153 0 2.09-.922 2.109-2.065v-3.247a2.104 2.104 0 0 0-2.074-2.1zM4.18 15.72a.554.554 0 0 0-.555.542v3.734a.556.556 0 0 0 .798.496l.01-.004 3.463-1.756V17.51l-3.467-1.73a.557.557 0 0 0-.249-.06zM9.28 0a5.667 5.667 0 0 1 4.98 2.965 4.921 4.921 0 0 1 3.36-1.317c2.714 0 4.913 2.177 4.913 4.863 0 2.686-2.2 4.863-4.912 4.863a4.921 4.921 0 0 1-3.996-2.034 5.651 5.651 0 0 1-4.345 2.034c-3.131 0-5.67-2.546-5.67-5.687C3.61 2.546 6.149 0 9.28 0Zm8.34 3.926c-1.441 0-2.61 1.157-2.61 2.585s1.169 2.585 2.61 2.585c1.443 0 2.612-1.157 2.612-2.585s-1.169-2.585-2.611-2.585zM9.28 2.287a3.395 3.395 0 0 0-3.39 3.4c0 1.877 1.518 3.4 3.39 3.4a3.395 3.395 0 0 0 3.39-3.4c0-1.878-1.518-3.4-3.39-3.4z",
        "#ff5a1f",
        "快手",
    ),
    "youtube": (
        "M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z",
        "#ff3b30",
        "YT",
    ),
    "twitch": (
        "M11.571 4.714h1.715v5.143H11.57zm4.715 0H18v5.143h-1.714zM6 0L1.714 4.286v15.428h5.143V24l4.286-4.286h3.428L22.286 12V0zm14.571 11.143l-3.428 3.428h-3.429l-3 3v-3H6.857V1.714h13.714Z",
        "#a855f7",
        "Twitch",
    ),
    "douyu": ("", "#ff6d38", "斗鱼"),
    "huya": ("", "#f5b041", "虎牙"),
}


@dataclass(frozen=True)
class StreamerMediaUris:
    """单个主播卡片已编码的头像与封面 data URI。"""

    avatar_uri: str = ""
    cover_uri: str = ""


@dataclass(frozen=True)
class LiveStreamerItemView:
    """直播中列表单卡视图。"""

    display_name: str
    initial: str
    platform_key: str
    platform_label: str
    game_state_key: str
    game_state_label: str
    room_title: str
    heat_text: str
    account_label: str
    uid_label: str
    room_short_url: str
    avatar_uri: str
    cover_uri: str


@dataclass(frozen=True)
class LiveStreamersTemplateContext(CardTemplateContext):
    """`live_streamers_card.html` 模板上下文。"""

    live_count: int = 0
    updated_text: str = ""
    rows: tuple[tuple[LiveStreamerItemView | None, ...], ...] = ()


@dataclass(frozen=True)
class StreamerLivePushTemplateContext(CardTemplateContext):
    """`streamer_live_push_card.html` 模板上下文。"""

    display_name: str = ""
    initial: str = "播"
    platform_svg_path: str = ""
    platform_color: str = "#f8fafc"
    platform_short_label: str = ""
    account_hint: str = ""
    room_title: str = "正在直播"
    heat_num: str = ""
    avatar_uri: str = ""
    cover_uri: str = ""
    qr_uri: str = ""


def _platform_display(platform: str) -> tuple[str, str]:
    normalized = platform.strip().lower()
    if normalized == "bilibili":
        return "bilibili", "哔哩哔哩"
    if normalized == "douyin":
        return "douyin", "抖音"
    return "douyin", normalized or "直播"


def _presence_display(presence: str | None) -> tuple[str, str]:
    if presence == "online":
        return "online", "游戏在线"
    if presence == "busy":
        return "online", "游戏中"
    if presence == "away":
        return "offline", "游戏离开"
    if presence == "offline":
        return "offline", "游戏离线"
    if presence == "invisible":
        return "offline", "游戏隐身"
    return "offline", "状态未知"


def _format_heat(online: int | None) -> tuple[str, str]:
    if online is None:
        return "", "-"
    return f"热度 {online:,}", f"{online:,}"


def _short_room_url(room_url: str) -> str:
    cleaned = room_url.strip()
    for prefix in ("https://", "http://"):
        if cleaned.startswith(prefix):
            return cleaned[len(prefix) :]
    return cleaned


def _format_account_label(streamer: AggregatedStreamer) -> str:
    extra_count = len(streamer.accounts) - 1
    if extra_count > 0:
        return f"{streamer.primary_nickname} (+{extra_count}关联号)"
    return streamer.primary_nickname


def _format_time_ms(ts_ms: int, fmt: str) -> str:
    if ts_ms <= 0:
        return ""
    return datetime.fromtimestamp(ts_ms / 1000, tz=_BEIJING_TZ).strftime(fmt)


def _chunk_rows(items: list[LiveStreamerItemView], columns: int) -> tuple[tuple[LiveStreamerItemView | None, ...], ...]:
    if not items:
        return ()
    rows: list[tuple[LiveStreamerItemView | None, ...]] = []
    for start in range(0, len(items), columns):
        chunk: list[LiveStreamerItemView | None] = list(items[start : start + columns])
        while len(chunk) < columns:
            chunk.append(None)
        rows.append(tuple(chunk))
    return tuple(rows)


def _build_live_list_context(
    streamers: Sequence[AggregatedStreamer],
    media_map: Mapping[str, StreamerMediaUris],
    *,
    updated_at_ms: int = 0,
) -> LiveStreamersTemplateContext:
    views: list[LiveStreamerItemView] = []
    for item in streamers:
        media = media_map[item.room_url] if item.room_url in media_map else StreamerMediaUris()
        plat_key, plat_label = _platform_display(item.platform)
        game_key, game_label = _presence_display(item.presence)
        heat_text, _ = _format_heat(item.online)
        views.append(
            LiveStreamerItemView(
                display_name=item.display_name,
                initial=item.display_name[:1] or "播",
                platform_key=plat_key,
                platform_label=plat_label,
                game_state_key=game_key,
                game_state_label=game_label,
                room_title=item.title or "正在直播",
                heat_text=heat_text,
                account_label=_format_account_label(item),
                uid_label=f"UID {item.primary_player_id}",
                room_short_url=_short_room_url(item.room_url),
                avatar_uri=media.avatar_uri,
                cover_uri=media.cover_uri,
            )
        )
    return LiveStreamersTemplateContext(
        live_count=len(views),
        updated_text=_format_time_ms(updated_at_ms, "%H:%M"),
        rows=_chunk_rows(views, _LIST_COLUMNS),
    )


def _platform_logo(platform: str) -> tuple[str, str, str]:
    normalized = platform.strip().lower()
    if normalized in _PLATFORM_LOGO_META:
        return _PLATFORM_LOGO_META[normalized]
    return "", "#cbd5e1", normalized or ""


def _is_in_finder(row_idx: int, col_idx: int, finder_origins: tuple[tuple[int, int], ...]) -> bool:
    return any(r0 <= row_idx < r0 + 7 and c0 <= col_idx < c0 + 7 for r0, c0 in finder_origins)


def _draw_rounded_finder(draw: ImageDraw.ImageDraw, r0: int, c0: int, scale: int) -> None:
    x0 = c0 * scale
    y0 = r0 * scale
    draw.rounded_rectangle(
        (x0, y0, x0 + 7 * scale - 1, y0 + 7 * scale - 1),
        radius=int(scale * 1.9),
        fill=_QR_FG_RGBA,
    )
    draw.rounded_rectangle(
        (x0 + scale, y0 + scale, x0 + 6 * scale - 1, y0 + 6 * scale - 1),
        radius=int(scale * 1.25),
        fill=_QR_BG_RGBA,
    )
    draw.rounded_rectangle(
        (x0 + 2 * scale, y0 + 2 * scale, x0 + 5 * scale - 1, y0 + 5 * scale - 1),
        radius=int(scale * 0.85),
        fill=_QR_FG_RGBA,
    )


def _build_room_qr_data_uri(room_url: str) -> str:
    cleaned = room_url.strip()
    if not cleaned:
        return ""
    qr = qrcode.QRCode(
        version=None,
        error_correction=ERROR_CORRECT_M,
        box_size=1,
        border=_QR_BORDER_MODULES,
    )
    qr.add_data(cleaned)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    size_modules = len(matrix)
    if size_modules <= _QR_BORDER_MODULES * 2 + 7:
        return ""
    scale = _QR_SUPERSAMPLE_SCALE
    canvas_px = size_modules * scale
    img = Image.new("RGBA", (canvas_px, canvas_px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    outer_radius = int(canvas_px * 0.11)
    draw.rounded_rectangle(
        (0, 0, canvas_px - 1, canvas_px - 1),
        radius=outer_radius,
        fill=_QR_BG_RGBA,
    )

    b = _QR_BORDER_MODULES
    finder_origins = (
        (b, b),
        (b, size_modules - b - 7),
        (size_modules - b - 7, b),
    )
    for r0, c0 in finder_origins:
        _draw_rounded_finder(draw, r0, c0, scale)

    dot_pad = scale * 0.08
    for row_idx, row in enumerate(matrix):
        y0 = row_idx * scale + dot_pad
        y1 = (row_idx + 1) * scale - dot_pad
        for col_idx, is_dark in enumerate(row):
            if not is_dark or _is_in_finder(row_idx, col_idx, finder_origins):
                continue
            x0 = col_idx * scale + dot_pad
            x1 = (col_idx + 1) * scale - dot_pad
            draw.ellipse((x0, y0, x1, y1), fill=_QR_FG_RGBA)

    resized = img.resize((_QR_OUTPUT_PX, _QR_OUTPUT_PX), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    resized.save(buf, format="PNG", optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _build_live_push_context(
    streamer: AggregatedStreamer,
    media: StreamerMediaUris,
    *,
    fallback_ts_ms: int = 0,
    qr_uri: str | None = None,
) -> StreamerLivePushTemplateContext:
    _ = fallback_ts_ms
    svg_path, logo_color, short_label = _platform_logo(streamer.platform)
    account_name = _format_account_label(streamer)
    account_hint = account_name if account_name != streamer.display_name else f"UID {streamer.primary_player_id}"
    heat_num = f"{streamer.online:,}" if streamer.online is not None else ""
    resolved_qr_uri = _build_room_qr_data_uri(streamer.room_url) if qr_uri is None else qr_uri
    return StreamerLivePushTemplateContext(
        display_name=streamer.display_name,
        initial=streamer.display_name[:1] or "播",
        platform_svg_path=svg_path,
        platform_color=logo_color,
        platform_short_label=short_label,
        account_hint=account_hint,
        room_title=streamer.title or "正在直播",
        heat_num=heat_num,
        avatar_uri=media.avatar_uri,
        cover_uri=media.cover_uri,
        qr_uri=resolved_qr_uri,
    )


def render_live_streamers_html(
    streamers: Sequence[AggregatedStreamer],
    media_map: Mapping[str, StreamerMediaUris],
    *,
    updated_at_ms: int = 0,
) -> str:
    """生成直播中主播列表卡片 HTML。"""
    context = _build_live_list_context(streamers, media_map, updated_at_ms=updated_at_ms)
    return render_template("live_streamers_card.html", context)


async def render_live_streamers_card(
    streamers: Sequence[AggregatedStreamer],
    media_map: Mapping[str, StreamerMediaUris],
    *,
    updated_at_ms: int = 0,
) -> bytes:
    """将当前直播中主播列表渲染为 PNG 卡片。"""
    context = _build_live_list_context(streamers, media_map, updated_at_ms=updated_at_ms)
    return await render_card(
        "live_streamers_card.html",
        context,
        width=CARD_WIDTH,
        default_font_size=14,
    )


def render_streamer_live_push_html(
    streamer: AggregatedStreamer,
    media: StreamerMediaUris,
    *,
    fallback_ts_ms: int = 0,
) -> str:
    """生成单主播开播提醒推送卡片 HTML。"""
    context = _build_live_push_context(streamer, media, fallback_ts_ms=fallback_ts_ms)
    return render_template("streamer_live_push_card.html", context)


async def render_streamer_live_push_card(
    streamer: AggregatedStreamer,
    media: StreamerMediaUris,
    *,
    fallback_ts_ms: int = 0,
) -> bytes:
    """将单主播开播提醒渲染为 PNG 推送卡片。"""
    qr_uri = await to_thread(_build_room_qr_data_uri)(streamer.room_url)
    context = _build_live_push_context(
        streamer,
        media,
        fallback_ts_ms=fallback_ts_ms,
        qr_uri=qr_uri,
    )
    return await render_card(
        "streamer_live_push_card.html",
        context,
        width=_LIVE_PUSH_CARD_WIDTH,
        default_font_size=14,
    )
