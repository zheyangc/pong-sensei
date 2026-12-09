"""Unit tests for v0.2 multi-game stats & official table tennis serve-rotation rules."""

from pong_sensei.models import RallyItem, TagCode
from pong_sensei.stats import compute_match_stats, recompute_serve_rotation


def _rally(
    seq: int,
    game_no: int = 1,
    winner: str = "me",
    tag: TagCode | None = None,
    server: str = "me",
) -> RallyItem:
    return RallyItem(
        id=f"r{seq}",
        match_id="m1",
        sequence_no=seq,
        game_no=game_no,
        start_sec=seq * 10.0,
        end_sec=seq * 10.0 + 4.0,
        server=server,
        winner=winner,
        tag_code=tag,
    )


def test_serve_rotation_alternates_every_2_and_every_1_at_deuce() -> None:
    rallies = [_rally(i, game_no=1, winner="me") for i in range(1, 24)]
    recompute_serve_rotation(rallies, first_server_by_game={1: "me"})

    servers = [r.server for r in rallies]
    # Points 1-2: me, 3-4: opp, 5-6: me, ..., 19-20: opp
    assert servers[0:6] == ["me", "me", "opponent", "opponent", "me", "me"]
    assert servers[18:20] == ["opponent", "opponent"]
    # Point 21 (index 20, deuce 10-10): me, Point 22: opponent, Point 23: me
    assert servers[20:23] == ["me", "opponent", "me"]


def test_multi_game_stats_and_tag_distribution() -> None:
    # Game 1: me wins 11-2
    g1 = [_rally(i, game_no=1, winner="me", tag=TagCode.FH_WINNER) for i in range(1, 12)] + [
        _rally(12, game_no=1, winner="opponent", tag=TagCode.RECEIVE_ERROR),
        _rally(13, game_no=1, winner="opponent", tag=TagCode.BH_ERROR),
    ]
    # Game 2: opponent wins 11-9 (1 untagged rally left)
    g2 = (
        [_rally(14 + i, game_no=2, winner="opponent", tag=TagCode.RECEIVE_ERROR) for i in range(11)]
        + [_rally(25 + i, game_no=2, winner="me", tag=TagCode.RALLY_WIN) for i in range(9)]
        + [_rally(34, game_no=2, winner="untagged", tag=None)]
    )

    all_rallies = g1 + g2
    recompute_serve_rotation(all_rallies, first_server_by_game={1: "me", 2: "opponent"})
    stats = compute_match_stats(all_rallies)

    assert stats.total_rallies == 34
    assert stats.tagged_rallies == 33
    assert stats.untagged_rallies == 1
    assert stats.games_won == 1
    assert stats.games_lost == 1
    assert len(stats.games) == 2
    assert stats.games[0].my_score == 11
    assert stats.games[0].opponent_score == 2
    assert stats.games[0].game_winner == "me"
    assert stats.games[1].my_score == 9
    assert stats.games[1].opponent_score == 11
    assert stats.games[1].game_winner == "opponent"

    # Top loss tag must be receive_error (12 of 13 losses)
    assert stats.loss_tags[0].tag_code == "receive_error"
    assert stats.loss_tags[0].count == 12
    # Top win tag must be fh_winner (11 of 20 wins)
    assert stats.win_tags[0].tag_code == "fh_winner"
    assert stats.win_tags[0].count == 11
