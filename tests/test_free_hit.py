"""Tests for Analyzer.findFreeHitSquad (behind prog/findBestTeam.py --freeHit),
which optimizes the active squad rather than all 15 players: cheapest possible
substitutes, then the best active squad with the rest of the budget, then the
best substitutes with what is left over.
"""
import itertools
import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "season_2025_26"
sys.path.insert(0, str(REPO_ROOT / "lib"))

import analyzer


# players: list of (positionId, teamId, cost, points). Player i is named "P<i> X".
def _build_analyzer(players, budget, squadShape, minShape, maxShape, startingSize, maxPerTeam):
    a = analyzer.Analyzer()
    a.teamIdTbl = {t: analyzer.TeamData(f"Team {t}", t) for t in range(1, 1 + max(p[1] for p in players))}
    a.budget = budget
    a.positionCountTbl = squadShape
    a.minPositionCountTbl = minShape
    a.maxPositionCountTbl = maxShape
    a.startingSquadSize = startingSize
    a.fullSquadSize = sum(squadShape)
    a.maxNumPlayersPerTeam = maxPerTeam
    a.lastCompletedGameWeek = 1
    for i, (positionId, teamId, cost, points) in enumerate(players):
        playerData = analyzer.PlayerData(f"P{i}", "X", i, points, cost, teamId, positionId, averagePointsPerMatch=points / 10.0)
        playerData.updateGameWeekTbl(1, points, cost, minutesPlayed=90)
        a.playerNameTbl[playerData.name] = playerData
    return a


# 7-man squad, 5 of them active: one GK, one or two DEF and MID, one FWD
SHAPE = dict(squadShape=[2, 2, 2, 1], minShape=[1, 1, 1, 1], maxShape=[1, 2, 2, 1], startingSize=5)


def _cost(players):
    return sum(p.nowCost for p in players)


def _points(players):
    return sum(p.totalPoints for p in players)


def _legal_squads(a):
    byPos = [[p for p in a.playerNameTbl.values() if p.positionId == posIdx + 1] for posIdx in range(4)]
    for groups in itertools.product(*[itertools.combinations(byPos[i], a.positionCountTbl[i]) for i in range(4)]):
        squad = [p for group in groups for p in group]
        if _cost(squad) > a.budget:
            continue
        teams = [p.teamId for p in squad]
        if max(teams.count(t) for t in teams) <= a.maxNumPlayersPerTeam:
            yield squad


def _active_options(a, squad):
    for active in itertools.combinations(squad, a.startingSquadSize):
        counts = [sum(1 for p in active if p.positionId == i + 1) for i in range(4)]
        if all(lo <= c <= hi for lo, c, hi in zip(a.minPositionCountTbl, counts, a.maxPositionCountTbl)):
            yield active


@pytest.mark.parametrize("seed", range(60))
def test_matches_brute_force(tmp_path, seed):
    rng = random.Random(seed)
    players = [(positionId, rng.randint(1, 5), rng.randint(4, 12), rng.randint(1, 15))
               for positionId, n in ((1, 4), (2, 5), (3, 5), (4, 4)) for _ in range(n)]
    a = _build_analyzer(players, rng.randint(38, 62), maxPerTeam=2, **SHAPE)
    required = rng.sample(sorted(a.playerNameTbl), 1) if seed % 3 == 0 else []
    a.requiredPlayers = set(required)

    bestKey = None  # (active points, -active cost)
    bestSubPoints = {}  # active squad ids -> best total points of the substitutes
    for squad in _legal_squads(a):
        for active in _active_options(a, squad):
            if not all(name in {p.name for p in active} for name in required):
                continue
            key = (_points(active), -_cost(active))
            bestKey = key if bestKey is None else max(bestKey, key)
            ids = frozenset(p.playerId for p in active)
            bestSubPoints[ids] = max(bestSubPoints.get(ids, 0), _points(squad) - _points(active))

    if bestKey is None:
        with pytest.raises(AssertionError):
            a.findFreeHitSquad(str(tmp_path / "out.txt"))
        return
    # average points per match is a tenth of total points here, so the answer is the same
    active, subs = a.findFreeHitSquad(str(tmp_path / "out.txt"), ("total_points", "average_points_per_match")[seed % 2])
    assert (_points(active), -_cost(active)) == bestKey
    assert _points(subs) == bestSubPoints[frozenset(p.playerId for p in active)]
    assert _cost(active + subs) <= a.budget


def test_brute_force_cases_are_mostly_feasible():
    # guards the test above against silently only checking the infeasible branch
    numFeasible = 0
    for seed in range(60):
        rng = random.Random(seed)
        players = [(positionId, rng.randint(1, 5), rng.randint(4, 12), rng.randint(1, 15))
                   for positionId, n in ((1, 4), (2, 5), (3, 5), (4, 4)) for _ in range(n)]
        a = _build_analyzer(players, rng.randint(38, 62), maxPerTeam=2, **SHAPE)
        numFeasible += any(True for _ in _legal_squads(a))
    assert numFeasible >= 45


