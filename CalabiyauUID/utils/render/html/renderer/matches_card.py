"""历史战绩单列卡片。"""

import asyncio
from datetime import datetime
from dataclasses import replace, dataclass
from collections.abc import Mapping

from ..render import CARD_WIDTH, CardTemplateContext, render_card, render_template
from ....helper.maps import MapInfo, resolve_map
from ....helper.assets import load_ui_texture_data_uri, read_ui_texture_data_uri
from ....helper.recent_matches import MatchView
from ....api.dakanu.models.match import DakanuMatch, DakanuMatchPlayer
from ....api.dakanu.models.player import DakanuProfile


@dataclass(frozen=True)
class MatchCardAssets:
    player_avatar: str
    avatar_images: Mapping[int, str]
    role_images: Mapping[int, str]
    map_images: Mapping[str, str]
    clan_name: str
    badge_mvp: str = ""
    badge_svp: str = ""


@dataclass(frozen=True)
class RosterPlayerItem:
    avatar: str
    initial: str
    nickname: str
    is_target: bool


@dataclass(frozen=True)
class RosterTeamItem:
    players: tuple[RosterPlayerItem, ...]


@dataclass(frozen=True)
class MatchCardItem:
    result_class: str
    result_label: str
    map_asset: str
    map_name: str
    mode_label: str
    played_at: str
    duration: str
    role_asset: str
    badge_text: str
    badge_tone: str
    badge_img: str
    kills: int
    deaths: int
    assists: int
    kda_ratio: str
    participation: str
    my_score: str
    opponent_score: str | None
    delta_text: str
    delta_class: str
    teams: tuple[RosterTeamItem, ...]
    room_id: str
    is_infection: bool = False
    infection_primary: str = ""
    infection_secondary: str = ""
    score_label: str = "得分"


@dataclass(frozen=True)
class MatchesTemplateContext(CardTemplateContext):
    player_avatar: str = ""
    player_initial: str = "?"
    nickname: str = ""
    uid: str = ""
    level: int = 0
    season: str = ""
    clan_name: str = ""
    match_count: int = 0
    matches: tuple[MatchCardItem, ...] = ()


def _date_text(timestamp: int | None) -> str:
    if timestamp is None or timestamp <= 0:
        return "—"
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")


def _duration_text(seconds: int | None) -> str:
    if seconds is None or seconds <= 0:
        return "—"
    minutes, remainder = divmod(max(0, seconds), 60)
    if minutes >= 60:
        hours, minutes = divmod(minutes, 60)
        return f"{hours} 小时 {minutes} 分 {remainder} 秒"
    return f"{minutes} 分 {remainder} 秒"


def _result(result: str) -> tuple[str, str]:
    if result == "win":
        return "胜利", "win"
    if result == "lose":
        return "失败", "lose"
    if result == "draw":
        return "平局", "draw"
    return "未知", "unknown"


def _match_stats(view: MatchView) -> tuple[int, int, int]:
    target = view.target_player
    if target is None:
        match = view.match
        return match.kills or 0, match.deaths or 0, match.assists or 0
    return target.kills, target.deaths, target.assists


def _badge(match: DakanuMatch) -> tuple[str, str]:
    if match.mvp:
        return "MVP", "mvp"
    if match.svp:
        return "SVP", "svp"
    if match.result == "win" and match.myRanking == 1:
        return "MVP", "mvp"
    if match.result == "lose" and match.myRanking == 2:
        return "SVP", "svp"
    return "", ""


def _map_asset(assets: MatchCardAssets, map_info: MapInfo | None) -> str:
    if map_info is None:
        return ""
    if map_info.slug in assets.map_images:
        return assets.map_images[map_info.slug]
    return ""


def _role_asset(assets: MatchCardAssets, role_id: int | None) -> str:
    if role_id is not None and role_id in assets.role_images:
        return assets.role_images[role_id]
    return ""


def _avatar_asset(assets: MatchCardAssets, avatar_id: int) -> str:
    if avatar_id in assets.avatar_images:
        return assets.avatar_images[avatar_id]
    return ""


def _score_parts(match: DakanuMatch) -> tuple[str, str | None, str, str]:
    my_score = "—" if match.myScore is None else str(match.myScore)
    opponent_score = str(match.opponentScore) if match.opponentScore is not None else None
    delta_text = ""
    delta_class = ""
    if match.divisionScoreDelta is not None:
        delta = match.divisionScoreDelta
        delta_class = "is-up" if delta >= 0 else "is-down"
        delta_text = f"+{delta}" if delta >= 0 else str(delta)
    return my_score, opponent_score, delta_text, delta_class


def _build_roster_player(player: DakanuMatchPlayer, avatar: str, is_target: bool) -> RosterPlayerItem:
    return RosterPlayerItem(
        avatar=avatar,
        initial=player.nickname[:1] or "?",
        nickname=player.nickname,
        is_target=is_target,
    )


def _build_roster_teams(view: MatchView, assets: MatchCardAssets) -> tuple[RosterTeamItem, ...]:
    if not view.teams:
        return ()
    target_player_id = view.target_player.playerId if view.target_player is not None else ""
    teams: list[RosterTeamItem] = []
    for team in view.teams[:2]:
        players = tuple(
            _build_roster_player(
                player,
                _avatar_asset(assets, player.avatarId),
                player.isTarget or player.playerId == target_player_id,
            )
            for player in team.players
        )
        teams.append(RosterTeamItem(players=players))
    return tuple(teams)


