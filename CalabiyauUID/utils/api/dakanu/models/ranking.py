"""Dakanu 排位排行榜、奇点底分、赛季目录与超弦体榜单模型。"""

from __future__ import annotations

from typing import Any

from pydantic import Field, field_validator, model_validator

from .base import OptInt, OptFloat, DakanuModel, parse_tolerant_list


class DakanuRankType(DakanuModel):
    code: int
    key: str
    label: str


class DakanuRankingEntry(DakanuModel):
    position: int
    playerId: str
    nickname: str
    avatarId: int
    level: int
    borderId: int
    segment: OptInt = None
    wins: OptInt = None
    totalGames: OptInt = None
    roles: list[int] = Field(default_factory=list)
    score: int
    previousScore: OptInt = None
    scoreDelta: OptInt = None
    region: str | None = None
    province: str | None = None
    city: str | None = None
    cityCode: OptInt = None

    @field_validator("roles", mode="before")
    @classmethod
    def _filter_roles(cls, value: Any) -> list[int]:
        if not isinstance(value, list):
            raise ValueError("roles must be a list")
        return [item for item in value if isinstance(item, int) and not isinstance(item, bool)]


class DakanuRankingsBoard(DakanuModel):
    ok: bool = True
    scope: str
    rankType: DakanuRankType
    metricLabel: str
    start: int
    end: int
    total: int
    day: str
    compareDay: str | None = None
    updatedAt: int
    cachedAt: OptInt = None
    entries: list[DakanuRankingEntry] = Field(default_factory=list)
    seasonApplied: bool | None = None
    seasonLabel: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if not isinstance(data, dict) or data.get("ok") is not True or not isinstance(data.get("entries"), list):
            raise ValueError("invalid rankings board payload")
        copied = dict(data)
        copied["entries"] = parse_tolerant_list(DakanuRankingEntry, data["entries"])
        raw_query = data.get("query")
        if isinstance(raw_query, dict) and isinstance(raw_query.get("seasonApplied"), bool):
            copied["seasonApplied"] = raw_query["seasonApplied"]
        return copied


class DakanuRankingFloorCurrent(DakanuModel):
    day: str
    score: int
    position: int
    observedAt: int
    source: str


class DakanuRankingFloor(DakanuModel):
    ok: bool = True
    region: str
    seasonId: int
    current: DakanuRankingFloorCurrent
    yesterdayDelta: OptInt = None


class DakanuRankedSeason(DakanuModel):
    season_id: int
    label: str
    current: bool


class DakanuCurrentSeason(DakanuModel):
    ok: bool = True
    ranked_season: DakanuRankedSeason


class DakanuRankingSeasonItem(DakanuModel):
    season_id: int
    label: str
    current: bool
    rank_types: list[int] = Field(default_factory=list)
    fetched_at: OptInt = None

    @field_validator("rank_types", mode="before")
    @classmethod
    def _filter_rank_types(cls, value: Any) -> list[int]:
        if not isinstance(value, list):
            return []
        return [item for item in value if isinstance(item, int) and not isinstance(item, bool)]


class DakanuRankingSeasons(DakanuModel):
    ok: bool = True
    current: DakanuRankedSeason
    seasons: list[DakanuRankingSeasonItem] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if not isinstance(data, dict) or data.get("ok") is not True or not isinstance(data.get("seasons"), list):
            raise ValueError("invalid ranking seasons payload")
        return {**data, "seasons": parse_tolerant_list(DakanuRankingSeasonItem, data["seasons"])}


class DakanuRoleWeakAgainst(DakanuModel):
    roleId: int
    games: int
    wins: int
    losses: int
    winRate: float
    smoothedWinRate: OptFloat = None


class DakanuMapSideRole(DakanuModel):
    roleId: int
    picks: int
    games: int
    wins: int
    losses: int
    draws: int
    pickRate: float
    winRate: float


class DakanuMapSide(DakanuModel):
    teamId: str
    label: str
    side: str
    roles: list[DakanuMapSideRole] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            raise ValueError("invalid map side payload")
        copied = dict(data)
        copied["roles"] = parse_tolerant_list(DakanuMapSideRole, data.get("roles"))
        return copied


class DakanuMapStat(DakanuModel):
    mapId: int
    games: int
    wins: int
    losses: int
    draws: int
    winRate: float
    sides: list[DakanuMapSide] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            raise ValueError("invalid map stat payload")
        copied = dict(data)
        copied["sides"] = parse_tolerant_list(DakanuMapSide, data.get("sides"))
        return copied


