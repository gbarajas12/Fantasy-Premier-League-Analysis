"""Tests that findBestTransferOptions' DFS (Analyzer._dfsFindBestSquad /
Analyzer._isTransferAffordable) accounts for the sell-price tax (see
Analyzer._getSellPrice) instead of assuming a dropped input-squad player sells
for its full nowCost.

Fully synthetic, same style as tests/test_required_players.py: constructs
PlayerData objects by hand and shrinks the squad shape to 1 player per
position, so the DFS search space is small enough to trace and verify by hand.
"""
import json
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

    def addPlayer(firstName, lastName, playerId, totalPoints, nowCost, teamId, positionId, weekPoints):
        playerData = analyzer.PlayerData(firstName, lastName, playerId, totalPoints, nowCost, teamId, positionId)
        playerData.updateGameWeekTbl(1, weekPoints, nowCost, minutesPlayed=90)
        a.playerNameTbl[playerData.name] = playerData

    # GK: A is the objective-optimal pick (more total points); B is worse but cheaper.
    # Budget (95 = 25+20+20+20 squad value + 10 bank) is exactly enough to also
    # afford switching to A at nowCost - same scenario as
    # test_required_players.py's transfer-search tests.
    addPlayer("PlayerA", "Alpha", 101, totalPoints=10, nowCost=35, teamId=1, positionId=1, weekPoints=10)
    addPlayer("PlayerB", "Beta", 102, totalPoints=8, nowCost=25, teamId=1, positionId=1, weekPoints=8)
    # DEF/MID: sole candidates, always picked regardless of objective
    addPlayer("PlayerC", "Gamma", 103, totalPoints=5, nowCost=20, teamId=1, positionId=2, weekPoints=5)
    addPlayer("PlayerD", "Delta", 104, totalPoints=5, nowCost=20, teamId=1, positionId=3, weekPoints=5)
    # FWD: sole candidate, different team so team1 stays at exactly 3 (maxNumPlayersPerTeam default)
    addPlayer("PlayerE", "Epsilon", 105, totalPoints=5, nowCost=20, teamId=2, positionId=4, weekPoints=5)

    return a


def _write_squad(path, purchasePrice=None):
    squad = {"keepers": [GK_B], "defenders": [DEF_C], "midfielders": [MID_D], "forwards": [FWD_E], "bank": 1.0}
    if purchasePrice is not None:
        squad["purchase_prices"] = {GK_B: purchasePrice}
    path.write_text(json.dumps(squad))


def test_without_a_known_purchase_price_the_swap_is_unaffected(tmp_path):
    # No purchase_prices entry for GK_B: _getSellPrice falls back to nowCost (no
    # tax), so the swap to the better, exactly-affordable-at-nowCost PlayerA goes
    # through exactly as before this feature existed.
    a = _build_analyzer()
    squadFn = tmp_path / "input_squad.json"
    _write_squad(squadFn)
    outFn = tmp_path / "transfers.txt"
    a.findBestTransferOptions(str(squadFn), 1, str(outFn))

    content = outFn.read_text()
    assert "Players In:\nPlayerA Alpha" in content


def test_tax_on_accrued_profit_blocks_a_swap_that_was_exactly_affordable_at_nowcost(tmp_path):
    # GK_B (nowCost 25) was bought at 15: profit 10, taxed sell price 20 (half of
    # 10, rounded down, on top of the 15 paid) - not the full 25 the untaxed
    # check assumed. Available money for the swap is therefore bank(10) +
    # sellPrice(20) = 30, short of PlayerA's nowCost (35), so the DFS must reject
    # the swap and keep PlayerB even though nothing else changed about the
    # scenario that let the swap through in the test above.
    a = _build_analyzer()
    squadFn = tmp_path / "input_squad.json"
    _write_squad(squadFn, purchasePrice=1.5)
    outFn = tmp_path / "transfers.txt"
    a.findBestTransferOptions(str(squadFn), 1, str(outFn))

    content = outFn.read_text()
    assert "Players Out:\n\n" in content  # nothing transferred out
    assert "PlayerA Alpha" not in content


def test_a_price_drop_since_purchase_gets_no_tax_relief_but_still_sells_at_nowcost(tmp_path):
    # GK_B bought at 30, now worth only 25: a loss gets no relief, so it still
    # sells for the full current nowCost (25), same as the untaxed case. Money
    # available is bank(10) + sellPrice(25) = 35, exactly enough for PlayerA
    # (35) again - contrasting with the profit case above, where any accrued
    # profit strictly reduces proceeds below this same exactly-tight threshold.
    a = _build_analyzer()
    squadFn = tmp_path / "input_squad.json"
    _write_squad(squadFn, purchasePrice=3.0)
    outFn = tmp_path / "transfers.txt"
    a.findBestTransferOptions(str(squadFn), 1, str(outFn))

    content = outFn.read_text()
    assert "Players In:\nPlayerA Alpha" in content
