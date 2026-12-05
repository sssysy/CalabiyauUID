"""直播中主播查询卡片渲染、主播订阅编排与定时调度服务。"""

from __future__ import annotations

import asyncio
from datetime import timedelta

from gsuid_core.aps import scheduler
from gsuid_core.models import Event

from ..utils.downloader import download_image
from ..utils.helper.assets import local_avatar_image, read_resized_image_data_uri
from ..utils.helper.ai_bridge import emit_ai_text
from ..utils.api.biligame_wiki import beijing_now
from ..utils.api.dakanu.client import BASE_URL
from ..utils.api.dakanu.requests import fetch_streamers
from ..utils.helper.streamer_remind import (
    subscribe_streamer_reminder,
    sync_streamer_live_reminders,
    unsubscribe_streamer_reminder,
    format_live_streamers_ai_summary,
)
from ..utils.api.dakanu.models.streamer import (
    AggregatedStreamer,
    aggregate_streamers,
    resolve_streamer_media_url,
)
from ..utils.render.html.renderer.streamer_card import (
    StreamerMediaUris,
    render_live_streamers_card,
    render_streamer_live_push_card,
)

_STREAMER_STARTUP_JOB_ID = "klbq_streamer_remind_startup"
_STARTUP_DELAY = timedelta(seconds=30)
_MEDIA_CONCURRENCY = 6
_AVATAR_MAX_SIZE = (160, 160)
_COVER_MAX_SIZE = (640, 360)


async def _load_avatar_data_uri(streamer: AggregatedStreamer) -> str:
    remote_url = resolve_streamer_media_url(streamer.avatar_url, BASE_URL)
    if remote_url is not None:
        cached = await download_image(remote_url)
        uri = await read_resized_image_data_uri(cached, _AVATAR_MAX_SIZE)
        if uri:
            return uri
    if streamer.avatar_id is not None:
        return await read_resized_image_data_uri(local_avatar_image(streamer.avatar_id), _AVATAR_MAX_SIZE)
    return ""


async def _load_cover_data_uri(streamer: AggregatedStreamer) -> str:
    remote_url = resolve_streamer_media_url(streamer.cover_url, BASE_URL)
    if remote_url is None:
        return ""
    cached = await download_image(remote_url)
    return await read_resized_image_data_uri(cached, _COVER_MAX_SIZE)


async def _load_streamer_media(
    streamer: AggregatedStreamer,
    semaphore: asyncio.Semaphore | None = None,
) -> tuple[str, StreamerMediaUris]:
    async def _fetch() -> StreamerMediaUris:
        avatar_uri, cover_uri = await asyncio.gather(
            _load_avatar_data_uri(streamer),
            _load_cover_data_uri(streamer),
        )
        return StreamerMediaUris(avatar_uri=avatar_uri, cover_uri=cover_uri)

    if semaphore is None:
        return streamer.room_url, await _fetch()
    async with semaphore:
        return streamer.room_url, await _fetch()


async def build_live_streamers_card() -> bytes:
    """拉取当前直播中认证主播并渲染为 pytakumi PNG 卡片，同时回传 AI 摘要。"""
    response = await fetch_streamers()
    if response.refreshing and not response.streamers:
        await asyncio.sleep(2.5)
        response = await fetch_streamers()

    aggregated = aggregate_streamers(response.streamers)
    live_items = [item for item in aggregated if item.state == "live"]
    live_items.sort(
        key=lambda item: (
            1 if item.online is not None else 0,
            item.online if item.online is not None else 0,
            item.checked_at,
        ),
        reverse=True,
    )

    semaphore = asyncio.Semaphore(_MEDIA_CONCURRENCY)
    media_pairs = await asyncio.gather(*(_load_streamer_media(item, semaphore) for item in live_items))
    media_map = dict(media_pairs)

    emit_ai_text(format_live_streamers_ai_summary(live_items))
    return await render_live_streamers_card(
        live_items,
        media_map,
        updated_at_ms=response.updatedAt,
    )


async def build_streamer_live_push_card(
    streamer: AggregatedStreamer,
    fallback_ts_ms: int,
) -> bytes:
    """拉取封面与头像缓存并渲染单主播开播提醒 PNG 卡片。"""
    _, media = await _load_streamer_media(streamer)
    return await render_streamer_live_push_card(
        streamer,
        media,
        fallback_ts_ms=fallback_ts_ms,
    )


async def handle_subscribe_streamer(ev: Event, query: str) -> str:
    """处理订阅指定主播开播提醒命令。"""
    return await subscribe_streamer_reminder(ev, query)


async def handle_unsubscribe_streamer(ev: Event, query: str) -> str:
    """处理取消订阅指定主播开播提醒命令。"""
    return await unsubscribe_streamer_reminder(ev, query)


async def run_streamer_remind_sync() -> None:
    """执行一次认证主播开播状态同步与开播推送。"""
    await sync_streamer_live_reminders(build_streamer_live_push_card, allow_notify=True)


def schedule_startup_streamer_sync() -> None:
    """Core 启动后延迟 30 秒执行一次主播状态校准，等待连接就绪。"""
    scheduler.add_job(
        run_streamer_remind_sync,
        "date",
        run_date=beijing_now() + _STARTUP_DELAY,
        id=_STREAMER_STARTUP_JOB_ID,
        replace_existing=True,
    )
