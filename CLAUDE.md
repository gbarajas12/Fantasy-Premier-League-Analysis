# CLAUDE.md

## Testing

After making any change to the codebase, run the full test suite:

```bash
python3 -m pytest tests/ -v
```

- `tests/test_best_team_regression.py` runs `Analyzer.findBestSquad` against
  fixture data for the completed 2025-26 season and checks the result matches
  the squad checked in at `2025-26/team_of_the_season.txt`.
- `tests/test_strategy_comparison.py` covers `Analyzer.compareStrategies`
  (season-long strategy comparison across randomly generated starting
  squads, see `lib/strategies.py`). Results are randomized, so these are
  structural/determinism checks rather than exact-value comparisons.
- `tests/test_gameweek_cost_history.py` covers `Analyzer._getHistoricalCost`
  (per-gameweek player price, via `readDataFromJSON`'s optional
  `costHistoryJsonFn` param and `grab_fpl_data.py`'s
  `fpl_gameweek_cost_data.json`). Fully synthetic - the FPL API only exposes
  per-gameweek price history for the current in-progress season, so this
  can't be tested against real 2025-26 data.
- `tests/test_squad_optimization_stat.py` covers `Analyzer.findBestSquad`'s
  `squadStat` param: `'total_points'` (default), `'average_points_per_match'`
  (FPL's `points_per_game` field), or `'median_points_per_match'` (median of
  `StatType.WEEK_POINTS` over the gameweeks a player played - not provided by
  the FPL API, so computed and cached by
  `Analyzer._getMedianPointsPerMatch`). Also covers the two per-match stats'
  shared eligibility filters: a games-played floor
  (`Analyzer._hasPlayedEnoughGamesForPerMatchStat`) excluding a player with 0
  minutes in more than half the gameweeks up to `lastCompletedGameWeek`, and a
  recent-form check (`Analyzer._hasPlayedRecently`) excluding a player with 0
  minutes in each of the last 3 consecutive gameweeks (even if they clear the
  games-played floor on their season as a whole - catches a currently
  injured/dropped player). Both apply regardless of the player's
  points-per-match value, so neither a small sample of big matches nor a
  since-benched hot streak can outscore a reliable starter. Fully synthetic -
  real 2025-26 `points_per_game` data isn't reliably recoverable from any archived
  pull on disk (checked: stale/mismatched vs. the test fixtures).
- `tests/test_required_players.py` covers the `required_players` config key,
  which forces `Analyzer.findBestSquad`'s DFS to include specific players in
  the final squad (`Analyzer._resolveRequiredPlayers` /
  `Analyzer._seedMandatoryPlayers`), and that `Analyzer.findBestTransferOptions`
  uses the same two calls so a required player survives the transfer search
  even when transferring them out would otherwise score higher. Fully
  synthetic.
- `tests/test_transfer_tax.py` covers `Analyzer.findBestTransferOptions`' DFS
  applying the sell-price tax (`Analyzer._getSellPrice`) to input-squad players
  it drops, via an exact affordability check at each complete candidate squad
  (`Analyzer._isTransferAffordable`) rather than the DFS's own mid-search budget
  prune, which stays an optimistic (untaxed) upper bound for cheap pruning only.
  A transfer that's exactly affordable at a dropped player's current price
  (nowCost) can become unaffordable once that player has accrued profit (taxed
  proceeds are less than nowCost), while a price drop since purchase still
  sells at full nowCost (no tax relief on a loss). Fully synthetic, same style
  as `tests/test_required_players.py`.
- `tests/test_data_dir.py` covers `Analyzer.readDataFromDir`, which reads the
  standard-named files (`lib/fpl_data_files.py`) from an FPL data directory,
  the single data argument taken by `prog/findBestTeam.py`,
  `prog/compareStrategies.py` and `prog/grab_fpl_data.py`.
- `tests/test_score_squad.py` covers `Analyzer.scoreSquad` (behind
  `prog/scoreSquad.py`): scoring the `2025-26/team_of_the_season.txt` squad
  must reproduce that file's recorded point totals.
- `tests/test_output_squad_json.py` covers the optional squad JSON output
  (`--outputSquadJSON`) of `Analyzer.findBestSquad` and
  `Analyzer.findBestTransferOptions`, written in the input squad file format.
  `findBestTransferOptions`' output carries `purchase_prices` forward: kept
  players retain whatever was already on record, newly bought players are
  recorded at nowCost, so feeding the output back in as a later input squad
  doesn't lose the sell-price tax basis on kept players. Its `bank` is what is left
  after sold players net only their taxed sell price.
- `tests/test_free_hit.py` covers `Analyzer.findFreeHitSquad` (behind
  `prog/findBestTeam.py --freeHit`, search in `lib/free_hit.py`), which optimizes
  the active squad (starting 11) instead of all 15 players: cheapest possible
  substitutes, then the best active squad with the remaining budget, then the best
  substitutes with the leftovers. `required_players` must be in the active squad.
  With an input squad, transfers are unlimited and the budget is the bank plus the
  taxed sell prices (a kept player costs his sell price, i.e. nothing is taxed).
  Checked against brute force on small random squads, plus sanity checks on the
  2025-26 fixture data.
