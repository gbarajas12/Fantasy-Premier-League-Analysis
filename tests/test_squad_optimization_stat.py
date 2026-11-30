"""Tests for findBestSquad's configurable optimization objective
(Analyzer.squadOptimizationStat / Analyzer._getSquadObjectiveValue).

Fully synthetic - real 2025-26 points_per_game data isn't reliably
recoverable from any archived pull on disk (checked: the only raw
bootstrap-static dump left has 274 players missing vs. our trimmed test
fixture and mismatched total_points/now_cost for most of the rest - a
different/stale pull, unsafe to use as ground truth).

Bypasses readDataFromJSON entirely - constructs PlayerData objects by hand
and shrinks the squad shape to 1 player per position (4 total), so the DFS
search space is small enough to trace and verify by hand.
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "lib"))

import analyzer

GK_A, GK_B, DEF_C, MID_D, FWD_E = "PlayerA Alpha", "PlayerB Beta", "PlayerC Gamma", "PlayerD Delta", "PlayerE Epsilon"


def _build_analyzer():
    a = analyzer.Analyzer()
    a.teamIdTbl = {1: analyzer.TeamData("Team One", 1), 2: analyzer.TeamData("Team Two", 2)}
    a.budget = 100
    a.positionCountTbl = [1, 1, 1, 1]
    a.minPositionCountTbl = [1, 1, 1, 1]
    a.maxPositionCountTbl = [1, 1, 1, 1]
    a.startingSquadSize = 4
    a.fullSquadSize = 4
    a.lastCompletedGameWeek = 1  # required: _evaluateStrategy (called from _writeBestSquadToFile)
    # unconditionally does a week-1 lookup before checking lastCompletedGameWeek's loop range

    def addPlayer(firstName, lastName, playerId, totalPoints, nowCost, teamId, positionId, averagePointsPerMatch, weekPoints):
        playerData = analyzer.PlayerData(firstName, lastName, playerId, totalPoints, nowCost, teamId, positionId, averagePointsPerMatch)
        playerData.updateGameWeekTbl(1, weekPoints, nowCost, minutesPlayed=90)
        a.playerNameTbl[playerData.name] = playerData

    # GK: A has more total points, B is cheaper with a higher points-per-match
    addPlayer("PlayerA", "Alpha", 101, totalPoints=10, nowCost=35, teamId=1, positionId=1, averagePointsPerMatch=2.0, weekPoints=10)
    addPlayer("PlayerB", "Beta", 102, totalPoints=8, nowCost=25, teamId=1, positionId=1, averagePointsPerMatch=8.0, weekPoints=8)
    # DEF/MID: sole candidates, always picked regardless of objective
    addPlayer("PlayerC", "Gamma", 103, totalPoints=5, nowCost=20, teamId=1, positionId=2, averagePointsPerMatch=5.0, weekPoints=5)
    addPlayer("PlayerD", "Delta", 104, totalPoints=5, nowCost=20, teamId=1, positionId=3, averagePointsPerMatch=5.0, weekPoints=5)
    # FWD: sole candidate, different team so team1 stays at exactly 3 (maxNumPlayersPerTeam default)
    addPlayer("PlayerE", "Epsilon", 105, totalPoints=5, nowCost=20, teamId=2, positionId=4, averagePointsPerMatch=5.0, weekPoints=5)

    return a


def test_total_points_objective_picks_higher_scoring_gk(tmp_path, capsys):
    a = _build_analyzer()
    outFn = tmp_path / "out_total_points.txt"
    a.findBestSquad(str(outFn), squadStat='total_points')

    # Neither GK dominates the other under total_points (B is cheaper but
    # scores fewer total points), so both survive dominance pruning - the DFS
    # branch-and-bound picks the winner, not the pruning step.
    assert len(a.playerPositionTbl[0]) == 2

    content = outFn.read_text()
    assert GK_A in content
    assert GK_B not in content
    assert "Points Per Match" not in content

    printed = capsys.readouterr().out
    totalPoints = int(printed.strip().split()[0])
    assert totalPoints == 25  # 10 (A) + 5 + 5 + 5


def test_average_points_per_match_objective_picks_better_ppm_gk(tmp_path, capsys):
    a = _build_analyzer()
    outFn = tmp_path / "out_ppm.txt"
    a.findBestSquad(str(outFn), squadStat='average_points_per_match')

    # B is strictly cheaper AND has a higher points-per-match than A, so A is
    # dominance-pruned in _createPlayerPositionTbl itself - real proof the
    # pruning step (not just the DFS) was correctly generalized.
    assert len(a.playerPositionTbl[0]) == 1
    assert a.playerPositionTbl[0][0].name == GK_B

    content = outFn.read_text()
    assert GK_B in content
    assert GK_A not in content
    assert "Average Points Per Match" in content
    assert "8.0" in content  # PlayerB's points-per-match value

    printed = capsys.readouterr().out
    totalPoints = int(printed.strip().split()[0])
    assert totalPoints == 23  # 8 (B, real total points) + 5 + 5 + 5 - stays decoupled from the objective


def test_default_squad_stat_is_total_points(tmp_path, capsys):
    # findBestSquad(outFn) with no squadStat arg must behave identically to
    # squadStat='total_points' - this is what every other real call site relies on.
    a = _build_analyzer()
    outFn = tmp_path / "out_default.txt"
    a.findBestSquad(str(outFn))

    content = outFn.read_text()
    assert GK_A in content
    assert GK_B not in content
    assert "Points Per Match" not in content


def test_invalid_squad_stat_rejected(tmp_path):
    a = _build_analyzer()
    outFn = tmp_path / "out_invalid.txt"
    try:
        a.findBestSquad(str(outFn), squadStat='not_a_real_stat')
        assert False, "expected an AssertionError for an unknown squadStat"
    except AssertionError as e:
        assert "not_a_real_stat" in str(e)


GK_REGULAR, GK_FLASH = "PlayerF Foxtrot", "PlayerG Golf"


def _build_analyzer_with_a_small_sample_gk():
    # 4-gameweek season. GK_FLASH has a higher points-per-match than GK_REGULAR,
    # but only played 1 of the 4 weeks (0 minutes - i.e. no gameWeekTbl entry at
    # all - the other 3), so it's fewer than half: should be excluded from
    # points-per-match optimization entirely, regardless of its ppm value.
    a = analyzer.Analyzer()
    a.teamIdTbl = {1: analyzer.TeamData("Team One", 1), 2: analyzer.TeamData("Team Two", 2)}
    a.budget = 100
    a.positionCountTbl = [1, 1, 1, 1]
    a.minPositionCountTbl = [1, 1, 1, 1]
    a.maxPositionCountTbl = [1, 1, 1, 1]
    a.startingSquadSize = 4
    a.fullSquadSize = 4
    a.lastCompletedGameWeek = 4

    def addPlayer(firstName, lastName, playerId, totalPoints, nowCost, teamId, positionId, averagePointsPerMatch, weeksPlayed):
        playerData = analyzer.PlayerData(firstName, lastName, playerId, totalPoints, nowCost, teamId, positionId, averagePointsPerMatch)
        for weekIdx, weekPoints in weeksPlayed:
            playerData.updateGameWeekTbl(weekIdx, weekPoints, nowCost, minutesPlayed=90)
        a.playerNameTbl[playerData.name] = playerData

    addPlayer("PlayerF", "Foxtrot", 106, totalPoints=20, nowCost=20, teamId=1, positionId=1,
              averagePointsPerMatch=5.0, weeksPlayed=[(1, 5), (2, 5), (3, 5), (4, 5)])
    addPlayer("PlayerG", "Golf", 107, totalPoints=12, nowCost=15, teamId=1, positionId=1,
              averagePointsPerMatch=12.0, weeksPlayed=[(1, 12)])
    # DEF/MID/FWD are sole candidates, each played exactly half the season (2 of
    # 4 weeks) - just enough to survive the games-played filter too.
    addPlayer("PlayerC", "Gamma", 103, totalPoints=10, nowCost=20, teamId=1, positionId=2,
              averagePointsPerMatch=5.0, weeksPlayed=[(1, 5), (2, 5)])
    addPlayer("PlayerD", "Delta", 104, totalPoints=10, nowCost=20, teamId=2, positionId=3,
              averagePointsPerMatch=5.0, weeksPlayed=[(1, 5), (2, 5)])
    addPlayer("PlayerE", "Epsilon", 105, totalPoints=10, nowCost=20, teamId=2, positionId=4,
              averagePointsPerMatch=5.0, weeksPlayed=[(1, 5), (2, 5)])

    return a


def test_average_points_per_match_excludes_players_who_played_fewer_than_half_the_games(tmp_path):
    a = _build_analyzer_with_a_small_sample_gk()
    outFn = tmp_path / "out_ppm_small_sample.txt"
    a.findBestSquad(str(outFn), squadStat='average_points_per_match')

    # GK_FLASH's higher ppm never even gets to compete - it's filtered out before
    # dominance pruning or the DFS see it.
    assert len(a.playerPositionTbl[0]) == 1
    assert a.playerPositionTbl[0][0].name == GK_REGULAR

    content = outFn.read_text()
    assert GK_REGULAR in content
    assert GK_FLASH not in content


def test_median_points_per_match_excludes_players_who_played_fewer_than_half_the_games(tmp_path):
    # Same games-played filter applies to median_points_per_match too.
    a = _build_analyzer_with_a_small_sample_gk()
    outFn = tmp_path / "out_median_small_sample.txt"
    a.findBestSquad(str(outFn), squadStat='median_points_per_match')

    assert len(a.playerPositionTbl[0]) == 1
    assert a.playerPositionTbl[0][0].name == GK_REGULAR

    content = outFn.read_text()
    assert GK_REGULAR in content
    assert GK_FLASH not in content


def test_total_points_keeps_players_with_few_games(tmp_path):
    # the games-played filter only applies under a per-match stat - total_points
    # optimization must still be able to pick GK_FLASH.
    a = _build_analyzer_with_a_small_sample_gk()
    outFn = tmp_path / "out_total_points_small_sample.txt"
    a.findBestSquad(str(outFn), squadStat='total_points')

    assert len(a.playerPositionTbl[0]) == 2


GK_H, GK_I = "PlayerH Hotel", "PlayerI India"


def _build_analyzer_for_average_vs_median():
    # GK_H's one huge match drags its average up but not its median; GK_I is
    # perfectly consistent, so average and median rank these two GKs in
    # opposite order - proof median_points_per_match is computed from the
    # week-by-week data (not just reusing averagePointsPerMatch).
    a = analyzer.Analyzer()
    a.teamIdTbl = {1: analyzer.TeamData("Team One", 1), 2: analyzer.TeamData("Team Two", 2)}
    a.budget = 100
    a.positionCountTbl = [1, 1, 1, 1]
    a.minPositionCountTbl = [1, 1, 1, 1]
    a.maxPositionCountTbl = [1, 1, 1, 1]
    a.startingSquadSize = 4
    a.fullSquadSize = 4
    a.lastCompletedGameWeek = 3

    def addPlayer(firstName, lastName, playerId, totalPoints, nowCost, teamId, positionId, averagePointsPerMatch, weeksPlayed):
        playerData = analyzer.PlayerData(firstName, lastName, playerId, totalPoints, nowCost, teamId, positionId, averagePointsPerMatch)
        for weekIdx, weekPoints in weeksPlayed:
            playerData.updateGameWeekTbl(weekIdx, weekPoints, nowCost, minutesPlayed=90)
        a.playerNameTbl[playerData.name] = playerData

    # GK_H: weeks [1, 1, 100] -> mean 34.0, median 1.0. Same cost as GK_I, so
    # whichever stat values it higher dominance-prunes the other outright.
    addPlayer("PlayerH", "Hotel", 108, totalPoints=102, nowCost=20, teamId=1, positionId=1,
              averagePointsPerMatch=34.0, weeksPlayed=[(1, 1), (2, 1), (3, 100)])
    # GK_I: weeks [10, 10, 10] -> mean 10.0, median 10.0.
    addPlayer("PlayerI", "India", 109, totalPoints=30, nowCost=20, teamId=1, positionId=1,
              averagePointsPerMatch=10.0, weeksPlayed=[(1, 10), (2, 10), (3, 10)])
    # DEF/MID/FWD: sole candidates, played every week.
    addPlayer("PlayerC", "Gamma", 103, totalPoints=15, nowCost=20, teamId=1, positionId=2,
              averagePointsPerMatch=5.0, weeksPlayed=[(1, 5), (2, 5), (3, 5)])
    addPlayer("PlayerD", "Delta", 104, totalPoints=15, nowCost=20, teamId=2, positionId=3,
              averagePointsPerMatch=5.0, weeksPlayed=[(1, 5), (2, 5), (3, 5)])
    addPlayer("PlayerE", "Epsilon", 105, totalPoints=15, nowCost=20, teamId=2, positionId=4,
              averagePointsPerMatch=5.0, weeksPlayed=[(1, 5), (2, 5), (3, 5)])

    return a


def test_average_points_per_match_prefers_the_one_big_week(tmp_path):
    # Equal cost, so this exercises the DFS's own branch-and-bound comparison
    # (not dominance pruning, which - for equal-cost candidates - only ever
    # catches the loser if it happens to sort before the winner).
    a = _build_analyzer_for_average_vs_median()
    outFn = tmp_path / "out_avg.txt"
    a.findBestSquad(str(outFn), squadStat='average_points_per_match')

    content = outFn.read_text()
    assert GK_H in content
    assert GK_I not in content
    assert "Average Points Per Match" in content
    assert "34.0" in content


def test_median_points_per_match_prefers_the_consistent_scorer(tmp_path):
    a = _build_analyzer_for_average_vs_median()
    outFn = tmp_path / "out_median.txt"
    a.findBestSquad(str(outFn), squadStat='median_points_per_match')

    content = outFn.read_text()
    assert GK_I in content
    assert GK_H not in content
    assert "Median Points Per Match" in content
    assert "10.0" in content


GK_STARTER, GK_BENCHED = "PlayerJ Juliett", "PlayerK Kilo"


def _build_analyzer_with_a_recently_benched_gk():
    # 6-gameweek season. GK_BENCHED played weeks 1-3 (3 of 6 games - exactly
    # half, so it clears _hasPlayedEnoughGamesForPerMatchStat on its own) but
    # has 0 minutes in weeks 4-6, the last 3 - should still be excluded from
    # per-match optimization, by _hasPlayedRecently, despite a much higher ppm
    # than GK_STARTER (who played every week).
    a = analyzer.Analyzer()
    a.teamIdTbl = {1: analyzer.TeamData("Team One", 1), 2: analyzer.TeamData("Team Two", 2)}
    a.budget = 100
    a.positionCountTbl = [1, 1, 1, 1]
    a.minPositionCountTbl = [1, 1, 1, 1]
    a.maxPositionCountTbl = [1, 1, 1, 1]
    a.startingSquadSize = 4
    a.fullSquadSize = 4
    a.lastCompletedGameWeek = 6

    def addPlayer(firstName, lastName, playerId, totalPoints, nowCost, teamId, positionId, averagePointsPerMatch, weeksPlayed):
        playerData = analyzer.PlayerData(firstName, lastName, playerId, totalPoints, nowCost, teamId, positionId, averagePointsPerMatch)
        for weekIdx, weekPoints in weeksPlayed:
            playerData.updateGameWeekTbl(weekIdx, weekPoints, nowCost, minutesPlayed=90)
        a.playerNameTbl[playerData.name] = playerData

    addPlayer("PlayerJ", "Juliett", 110, totalPoints=30, nowCost=20, teamId=1, positionId=1,
              averagePointsPerMatch=5.0, weeksPlayed=[(1, 5), (2, 5), (3, 5), (4, 5), (5, 5), (6, 5)])
    addPlayer("PlayerK", "Kilo", 111, totalPoints=36, nowCost=15, teamId=1, positionId=1,
              averagePointsPerMatch=12.0, weeksPlayed=[(1, 12), (2, 12), (3, 12)])
    # DEF/MID/FWD: sole candidates, played every week.
    addPlayer("PlayerC", "Gamma", 103, totalPoints=30, nowCost=20, teamId=1, positionId=2,
              averagePointsPerMatch=5.0, weeksPlayed=[(1, 5), (2, 5), (3, 5), (4, 5), (5, 5), (6, 5)])
    addPlayer("PlayerD", "Delta", 104, totalPoints=30, nowCost=20, teamId=2, positionId=3,
              averagePointsPerMatch=5.0, weeksPlayed=[(1, 5), (2, 5), (3, 5), (4, 5), (5, 5), (6, 5)])
    addPlayer("PlayerE", "Epsilon", 105, totalPoints=30, nowCost=20, teamId=2, positionId=4,
              averagePointsPerMatch=5.0, weeksPlayed=[(1, 5), (2, 5), (3, 5), (4, 5), (5, 5), (6, 5)])

    return a


def test_average_points_per_match_excludes_players_with_no_minutes_in_the_last_3_matches(tmp_path):
    a = _build_analyzer_with_a_recently_benched_gk()
    outFn = tmp_path / "out_avg_benched.txt"
    a.findBestSquad(str(outFn), squadStat='average_points_per_match')

    content = outFn.read_text()
    assert GK_STARTER in content
    assert GK_BENCHED not in content


def test_median_points_per_match_excludes_players_with_no_minutes_in_the_last_3_matches(tmp_path):
    a = _build_analyzer_with_a_recently_benched_gk()
    outFn = tmp_path / "out_median_benched.txt"
    a.findBestSquad(str(outFn), squadStat='median_points_per_match')

    content = outFn.read_text()
    assert GK_STARTER in content
    assert GK_BENCHED not in content


def test_total_points_keeps_players_with_no_recent_minutes(tmp_path):
    # the recent-minutes filter only applies under a per-match stat.
    a = _build_analyzer_with_a_recently_benched_gk()
    outFn = tmp_path / "out_total_points_benched.txt"
    a.findBestSquad(str(outFn), squadStat='total_points')

    # GK_BENCHED (36 points) beats GK_STARTER (30 points) under total_points.
    content = outFn.read_text()
    assert GK_BENCHED in content
    assert GK_STARTER not in content


def test_average_points_per_match_keeps_a_player_whose_only_recent_minutes_are_3_weeks_back(tmp_path):
    # Boundary case: minutes in exactly the oldest of the last 3 weeks (and
    # none since) still counts as "played" within that window - only ALL
    # THREE being 0 minutes should disqualify.
    a = _build_analyzer_with_a_recently_benched_gk()
    benched = a.playerNameTbl[GK_BENCHED]
    benched.updateGameWeekTbl(4, weekPoints=12, weekCost=benched.nowCost, minutesPlayed=90)
    outFn = tmp_path / "out_avg_boundary.txt"
    a.findBestSquad(str(outFn), squadStat='average_points_per_match')

    content = outFn.read_text()
    assert GK_BENCHED in content
    assert GK_STARTER not in content
