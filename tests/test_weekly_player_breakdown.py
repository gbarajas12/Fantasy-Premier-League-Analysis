"""Tests for weekly_player_data.getWeeklyBreakdown (behind
prog/weeklyPlayerBreakdown.py), which computes one player's week-by-week stat
breakdown directly from the raw JSON files grab_fpl_data.py writes, without
going through Analyzer. Loads the real season_2025_26 fixture (same one
test_score_squad.py uses) and cross-checks against Analyzer's own per-week
stats for the same player, computed the normal way.
"""
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "season_2025_26"
sys.path.insert(0, str(REPO_ROOT / "lib"))

import analyzer
import fpl_data_files
import weekly_player_data
from analyzer import StatType


def _load_analyzer():
    a = analyzer.Analyzer()
    a.readDataFromDir(str(FIXTURE_DIR))
    return a


def _read_json(fn):
    with open(FIXTURE_DIR / fn) as fIn:
        return json.load(fIn)


def _some_player_name(a):
    # any player with more than a couple of gameweeks of data
    return next(name for name, playerData in sorted(a.playerNameTbl.items()) if len(playerData.gameWeekTbl) > 2)


def test_weekly_breakdown_matches_analyzer_for_a_real_player():
    a = _load_analyzer()
    playerName = _some_player_name(a)
    playerData = a.playerNameTbl[playerName]

    bootstrapData = _read_json(fpl_data_files.TOP_LEVEL_FN)
    gameweekPlayerData = _read_json(fpl_data_files.GAMEWEEK_PLAYER_FN)
    costHistoryData = _read_json(fpl_data_files.GAMEWEEK_COST_FN)

    breakdown = weekly_player_data.getWeeklyBreakdown(bootstrapData, gameweekPlayerData, playerName, costHistoryData)

    assert len(breakdown) == a.lastCompletedGameWeek
    for row in breakdown:
        gwData = playerData.gameWeekTbl[row['week']]
        assert row['cost'] == gwData.statTbl[StatType.COST] / 10.0
        assert row['weekPoints'] == gwData.statTbl[StatType.WEEK_POINTS]
        assert row['minutesPlayed'] == gwData.statTbl[StatType.MINUTES_PLAYED]
        assert row['totalPoints'] == gwData.statTbl[StatType.TOTAL_POINTS]
        assert row['form'] == gwData.statTbl[StatType.FORM]
        assert row['medianPoints'] == gwData.statTbl[StatType.MEDIAN_POINTS]


def test_unknown_player_name_gives_clear_error():
    bootstrapData = _read_json(fpl_data_files.TOP_LEVEL_FN)
    gameweekPlayerData = _read_json(fpl_data_files.GAMEWEEK_PLAYER_FN)
    try:
        weekly_player_data.getWeeklyBreakdown(bootstrapData, gameweekPlayerData, "Not A Real Player")
        assert False, "expected an AssertionError for the unknown player"
    except AssertionError as e:
        assert "Not A Real Player" in str(e)


def test_without_cost_history_falls_back_to_current_price():
    bootstrapData = _read_json(fpl_data_files.TOP_LEVEL_FN)
    gameweekPlayerData = _read_json(fpl_data_files.GAMEWEEK_PLAYER_FN)
    a = _load_analyzer()
    playerName = _some_player_name(a)
    nowCost = next(e['now_cost'] for e in bootstrapData['elements']
                   if "%s %s" % (e['first_name'], e['second_name']) == playerName)

    breakdown = weekly_player_data.getWeeklyBreakdown(bootstrapData, gameweekPlayerData, playerName)

    assert all(row['cost'] == nowCost / 10.0 for row in breakdown)
