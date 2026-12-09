"""Deterministic multi-game stats engine & automatic table tennis serve-rotation rules."""

from __future__ import annotations

from collections import defaultdict
from typing import Literal

from .models import GameStats, MatchStats, PlayerRole, RallyItem, ScorePoint, TagBucket


def _safe_rate(won: int, total: int) -> float:
    return round(won / total, 4) if total > 0 else 0.0


def _other_player(role: PlayerRole) -> PlayerRole:
    return "opponent" if role == "me" else "me"


def recompute_serve_rotation(
    rallies: list[RallyItem],
    first_server_by_game: dict[int, PlayerRole] | None = None,
) -> list[RallyItem]:
    """Derive server for every non-deleted rally using official table tennis rules.

    Rules within each game:
    - Before 10-10 (total_points < 20): server switches every 2 points.
    - At/after 10-10 (deuce, total_points >= 20): server switches every 1 point.
    - Respects `server_overridden=True` on any rally.
    """
    active = [r for r in rallies if not r.is_deleted]
    by_game: dict[int, list[RallyItem]] = defaultdict(list)
    for r in active:
        by_game[r.game_no].append(r)

    first_servers = first_server_by_game or {}
    for game_no, game_rallies in by_game.items():
        game_rallies.sort(key=lambda r: r.sequence_no)
        base_server: PlayerRole = first_servers.get(game_no, game_rallies[0].server)

        for idx, rally in enumerate(game_rallies):
            if rally.server_overridden:
                continue
            if idx < 20:
                switches = idx // 2
            else:
                # 20 points = 10 switches (back to base_server), then alternate every 1 point.
                switches = 10 + (idx - 20)
            rally.server = base_server if (switches % 2 == 0) else _other_player(base_server)

    return rallies


def _infer_game_winner(my_score: int, opp_score: int) -> Literal["me", "opponent", "in_progress"]:
    if my_score >= 11 and (my_score - opp_score) >= 2:
        return "me"
    if opp_score >= 11 and (opp_score - my_score) >= 2:
        return "opponent"
    return "in_progress"


def compute_match_stats(rallies: list[RallyItem]) -> MatchStats:
    """Compute exact per-game and whole-match statistics from tagged rallies."""
    active = sorted((r for r in rallies if not r.is_deleted), key=lambda r: r.sequence_no)
    by_game: dict[int, list[RallyItem]] = defaultdict(list)
    for r in active:
        by_game[r.game_no].append(r)

    game_stats_list: list[GameStats] = []
    games_won = 0
    games_lost = 0

    total_tagged = 0
    total_my_points = 0
    total_opp_points = 0
    total_serve = 0
    total_serve_won = 0
    total_receive = 0
    total_receive_won = 0

    loss_tag_counts: dict[str, int] = defaultdict(int)
    win_tag_counts: dict[str, int] = defaultdict(int)

    for game_no in sorted(by_game.keys()):
        g_rallies = by_game[game_no]
        my_score = 0
        opp_score = 0
        g_serve = 0
        g_serve_won = 0
        g_receive = 0
        g_receive_won = 0
        g_tagged = 0
        cur_win = 0
        max_win = 0
        cur_loss = 0
        max_loss = 0
        progression: list[ScorePoint] = []

        for r in g_rallies:
            if r.winner == "untagged":
                continue

            g_tagged += 1
            total_tagged += 1

            if r.server == "me":
                g_serve += 1
                total_serve += 1
                if r.winner == "me":
                    g_serve_won += 1
                    total_serve_won += 1
            else:
                g_receive += 1
                total_receive += 1
                if r.winner == "me":
                    g_receive_won += 1
                    total_receive_won += 1

            if r.winner == "me":
                my_score += 1
                total_my_points += 1
                cur_win += 1
                cur_loss = 0
                max_win = max(max_win, cur_win)
                if r.tag_code is not None:
                    win_tag_counts[r.tag_code.value] += 1
            else:
                opp_score += 1
                total_opp_points += 1
                cur_loss += 1
                cur_win = 0
                max_loss = max(max_loss, cur_loss)
                if r.tag_code is not None:
                    loss_tag_counts[r.tag_code.value] += 1

            progression.append(
                ScorePoint(
                    rally_id=r.id,
                    sequence_no=r.sequence_no,
                    game_no=game_no,
                    me_score=my_score,
                    opponent_score=opp_score,
                    diff=my_score - opp_score,
                    winner=r.winner,
                )
            )

        g_winner = _infer_game_winner(my_score, opp_score)
        if g_winner == "me":
            games_won += 1
        elif g_winner == "opponent":
            games_lost += 1

        game_stats_list.append(
            GameStats(
                game_no=game_no,
                total_rallies=len(g_rallies),
                tagged_rallies=g_tagged,
                my_score=my_score,
                opponent_score=opp_score,
                first_server=g_rallies[0].server,
                game_winner=g_winner,
                serve_points_total=g_serve,
                serve_points_won=g_serve_won,
                serve_win_rate=_safe_rate(g_serve_won, g_serve),
                receive_points_total=g_receive,
                receive_points_won=g_receive_won,
                receive_win_rate=_safe_rate(g_receive_won, g_receive),
                longest_win_streak=max_win,
                longest_loss_streak=max_loss,
                score_progression=progression,
            )
        )

    loss_buckets = [
        TagBucket(
            tag_code=code,
            count=cnt,
            share=_safe_rate(cnt, total_opp_points),
        )
        for code, cnt in sorted(loss_tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    win_buckets = [
        TagBucket(
            tag_code=code,
            count=cnt,
            share=_safe_rate(cnt, total_my_points),
        )
        for code, cnt in sorted(win_tag_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    return MatchStats(
        total_rallies=len(active),
        tagged_rallies=total_tagged,
        untagged_rallies=len(active) - total_tagged,
        games_won=games_won,
        games_lost=games_lost,
        my_total_points=total_my_points,
        opponent_total_points=total_opp_points,
        overall_win_rate=_safe_rate(total_my_points, total_tagged),
        serve_points_total=total_serve,
        serve_points_won=total_serve_won,
        serve_win_rate=_safe_rate(total_serve_won, total_serve),
        receive_points_total=total_receive,
        receive_points_won=total_receive_won,
        receive_win_rate=_safe_rate(total_receive_won, total_receive),
        games=game_stats_list,
        loss_tags=loss_buckets,
        win_tags=win_buckets,
    )