def _infection_parts(match: DakanuMatch) -> tuple[bool, str, str]:
    mode_upper = match.mode.upper()
    is_infection = "ZOMBIE" in mode_upper or "INFECTION" in mode_upper
    if not is_infection:
        return False, "", ""
    dmg_parts: list[str] = []
    if match.superhumanDamage is not None:
        dmg_parts.append(f"超弦伤 {match.superhumanDamage:,}")
    if match.zombieDamage is not None:
        dmg_parts.append(f"晶源伤 {match.zombieDamage:,}")
    if not dmg_parts and match.damage is not None:
        dmg_parts.append(f"总伤 {match.damage:,}")

    kill_parts: list[str] = []
    if match.superhumanKills is not None:
        kill_parts.append(f"超弦击杀 {match.superhumanKills}")
    if match.zombieKills is not None:
        kill_parts.append(f"晶源击杀 {match.zombieKills}")
    if match.survivorCount is not None:
        kill_parts.append(f"幸存 {match.survivorCount}")

    primary = " · ".join(dmg_parts)
    secondary = " · ".join(kill_parts)
    if not primary and secondary:
        primary, secondary = secondary, ""
    return True, primary, secondary


def build_match_card_item(view: MatchView, assets: MatchCardAssets) -> MatchCardItem:
    match = view.match
    result_label, result_class = _result(match.result)
    role_asset = _role_asset(assets, match.roleId)
    map_info = resolve_map(match.mapId)
    map_asset = _map_asset(assets, map_info)
    if map_info is not None:
        map_name = map_info.name
    elif match.mapName is not None and match.mapName.strip():
        map_name = match.mapName.strip()
    else:
        map_name = "地图未知"
    kills, deaths, assists = _match_stats(view)
    kda_ratio = (kills + assists) / deaths if deaths > 0 else float(kills + assists)
    team_kills = view.target_team_kills if view.target_team_kills is not None else match.teamKills
    participation = ""
    if team_kills is not None and team_kills > 0:
        ratio = round((kills + assists) / team_kills * 100)
        participation = f"击杀参与率 {ratio}%"
    badge_text, badge_tone = _badge(match)
    badge_img = ""
    if badge_tone == "mvp":
        badge_img = assets.badge_mvp
    elif badge_tone == "svp":
        badge_img = assets.badge_svp
    my_score, opponent_score, delta_text, delta_class = _score_parts(match)
    is_infection, infection_primary, infection_secondary = _infection_parts(match)
    score_label = "得分"
    if is_infection and match.myScore is None and match.opponentScore is None and match.performanceScore is not None:
        my_score = f"{match.performanceScore:.0f}"
        opponent_score = None
        score_label = "表现分"
    return MatchCardItem(
        result_class=result_class,
        result_label=result_label,
        map_asset=map_asset,
        map_name=map_name,
        mode_label=match.modeLabel,
        played_at=_date_text(match.playedAt),
        duration=_duration_text(match.durationSeconds),
        role_asset=role_asset,
        badge_text=badge_text,
        badge_tone=badge_tone,
        badge_img=badge_img,
        kills=kills,
        deaths=deaths,
        assists=assists,
        kda_ratio=f"{kda_ratio:.2f}",
        participation=participation,
        my_score=my_score,
        opponent_score=opponent_score,
        delta_text=delta_text,
        delta_class=delta_class,
        teams=_build_roster_teams(view, assets),
        room_id=match.roomId,
        is_infection=is_infection,
        infection_primary=infection_primary,
        infection_secondary=infection_secondary,
        score_label=score_label,
    )


def _build_matches_context(
    profile: DakanuProfile,
    views: list[MatchView],
    assets: MatchCardAssets,
) -> MatchesTemplateContext:
    player = profile.player
    return MatchesTemplateContext(
        player_avatar=assets.player_avatar,
        player_initial=player.nickname[:1] or "?",
        nickname=player.nickname,
        uid=player.id,
        level=player.level,
        season=profile.meta.currentSeason,
        clan_name=assets.clan_name,
        match_count=len(views),
        matches=tuple(build_match_card_item(view, assets) for view in views),
    )


def render_matches_html(profile: DakanuProfile, views: list[MatchView], assets: MatchCardAssets) -> str:
    """生成历史战绩完整 HTML 文档。"""
    resolved = assets
    if not resolved.badge_mvp or not resolved.badge_svp:
        resolved = replace(
            resolved,
            badge_mvp=resolved.badge_mvp or load_ui_texture_data_uri("badge_mvp.png"),
            badge_svp=resolved.badge_svp or load_ui_texture_data_uri("badge_svp.png"),
        )
    return render_template("matches_card.html", _build_matches_context(profile, views, resolved))


async def render_matches_card(profile: DakanuProfile, views: list[MatchView], assets: MatchCardAssets) -> bytes:
    """把历史战绩渲染成 PNG 卡片。"""
    resolved = assets
    if not resolved.badge_mvp or not resolved.badge_svp:
        mvp_uri, svp_uri = await asyncio.gather(
            read_ui_texture_data_uri("badge_mvp.png"),
            read_ui_texture_data_uri("badge_svp.png"),
        )
        resolved = replace(
            resolved,
            badge_mvp=resolved.badge_mvp or mvp_uri,
            badge_svp=resolved.badge_svp or svp_uri,
        )
    return await render_card(
        "matches_card.html",
        _build_matches_context(profile, views, resolved),
        width=CARD_WIDTH,
        default_font_size=14,
    )
