"""Tests for strategies.WorstStatTransferPolicy's waitWeeks: saving up free transfers (one
added per week, at most 5 banked) and spending them all every waitWeeks weeks.
Runs against the 2025-26 fixture data, like test_strategy_comparison.py."""
import random
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "season_2025_26"
sys.path.insert(0, str(REPO_ROOT / "lib"))

import analyzer
import strategies
from analyzer import StatType

WINDOW = 5


@pytest.fixture(scope="module")
def loaded_analyzer():
    a = analyzer.Analyzer()
    a.readDataFromDir(str(FIXTURE_DIR))
    return a


class _SpyPolicy(strategies.TransferPolicy):
    """Records {weekIdx: transfers} for each trial run through it."""
    def __init__(self, inner):
        self.inner = inner
        self.weeks = {}

    def prepare(self, a):
        self.inner.prepare(a)

    def selectTransfers(self, a, squadData, weekIdx, weekSquad, weekSubs, rng):
        transfers = self.inner.selectTransfers(a, squadData, weekIdx, weekSquad, weekSubs, rng)
        self.weeks[weekIdx] = list(transfers)
        return transfers


def _starting_squad(a, seed):
    a._ensurePriceTables()
    a._setPricesForWeek(a._getStartWeek())
    try:
        pool = a._buildRandomSquadCandidatePool()
        return a._generateRandomSquad(pool, random.Random(seed))
    finally:
        a._setPricesForWeek(None)


def _run(a, policy, seed=3):
    squad = analyzer.SquadData(a.numPositions)
    _starting_squad(a, seed).copyTo(squad)
    policy.prepare(a)
    points = a._evaluateStrategy(analyzer.StatType.TOTAL_POINTS, analyzer.StatType.TOTAL_POINTS, squad,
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


@pytest.mark.parametrize("waitWeeks", [1, 2, 3, 5, 7])
def test_transfers_only_every_wait_weeks_using_the_banked_free_transfers(loaded_analyzer, waitWeeks):
    a = loaded_analyzer
    spy = _SpyPolicy(strategies.WorstStatTransferPolicy(StatType.FORM, WINDOW, waitWeeks))
    _, squad = _run(a, spy)
    _assert_legal(a, squad)
    start = a._getStartWeek()
    assert sorted(spy.weeks) == list(range(start, a.lastCompletedGameWeek))
    for weekIdx, transfers in spy.weeks.items():
        if (weekIdx - start + 1) % waitWeeks != 0:
            assert transfers == [], f"transferred in week {weekIdx} while waiting"
        else:
            # every batch finds replacements in the real data, so it uses all the banked ones
            assert len(transfers) == min(waitWeeks, strategies.WorstStatTransferPolicy.MAX_FREE_TRANSFERS)
    assert any(spy.weeks.values())


def test_state_resets_between_trials(loaded_analyzer):
    a = loaded_analyzer
    policy = strategies.WorstStatTransferPolicy(StatType.FORM, WINDOW, 4)
    first, _ = _run(a, policy, seed=8)
    second, _ = _run(a, policy, seed=8)
    assert first == second


@pytest.mark.parametrize("waitWeeks", [1, 2])
def test_a_free_transfer_with_no_replacement_stays_banked(loaded_analyzer, monkeypatch, waitWeeks):
    a = loaded_analyzer
    start = a._getStartWeek()
    firstBatchWeek = start + waitWeeks - 1
    realFind = a._findReplacementPlayer

    def findNothingInFirstBatch(statType, weekIdx, *args):
        return None if weekIdx == firstBatchWeek else realFind(statType, weekIdx, *args)

    monkeypatch.setattr(a, "_findReplacementPlayer", findNothingInFirstBatch)
    spy = _SpyPolicy(strategies.WorstStatTransferPolicy(StatType.FORM, WINDOW, waitWeeks))
    _run(a, spy)
    assert spy.weeks[firstBatchWeek] == []
    # waitWeeks carried over + waitWeeks new (so a weekly policy makes 2 the week after)
    assert len(spy.weeks[firstBatchWeek + waitWeeks]) == 2 * waitWeeks


@pytest.mark.parametrize("waitWeeks", [0, -1, 2.5, None])
def test_wait_weeks_must_be_a_positive_integer(waitWeeks):
    with pytest.raises(AssertionError):
        strategies.WorstStatTransferPolicy(waitWeeks=waitWeeks)


def test_transfer_strategies_are_named_by_window_and_wait():
    names = [s.name for s in strategies.buildStrategies([], [None, 5], [], [], [1, 3])]
    assert names == ["baseline", "transfer_form_all", "transfer_form_all_bank3", "transfer_form_5w", "transfer_form_5w_bank3"]
