"""Tests for strategies.WorstStatTransferPolicy (sell the worst squad member by
FORM, total points, average or median points per match each week) and the
per-week StatType.AVERAGE_POINTS_PER_MATCH / MEDIAN_POINTS_PER_MATCH it ranks by.
Runs against the 2025-26 fixture data, like test_strategy_comparison.py."""
import random
import statistics
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "season_2025_26"
sys.path.insert(0, str(REPO_ROOT / "lib"))

import analyzer
import strategies
from analyzer import StatType

ALL_STATS = list(strategies.TRANSFER_STAT_NAMES)


@pytest.fixture(scope="module")
def loaded_analyzer():
    a = analyzer.Analyzer()
    a.readDataFromDir(str(FIXTURE_DIR))
    return a


class _SpyPolicy(strategies.TransferPolicy):
    """Records (weekIdx, squad before the transfers, transfers) for each call."""
    def __init__(self, inner):
        self.inner = inner
        self.calls = []

    def prepare(self, a):
        self.inner.prepare(a)

    def selectTransfers(self, a, squadData, weekIdx, weekSquad, weekSubs, rng):
        before = [p for posList in squadData.positionTbl for p in posList]
        transfers = self.inner.selectTransfers(a, squadData, weekIdx, weekSquad, weekSubs, rng)
        self.calls.append((weekIdx, before, list(transfers)))
        return transfers


def _run(a, policy, seed=3):
    a._ensurePriceTables()
    a._setPricesForWeek(a._getStartWeek())
    try:
        start = a._generateRandomSquad(a._buildRandomSquadCandidatePool(), random.Random(seed))
    finally:
        a._setPricesForWeek(None)
    squad = analyzer.SquadData(a.numPositions)
    start.copyTo(squad)
    policy.prepare(a)
    points = a._evaluateStrategy(StatType.TOTAL_POINTS, StatType.TOTAL_POINTS, squad,
                                 transferPolicy=policy, rng=random.Random(0), simulatePrices=True)
    return points, squad


def _assert_legal(a, squad):
    assert [len(posList) for posList in squad.positionTbl] == a.positionCountTbl
    ids = [p.playerId for posList in squad.positionTbl for p in posList]
    assert len(ids) == len(set(ids))
    assert squad.bank >= 0
    teamCounts = {}
    for posList in squad.positionTbl:
        for p in posList:
            teamCounts[p.teamId] = teamCounts.get(p.teamId, 0) + 1
    assert max(teamCounts.values()) <= a.maxNumPlayersPerTeam


def _eligible(a, p, weekIdx):
    return a._hasPlayedEnoughGamesForPerMatchStat(p, weekIdx) and a._hasPlayedRecently(p, weekIdx=weekIdx)


def test_per_match_stats_only_use_the_weeks_played_so_far(loaded_analyzer):
    a = loaded_analyzer
    start = a._getStartWeek()
    checked = 0
    for p in a.playerNameTbl.values():
        played = []
        for weekIdx in range(start, a.lastCompletedGameWeek + 1):
            gw = p.gameWeekTbl.get(weekIdx)
            if gw is None:
                continue
            if gw.statTbl[StatType.MINUTES_PLAYED] > 0:
                played.append(gw.statTbl[StatType.WEEK_POINTS])
            expectedAvg = statistics.mean(played) if played else 0
            expectedMedian = statistics.median(played) if played else 0
            assert gw.statTbl[StatType.AVERAGE_POINTS_PER_MATCH] == pytest.approx(expectedAvg)
            assert gw.statTbl[StatType.MEDIAN_POINTS_PER_MATCH] == pytest.approx(expectedMedian)
            checked += 1
    assert checked > 0


def test_eligibility_defaults_to_the_last_completed_week(loaded_analyzer):
    a = loaded_analyzer
    last = a.lastCompletedGameWeek
    for p in list(a.playerNameTbl.values())[:200]:
        assert a._hasPlayedEnoughGamesForPerMatchStat(p) == a._hasPlayedEnoughGamesForPerMatchStat(p, last)
        assert a._hasPlayedRecently(p) == a._hasPlayedRecently(p, weekIdx=last)


