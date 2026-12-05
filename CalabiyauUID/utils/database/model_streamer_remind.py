"""卡拉彼丘认证主播直播状态与开播推送去重表。"""

from typing import TypeVar
from dataclasses import dataclass

from sqlmodel import Field, col, select
from sqlalchemy.ext.asyncio import AsyncSession

from gsuid_core.utils.database.base_models import BaseIDModel, with_session, with_read_session

T_CalabiyauStreamerRemind = TypeVar(
    "T_CalabiyauStreamerRemind",
    bound="CalabiyauStreamerRemind",
)


@dataclass(frozen=True)
class StreamerRemindState:
    """单个直播间的持久化状态快照。"""

    room_url: str
    display_name: str
    last_state: str
    last_offline_at_ts: int
    last_notified_at_ts: int
    last_checked_at_ts: int


@dataclass(frozen=True)
class StreamerStateUpdate:
    """单条待写回的主播直播状态变更。"""

    room_url: str
    display_name: str
    last_state: str
    last_offline_at_ts: int
    last_notified_at_ts: int
    last_checked_at_ts: int


class CalabiyauStreamerRemind(BaseIDModel, table=True):
    """记录认证主播直播间的上次状态与开播推送时间，防止断流重连刷屏。"""

    __table_args__ = {"extend_existing": True}

    room_url: str = Field(default="", unique=True, index=True, title="直播间链接")
    display_name: str = Field(default="", title="主播名称")
    last_state: str = Field(default="", title="上次已知直播状态")
    last_offline_at_ts: int = Field(default=0, title="最近确认离线时间戳")
    last_notified_at_ts: int = Field(default=0, title="最近开播推送时间戳")
    last_checked_at_ts: int = Field(default=0, title="最近检查时间戳")

    @classmethod
    @with_read_session
    async def get_state_map(
        cls: type[T_CalabiyauStreamerRemind],
        session: AsyncSession,
    ) -> dict[str, StreamerRemindState]:
        result = await session.execute(select(cls))
        rows = list(result.scalars().all())
        return {
            row.room_url: StreamerRemindState(
                room_url=row.room_url,
                display_name=row.display_name,
                last_state=row.last_state,
                last_offline_at_ts=row.last_offline_at_ts,
                last_notified_at_ts=row.last_notified_at_ts,
                last_checked_at_ts=row.last_checked_at_ts,
            )
            for row in rows
            if row.room_url
        }

    @classmethod
    @with_session
    async def upsert_states(
        cls: type[T_CalabiyauStreamerRemind],
        session: AsyncSession,
        updates: list[StreamerStateUpdate],
    ) -> None:
        if not updates:
            return
        urls = [item.room_url for item in updates]
        result = await session.execute(select(cls).where(col(cls.room_url).in_(urls)))
        existing = {row.room_url: row for row in result.scalars().all()}
        for item in updates:
            if item.room_url in existing:
                record = existing[item.room_url]
                record.display_name = item.display_name
                record.last_state = item.last_state
                record.last_offline_at_ts = item.last_offline_at_ts
                record.last_notified_at_ts = item.last_notified_at_ts
                record.last_checked_at_ts = item.last_checked_at_ts
            else:
                session.add(
                    cls(
                        room_url=item.room_url,
                        display_name=item.display_name,
                        last_state=item.last_state,
                        last_offline_at_ts=item.last_offline_at_ts,
                        last_notified_at_ts=item.last_notified_at_ts,
                        last_checked_at_ts=item.last_checked_at_ts,
                    )
                )
