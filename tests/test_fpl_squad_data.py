"""Tests for lib/fpl_squad_data.py's buildSquadJSON, which reconstructs the
current_squad.json format (Analyzer._readInCustomSquadJSON) for an FPL entry
from live API data: the GW1 squad/prices, replayed forward through every real
transfer, so both the resulting squad and each held player's purchase_prices
entry reflect what actually happened on the account.

Fully synthetic: builds small bootstrap-static/picks/transfers/history-shaped
dicts by hand rather than hitting the real API (that network call lives in
prog/grab_fpl_data.py, not here).
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "lib"))

import fpl_squad_data


def _element(id, firstName, lastName, elementType, nowCost):
    return {"id": id, "first_name": firstName, "second_name": lastName,
            "element_type": elementType, "now_cost": nowCost}


def _bootstrap(elements):
    return {"elements": elements}


def _transfer(event, time, elementOut, outCost, elementIn, inCost):
    return {"event": event, "time": time, "element_out": elementOut, "element_out_cost": outCost,
            "element_in": elementIn, "element_in_cost": inCost}


def test_no_transfers_is_just_the_gw1_squad():
    elements = [_element(1, "A", "X", 1, 50), _element(2, "B", "X", 4, 90)]
    gw1Picks = [{"element": 1}, {"element": 2}]
    gw1Prices = {1: 45, 2: 85}
    squad = fpl_squad_data.buildSquadJSON(_bootstrap(elements), gw1Picks, gw1Prices, [], startingBank=0)
    assert squad["keepers"] == ["A X"]
    assert squad["forwards"] == ["B X"]
    assert squad["bank"] == 0.0
    assert squad["purchase_prices"] == {"A X": 4.5, "B X": 8.5}


def test_a_transfer_updates_squad_purchase_price_and_bank():
    # A (GK, bought at 45) sold for 50 (profit, after tax); C (GK) bought at 48.
    # Bank should move by the net of that (50 - 48 = +2 -> +0.2m).
    elements = [_element(1, "A", "X", 1, 50), _element(2, "B", "X", 4, 90), _element(3, "C", "X", 1, 48)]
    gw1Picks = [{"element": 1}, {"element": 2}]
    gw1Prices = {1: 45, 2: 85}
    transfers = [_transfer(event=3, time="t1", elementOut=1, outCost=50, elementIn=3, inCost=48)]
    squad = fpl_squad_data.buildSquadJSON(_bootstrap(elements), gw1Picks, gw1Prices, transfers, startingBank=10)
    assert squad["keepers"] == ["C X"]
    assert squad["forwards"] == ["B X"]
    assert squad["bank"] == 1.2  # 1.0 (starting) + 0.2 (net of this transfer)
    assert squad["purchase_prices"] == {"C X": 4.8, "B X": 8.5}  # A's entry is gone, not stale


def test_selling_back_the_same_player_later_gets_a_fresh_purchase_price():
    # A is sold, then bought back later at a different price - its purchase_prices
    # entry must reflect the SECOND purchase, not the original GW1 one.
    elements = [_element(1, "A", "X", 1, 50), _element(2, "B", "X", 1, 90)]
    gw1Picks = [{"element": 1}]
    gw1Prices = {1: 45}
    transfers = [
        _transfer(event=3, time="t1", elementOut=1, outCost=48, elementIn=2, inCost=85),
        _transfer(event=5, time="t2", elementOut=2, outCost=92, elementIn=1, inCost=55),
    ]
    squad = fpl_squad_data.buildSquadJSON(_bootstrap(elements), gw1Picks, gw1Prices, transfers, startingBank=0)
    assert squad["keepers"] == ["A X"]
    assert squad["purchase_prices"] == {"A X": 5.5}  # not the original 4.5


def test_transfers_out_of_order_are_sorted_before_replay():
    # Same two transfers as above, but passed in reverse order - buildSquadJSON
    # must sort by (event, time) itself rather than trust the caller's ordering.
    elements = [_element(1, "A", "X", 1, 50), _element(2, "B", "X", 1, 90)]
    gw1Picks = [{"element": 1}]
    gw1Prices = {1: 45}
    transfers = [
        _transfer(event=5, time="t2", elementOut=2, outCost=92, elementIn=1, inCost=55),
        _transfer(event=3, time="t1", elementOut=1, outCost=48, elementIn=2, inCost=85),
    ]
    squad = fpl_squad_data.buildSquadJSON(_bootstrap(elements), gw1Picks, gw1Prices, transfers, startingBank=0)
    assert squad["keepers"] == ["A X"]
    assert squad["purchase_prices"] == {"A X": 5.5}


def test_positions_map_to_the_right_squad_key():
    elements = [_element(1, "GK", "X", 1, 50), _element(2, "DEF", "X", 2, 50),
                _element(3, "MID", "X", 3, 50), _element(4, "FWD", "X", 4, 50)]
    gw1Picks = [{"element": i} for i in range(1, 5)]
    gw1Prices = {i: 50 for i in range(1, 5)}
    squad = fpl_squad_data.buildSquadJSON(_bootstrap(elements), gw1Picks, gw1Prices, [], startingBank=0)
    assert squad["keepers"] == ["GK X"]
    assert squad["defenders"] == ["DEF X"]
    assert squad["midfielders"] == ["MID X"]
    assert squad["forwards"] == ["FWD X"]