def test_substitutes_are_starved_then_get_the_leftovers(tmp_path):
    # GK 0 is the best; the sub GK is 1 (cheap), or 2 (better, 3 more expensive)
    players = [(1, 1, 20, 10), (1, 2, 5, 1), (1, 3, 8, 5),
               (2, 4, 10, 9), (3, 5, 10, 9), (4, 6, 10, 9), (4, 7, 30, 12)]
    shape = dict(squadShape=[2, 1, 1, 1], minShape=[1, 1, 1, 1], maxShape=[1, 1, 1, 1], startingSize=4, maxPerTeam=3)
    for budget, expectedActive, expectedSubs in ((57, {0, 3, 4, 5}, [1]), (58, {0, 3, 4, 5}, [2]),
                                                 (75, {0, 3, 4, 6}, [1]), (78, {0, 3, 4, 6}, [2])):
        a = _build_analyzer(players, budget, **shape)
        active, subs = a.findFreeHitSquad(str(tmp_path / "out.txt"))
        assert {p.playerId for p in active} == expectedActive, budget
        assert [p.playerId for p in subs] == expectedSubs, budget


def test_required_gk_pair_rejected(tmp_path):
    # required players must be in the active squad, which has just one GK
    players = [(1, 1, 5, 5), (1, 2, 5, 5), (2, 3, 5, 5), (2, 4, 5, 5), (3, 5, 5, 5), (3, 6, 5, 5), (4, 7, 5, 5)]
    a = _build_analyzer(players, 100, maxPerTeam=3, **SHAPE)
    a.requiredPlayers = {"P0 X", "P1 X"}
    with pytest.raises(AssertionError, match="too many required_players at position GK"):
        a.findFreeHitSquad(str(tmp_path / "out.txt"))


# not average_points_per_match: the fixture data has no points_per_game
@pytest.mark.parametrize("squadStat", ["total_points", "median_points_per_match"])
def test_real_season(tmp_path, squadStat):
    a = analyzer.Analyzer()
    a.readDataFromDir(str(FIXTURE_DIR))
    squadJsonFn = tmp_path / "squad.json"
    active, subs = a.findFreeHitSquad(str(tmp_path / "out.txt"), squadStat, str(squadJsonFn))
    squad = active + subs
    assert (len(active), len(subs), len({p.playerId for p in squad})) == (11, 4, 15)
    assert [sum(1 for p in squad if p.positionId == i) for i in (1, 2, 3, 4)] == [2, 5, 5, 3]
    activeCounts = [sum(1 for p in active if p.positionId == i) for i in (1, 2, 3, 4)]
    assert activeCounts[0] == 1 and activeCounts[1] >= 3 and activeCounts[3] >= 1
    teams = [p.teamId for p in squad]
    assert max(teams.count(t) for t in teams) <= 3
    assert _cost(squad) <= a.budget

    # at least as good an active squad as any in the best full squad
    b = analyzer.Analyzer()
    b.readDataFromDir(str(FIXTURE_DIR))
    fullJsonFn = tmp_path / "full.json"
    b.findBestSquad(str(tmp_path / "full.txt"), squadStat, str(fullJsonFn))
    fullJson = json.loads(fullJsonFn.read_text(encoding="utf-8"))
    full = [b.playerNameTbl[name] for key in ("keepers", "defenders", "midfielders", "forwards") for name in fullJson[key]]
    bestOfFull = max(sum(b._getSquadObjectiveValue(p) for p in option) for option in _active_options(b, full))
    assert sum(a._getSquadObjectiveValue(p) for p in active) >= bestOfFull - 1e-9

    # squad JSON is in the input squad format
    assert len(json.loads(squadJsonFn.read_text(encoding="utf-8"))["keepers"]) == 2
    assert b.scoreSquad(str(squadJsonFn))[0] == _points(squad)


def _run_cli(*args):
    return subprocess.run([sys.executable, str(REPO_ROOT / "prog" / "findBestTeam.py"), str(FIXTURE_DIR), *args],
                          capture_output=True, text=True)


def test_cli(tmp_path):
    outFn = tmp_path / "out.txt"
    result = _run_cli(str(outFn), "--freeHit")
    assert result.returncode == 0, result.stderr
    content = outFn.read_text()
    assert "Active Squad\n" in content and "Substitutes\n" in content


def test_cli_rejects_max_transfers(tmp_path):
    result = _run_cli(str(tmp_path / "out.txt"), "--freeHit", "--inputSquad", "squad.json", "--maxNumTransfers", "1")
    assert result.returncode != 0
    assert "cannot be combined with --maxNumTransfers" in result.stderr


def test_cli_accepts_input_squad(tmp_path):
    a = analyzer.Analyzer()
    a.readDataFromDir(str(FIXTURE_DIR))
    squadFn = tmp_path / "squad.json"
    a.findFreeHitSquad(str(tmp_path / "out.txt"), outSquadJsonFn=str(squadFn))
    outFn = tmp_path / "out2.txt"
    result = _run_cli(str(outFn), "--freeHit", "--inputSquad", str(squadFn))
    assert result.returncode == 0, result.stderr
    # already the best squad for its own value, so nothing changes
    assert "Players Out:\n\nPlayers In:\n\n" in outFn.read_text()