class DakanuRolesRankingEntry(DakanuModel):
    roleId: int
    games: int
    wins: int
    losses: OptInt = None
    draws: OptInt = None
    winRate: float
    appearanceRate: float
    players: int
    pickRate: float
    previousWinRate: OptFloat = None
    winRateDelta: OptFloat = None
    previousAppearanceRate: OptFloat = None
    appearanceRateDelta: OptFloat = None
    previousPickRate: OptFloat = None
    pickRateDelta: OptFloat = None
    weakAgainst: list[DakanuRoleWeakAgainst] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            raise ValueError("invalid roles ranking entry payload")
        copied = dict(data)
        copied["weakAgainst"] = parse_tolerant_list(DakanuRoleWeakAgainst, data.get("weakAgainst"))
        return copied


class DakanuRolesRankingBoard(DakanuModel):
    ok: bool = True
    scope: str
    rankedOnly: bool
    minGames: int
    day: str
    compareDay: str | None = None
    updatedAt: int
    coveredMatches: int
    entries: list[DakanuRolesRankingEntry] = Field(default_factory=list)
    mapStats: list[DakanuMapStat] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if not isinstance(data, dict) or data.get("ok") is not True or not isinstance(data.get("entries"), list):
            raise ValueError("invalid roles ranking board payload")
        copied = dict(data)
        copied["entries"] = parse_tolerant_list(DakanuRolesRankingEntry, data["entries"])
        copied["mapStats"] = parse_tolerant_list(DakanuMapStat, data.get("mapStats"))
        return copied


class DakanuRoleHistoryPoint(DakanuModel):
    day: str
    games: int
    winRate: float
    appearanceRate: float


class DakanuRoleHistory(DakanuModel):
    ok: bool = True
    day: str = ""
    points: list[DakanuRoleHistoryPoint] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if not isinstance(data, dict) or data.get("ok") is not True:
            raise ValueError("invalid role history payload")
        copied = dict(data)
        copied["points"] = parse_tolerant_list(DakanuRoleHistoryPoint, data.get("points"))
        return copied


class DakanuRoleTopPlayer(DakanuModel):
    position: int
    playerId: str
    nickname: str
    avatarId: int = 0
    segment: OptInt = None
    divisionScore: OptInt = None
    games: int = 0
    wins: int = 0
    losses: int = 0
    draws: int = 0
    winRate: float = 0.0
    kda: float = 0.0
    damagePerRound: float = 0.0
    statGames: int = 0
    lastPlayedAt: OptInt = None
    score: float = 0.0


class DakanuRoleTopPlayers(DakanuModel):
    ok: bool = True
    roleId: int = 0
    algorithm: str = ""
    loading: bool = False
    updatedAt: OptInt = None
    minGames: OptInt = None
    minSegment: OptInt = None
    ratedPlayers: int = 0
    entries: list[DakanuRoleTopPlayer] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if not isinstance(data, dict) or data.get("ok") is not True:
            raise ValueError("invalid role top players payload")
        copied = dict(data)
        copied["entries"] = parse_tolerant_list(DakanuRoleTopPlayer, data.get("entries"))
        return copied


class DakanuRoleRecentMatchPlayer(DakanuModel):
    playerId: str = ""
    nickname: str = ""
    avatarId: int = 0
    result: str = ""
    myScore: int = 0
    opponentScore: int = 0
    kills: int = 0
    deaths: int = 0
    assists: int = 0
    damage: int = 0
    rankSegment: OptInt = None
    rankSource: str | None = None


class DakanuRoleRecentMatch(DakanuModel):
    roomId: str = ""
    mapId: int = 0
    playedAt: int = 0
    players: list[DakanuRoleRecentMatchPlayer] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            raise ValueError("invalid role recent match payload")
        copied = dict(data)
        copied["players"] = parse_tolerant_list(DakanuRoleRecentMatchPlayer, data.get("players"))
        return copied


class DakanuRoleRecentMatches(DakanuModel):
    ok: bool = True
    matches: list[DakanuRoleRecentMatch] = Field(default_factory=list)
    nextCursor: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if not isinstance(data, dict) or data.get("ok") is not True:
            raise ValueError("invalid role recent matches payload")
        copied = dict(data)
        copied["matches"] = parse_tolerant_list(DakanuRoleRecentMatch, data.get("matches"))
        return copied