- `tests/test_wildcard.py` covers the wildcard chip: `Analyzer.getBestSquadForWeek`
  (the cached exhaustive best-squad table by trailing-N-week points) and
  `strategies.WildcardTransferPolicy`.
- `tests/test_vaastav_data.py` covers `vaastav_data.readGameweekCosts` (behind
  `prog/costDataFromVaastav.py`), which builds the per-gameweek cost file from a
  season directory of the vaastav/Fantasy-Premier-League repo. Uses a tiny
  hand-made gws/ directory; the real clone is untracked.
- `tests/test_fpl_squad_data.py` covers `fpl_squad_data.buildSquadJSON` (behind
  `prog/grab_fpl_data.py --squadOutputFn/--squadId`), which reconstructs the
  current_squad.json format (including `purchase_prices`) for a live FPL entry:
  starts from the GW1 squad/prices, then replays every real transfer since in
  (event, time) order - sold player's entry is dropped, bought player's is set
  to its real `element_in_cost`, bank moves by the real `element_out_cost -
  element_in_cost` - so a rebought player gets a fresh purchase price, not the
  stale original one. Fully synthetic (hand-built bootstrap/picks/transfers
  dicts); the real network calls are untested, same as the rest of
  `grab_fpl_data.py`.
  `tests/fixtures/season_2025_26/fpl_gameweek_cost_data.json` is the real 2025-26
  per-gameweek cost file made with it; `readDataFromDir` uses it automatically, so
  the Active Squad Points recorded in `2025-26/team_of_the_season.txt` (2346) are
  the figure with those costs.
- `tests/test_prices.py` covers compareStrategies' use of the per-gameweek cost
  file: the price tables built from the raw cost file (not StatType.COST, which
  `readDataFromJSON` fills with the final price wherever the file has gaps),
  `SquadData.bank`, `SquadData.purchasePriceTbl` and the taxed sell price on a
  transfer (`Analyzer._getSellPrice`: half of any price rise since purchase,
  rounded down to the nearest £0.1m, same as real FPL; a price drop gets no
  relief; an unrecorded purchase price is assumed to be the current price, i.e.
  no profit or loss), and `_evaluateStrategy(simulatePrices=True)`, which moves
  `PlayerData.nowCost` through the season's prices (restored afterwards; players
  are bought at the week's price and sold at the taxed sell price) and gives
  wildcards each trial's actual money (`WildcardTransferPolicy` sizes its rebuild
  budget off the taxed liquidation value of the current squad, a safe
  underestimate for players it ends up keeping rather than selling).
- `tests/test_banked_free_transfers.py` covers `strategies.WorstStatTransferPolicy`'s
  `waitWeeks` (`prog/compareStrategies.py --bankWeeks`, default 1; strategies named
  with a `_bank<W>` suffix for W > 1): one free transfer is added per week (at most
  5 banked); it makes no transfers for W-1 weeks, then spends every banked free
  transfer on the worst players by its stat (best replacements, chosen in turn
  against the squad after the earlier swaps). A free transfer with no valid
  replacement stays banked, even for W=1 (two transfers the week after);
  per-trial state must reset between trials.
- `tests/test_worst_stat_transfer.py` covers `strategies.WorstStatTransferPolicy`'s
  `statType`: FORM, total points, average or median points per match
  (`transfer_<stat>` strategies via `prog/compareStrategies.py --transferStats`).
  A FORM policy with no `windowSize` uses all previous weeks, so it must transfer
  exactly like the total-points one, with or without banking.
  The per-match stats are the per-week `StatType.AVERAGE_POINTS_PER_MATCH` /
  `MEDIAN_POINTS_PER_MATCH` (over the weeks with minutes up to that week, so no
  lookahead - unlike `points_per_game`, which is the season-end value), with the
  per-match eligibility filters applied as of that week (the optional `weekIdx`
  of `_hasPlayedEnoughGamesForPerMatchStat` / `_hasPlayedRecently`): ineligible
  players are never bought and are sold first.
- The long strategy list in `prog/compareWildcardStrategySweep.py` (run
  separately, hundreds of strategies; its settings are at the top of that script
  and change often) is not covered by a test.

## Default strategies

The default strategy list that `prog/compareStrategies.py` runs
(`strategies.buildDefaultStrategies`, set by the constants near the end of
`lib/strategies.py`) should stay at 20 strategies or fewer, so a default comparison
stays quick. This is a guideline, not a hard rule, and no test enforces it: going
over is fine when there's a reason. Put longer lists in their own script, like
`prog/compareWildcardStrategySweep.py`, or behind `prog/compareStrategies.py` flags.