# purchasePrices: {player index: price in tenths}
def _write_input_squad(a, tmp_path, squad, bank, purchasePrices):
    squadJson = {key: [p.name for p in squad if p.positionId == i + 1]
                 for i, key in enumerate(("keepers", "defenders", "midfielders", "forwards"))}
    squadJson["bank"] = bank / 10.0
    squadJson["purchase_prices"] = {f"P{i} X": price / 10.0 for i, price in purchasePrices.items()}
    squadFn = tmp_path / "input.json"
    squadFn.write_text(json.dumps(squadJson))
    return str(squadFn)


@pytest.mark.parametrize("seed", range(60))
def test_input_squad_matches_brute_force(tmp_path, seed):
    rng = random.Random(1000 + seed)
    players = [(positionId, rng.randint(1, 5), rng.randint(4, 12), rng.randint(1, 15))
               for positionId, n in ((1, 4), (2, 5), (3, 5), (4, 4)) for _ in range(n)]
    a = _build_analyzer(players, 10**6, maxPerTeam=2, **SHAPE)
    legal = list(_legal_squads(a))
    inputSquad = rng.choice(legal)
    inputIds = {p.playerId for p in inputSquad}
    bank = rng.randint(0, 4)
    # bought for anything from well below the current price (taxed) to above it (not taxed)
    paid = {p.playerId: rng.randint(1, p.nowCost + 2) for p in inputSquad if rng.random() < 0.8}

    def sellPrice(p):
        profit = p.nowCost - paid.get(p.playerId, p.nowCost)
        return p.nowCost if profit <= 0 else p.nowCost - (profit + 1) // 2

    def bankAfter(squad):
        ids = {p.playerId for p in squad}
        return (bank + sum(sellPrice(p) for p in inputSquad if p.playerId not in ids)
                - sum(p.nowCost for p in squad if p.playerId not in inputIds))

    bestPoints = -1
    bestSubPoints = {}
    for squad in legal:
        if bankAfter(squad) < 0:
            continue
        for active in _active_options(a, squad):
            bestPoints = max(bestPoints, _points(active))
            ids = frozenset(p.playerId for p in active)
            bestSubPoints[ids] = max(bestSubPoints.get(ids, 0), _points(squad) - _points(active))

    squadFn = _write_input_squad(a, tmp_path, inputSquad, bank, paid)
    jsonFn = tmp_path / "result.json"
    active, subs = a.findFreeHitSquad(str(tmp_path / "out.txt"), outSquadJsonFn=str(jsonFn), squadFn=squadFn)
    assert _points(active) == bestPoints
    assert _points(subs) == bestSubPoints[frozenset(p.playerId for p in active)]

    result = json.loads(jsonFn.read_text())
    assert round(result["bank"] * 10) == bankAfter(active + subs) >= 0
    expectedPrices = {p.name: paid[p.playerId] if p.playerId in inputIds else p.nowCost
                      for p in active + subs if p.playerId in paid or p.playerId not in inputIds}
    assert {name: round(price * 10) for name, price in result["purchase_prices"].items()} == expectedPrices


def test_profit_tax_blocks_an_otherwise_affordable_transfer(tmp_path):
    # swapping GK 0 (now 20) for GK 1 (22) takes a sell price of at least 20 with 2 in the bank
    players = [(1, 1, 20, 5), (1, 2, 22, 10), (2, 3, 5, 5), (3, 4, 5, 5), (4, 5, 5, 5)]
    shape = dict(squadShape=[1, 1, 1, 1], minShape=[1, 1, 1, 1], maxShape=[1, 1, 1, 1], startingSize=4, maxPerTeam=3)
    for paid, expectedGk in ((20, 1), (25, 1), (19, 0), (10, 0)):
        a = _build_analyzer(players, 1000, **shape)
        squad = [a.playerNameTbl[f"P{i} X"] for i in (0, 2, 3, 4)]
        squadFn = _write_input_squad(a, tmp_path, squad, 2, {0: paid})
        active, subs = a.findFreeHitSquad(str(tmp_path / "out.txt"), squadFn=squadFn)
        assert active[0].playerId == expectedGk, paid


def test_untaxed_kept_player_stays_affordable(tmp_path):
    # a squad with big unrealized profits and no bank can always be kept as it is
    players = [(1, 1, 20, 5), (2, 3, 25, 5), (3, 4, 25, 5), (4, 5, 25, 5)]
    shape = dict(squadShape=[1, 1, 1, 1], minShape=[1, 1, 1, 1], maxShape=[1, 1, 1, 1], startingSize=4, maxPerTeam=3)
    a = _build_analyzer(players, 1000, **shape)
    squad = list(a.playerNameTbl.values())
    squadFn = _write_input_squad(a, tmp_path, squad, 0, {0: 4, 1: 4, 2: 4, 3: 4})
    active, subs = a.findFreeHitSquad(str(tmp_path / "out.txt"), squadFn=squadFn)
    assert {p.playerId for p in active} == {0, 1, 2, 3}