@pytest.mark.parametrize("statType", ALL_STATS)
def test_sells_the_worst_player_by_the_stat_each_week(loaded_analyzer, statType):
    a = loaded_analyzer
    perMatch = statType in strategies.PER_MATCH_TRANSFER_STATS
    spy = _SpyPolicy(strategies.WorstStatTransferPolicy(statType))
    _, squad = _run(a, spy)
    _assert_legal(a, squad)
    numTransfers = 0
    for weekIdx, before, transfers in spy.calls:
        assert len(transfers) <= 1
        if not transfers:
            continue
        numTransfers += 1
        outPlayer, inPlayer = transfers[0]

        def key(p):
            return (_eligible(a, p, weekIdx) if perMatch else True, a._getStatValueForWeek(p, statType, weekIdx))
        assert key(outPlayer) == min(key(p) for p in before)
        assert inPlayer.positionId == outPlayer.positionId
        if perMatch:
            assert _eligible(a, inPlayer, weekIdx)
    assert numTransfers > 0


@pytest.mark.parametrize("makePolicy", [
    lambda statType: strategies.WorstStatTransferPolicy(statType),
    lambda statType: strategies.WorstStatTransferPolicy(statType, waitWeeks=3),
])
def test_form_without_a_window_uses_all_previous_weeks(loaded_analyzer, makePolicy):
    # FORM over every previous week is the season's points so far (over a uniform
    # divisor), so it ranks players exactly like TOTAL_POINTS
    a = loaded_analyzer
    a._computeFormStat(3)  # a short window left over from another strategy must not leak in
    formSpy = _SpyPolicy(makePolicy(StatType.FORM))
    formPoints = _run(a, formSpy)[0]
    for p in list(a.playerNameTbl.values())[:200]:
        for weekIdx in range(a._getStartWeek(), a.lastCompletedGameWeek + 1):
            gw = p.gameWeekTbl.get(weekIdx)
            if gw is not None:
                assert gw.statTbl[StatType.FORM] * (a.lastCompletedGameWeek + 1) == pytest.approx(gw.statTbl[StatType.TOTAL_POINTS])
    totalSpy = _SpyPolicy(makePolicy(StatType.TOTAL_POINTS))
    assert formPoints == _run(a, totalSpy)[0]
    assert [(w, t) for w, _, t in formSpy.calls] == [(w, t) for w, _, t in totalSpy.calls]
    assert any(t for _, _, t in formSpy.calls)


@pytest.mark.parametrize("statType", strategies.PER_MATCH_TRANSFER_STATS)
def test_banked_transfers_by_a_per_match_stat(loaded_analyzer, statType):
    a = loaded_analyzer
    spy = _SpyPolicy(strategies.WorstStatTransferPolicy(statType, waitWeeks=3))
    _, squad = _run(a, spy)
    _assert_legal(a, squad)
    start = a._getStartWeek()
    for weekIdx, _, transfers in spy.calls:
        if (weekIdx - start + 1) % 3 != 0:
            assert transfers == []
        for _, inPlayer in transfers:
            assert _eligible(a, inPlayer, weekIdx)
    assert any(transfers for _, _, transfers in spy.calls)


def test_invalid_settings_are_rejected():
    with pytest.raises(AssertionError):
        strategies.WorstStatTransferPolicy(StatType.COST)
    with pytest.raises(AssertionError):
        strategies.WorstStatTransferPolicy(StatType.TOTAL_POINTS, windowSize=5)
    with pytest.raises(AssertionError):
        strategies.parseTransferStatNames(["form_typo"])
    with pytest.raises(AssertionError):
        strategies.buildDefaultStrategies(transferStats=[StatType.FORM])


def test_stat_strategies_are_named_by_stat():
    stats = strategies.parseTransferStatNames(["total_points", "avg_ppm", "median_ppm"])
    names = [s.name for s in strategies.buildDefaultStrategies(transferWaits=[1, 4], transferStats=stats)]
    for expected in ["transfer_total_points", "transfer_avg_ppm", "transfer_median_ppm",
                     "transfer_total_points_bank4", "transfer_avg_ppm_bank4", "transfer_median_ppm_bank4"]:
        assert expected in names
    assert len(names) == len(set(names))
