# Builds the current_squad.json format (see Analyzer._readInCustomSquadJSON) for
# one FPL entry from live API data: starts from the GW1 squad/prices, then replays
# every real transfer since in order, so both the resulting squad and each held
# player's purchase_prices entry are grounded in what actually happened on the
# account - the same purchasePriceTbl ledger Analyzer._applyTransfers keeps
# (pop the sold player, record the bought player's element_in_cost), just driven
# by real data instead of inferred from git history.
#
# Pure function over already-fetched API responses - see prog/grab_fpl_data.py for
# the network calls (bootstrap-static/, entry/{id}/event/1/picks/,
# entry/{id}/transfers/, entry/{id}/history/, element-summary/{id}/).
POSITION_NAMES = {1: 'keepers', 2: 'defenders', 3: 'midfielders', 4: 'forwards'}


def _playerName(element):
	return f"{element['first_name']} {element['second_name']}"


# bootstrapData: bootstrap-static/ response (for element id -> name/position).
# gw1Picks: entry/{id}/event/1/picks/ response's 'picks' list (15 elements).
# gw1PriceTbl: {elementId: price at GW1} for every player in gw1Picks.
# transfers: entry/{id}/transfers/ response (list of transfer dicts, any order -
#   sorted here by (event, time) before replaying).
# startingBank: entry/{id}/history/ response's current[0]['bank'] (GW1 bank).
def buildSquadJSON(bootstrapData, gw1Picks, gw1PriceTbl, transfers, startingBank):
	elements = {e['id']: e for e in bootstrapData['elements']}

	squadIds = {pick['element'] for pick in gw1Picks}
	purchasePriceTbl = {playerId: gw1PriceTbl[playerId] for playerId in squadIds}
	bank = startingBank

	for t in sorted(transfers, key=lambda t: (t['event'], t['time'])):
		squadIds.discard(t['element_out'])
		purchasePriceTbl.pop(t['element_out'], None)
		squadIds.add(t['element_in'])
		purchasePriceTbl[t['element_in']] = t['element_in_cost']
		bank += t['element_out_cost'] - t['element_in_cost']

	squadJson = {posName: [] for posName in POSITION_NAMES.values()}
	for playerId in squadIds:
		element = elements[playerId]
		squadJson[POSITION_NAMES[element['element_type']]].append(_playerName(element))
	squadJson['bank'] = round(bank / 10.0, 1)
	squadJson['purchase_prices'] = {_playerName(elements[playerId]): round(price / 10.0, 1)
									  for playerId, price in purchasePriceTbl.items()}
	return squadJson
