"""Dakanu 全站与分段位多维数据基准模型。"""

from __future__ import annotations

from pydantic import Field

from .base import OptInt, ZeroInt, EmptyStr, OptFloat, DakanuModel


class DakanuBaselineMetric(DakanuModel):
    p10: OptFloat = None
    p25: OptFloat = None
    p50: OptFloat = None
    p75: OptFloat = None
    p90: OptFloat = None
    min: OptFloat = None
    max: OptFloat = None
    mean: OptFloat = None
    sample: OptInt = None


class DakanuBaselineBucket(DakanuModel):
    scope: EmptyStr = ""
    minGames: ZeroInt = 0
    players: ZeroInt = 0
    rounds: ZeroInt = 0
    updatedAt: OptInt = None
    metrics: dict[str, DakanuBaselineMetric | None] = Field(default_factory=dict)


class DakanuBaseline(DakanuModel):
    ok: bool = True
    seasonId: OptInt = None
    seasonLabel: str | None = None
    baselines: dict[str, DakanuBaselineBucket | None] = Field(default_factory=dict)
    tierBaselines: dict[str, dict[str, DakanuBaselineBucket | None]] = Field(default_factory=dict)
