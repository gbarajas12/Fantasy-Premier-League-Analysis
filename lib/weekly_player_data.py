# Computes a week-by-week stat breakdown for one player, from the raw JSON data
# grab_fpl_data.py writes (fpl_top_data.json / fpl_gameweek_player_data.json /
# the optional fpl_gameweek_cost_data.json). Pure function over already-loaded
# JSON data - no Analyzer dependency (and so none of Analyzer's sklearn/
# matplotlib imports either), since a single player's breakdown needs none of
# its squad-building machinery.


def _findPlayerElement(bootstrapData, playerName):
	matches = [e for e in bootstrapData['elements'] if "%s %s" % (e['first_name'], e['second_name']) == playerName]
	assert matches, f"Error: no player named '{playerName}' found. Make sure the full name is spelled exactly as it appears in the FPL database (e.g. 'Mohamed Salah')."
	assert len(matches) == 1, f"Error: more than one player named '{playerName}' found (element ids {[e['id'] for e in matches]})."
	return matches[0]


# Same rule as Analyzer._getLastCompletedGameWeek: the gameweek before the
# first one not yet finished, or the last gameweek if every one is finished.
def _getLastCompletedGameWeek(bootstrapData):
	for event in bootstrapData['events']:
		if not event['finished']:
			return event['id'] - 1
	return len(bootstrapData['events'])


# Same tie-breaking rule as Analyzer._getMedian.
def _median(numList):
	sortedList = sorted(numList)
	midIdx = len(sortedList) // 2
	if len(sortedList) % 2 == 0:
		return (sortedList[midIdx] + sortedList[midIdx - 1]) / 2
	return sortedList[midIdx]


# Returns a list of per-week dicts - one per gameweek from 1 to the last
# completed gameweek - each with: week, cost (in millions), weekPoints,
# minutesPlayed, totalPoints (cumulative through this week), form (trailing
# numWeeksForForm-week average, same fixed-divisor windowing as
# Analyzer._computeFormStat) and medianPoints (median of weekPoints over all
# weeks so far, same as Analyzer._getMedian).
# bootstrapData/gameweekPlayerData: the parsed contents of fpl_top_data.json /
# fpl_gameweek_player_data.json. costHistoryData (optional, the parsed
# contents of fpl_gameweek_cost_data.json): per-gameweek price, {playerId:
# {gameweek: price}}; a week missing from it (or no file at all) falls back
# to the player's current price (now_cost), same fallback
# Analyzer._getHistoricalCost uses.
def getWeeklyBreakdown(bootstrapData, gameweekPlayerData, playerName, costHistoryData=None, numWeeksForForm=3):
	element = _findPlayerElement(bootstrapData, playerName)
	playerId = element['id']
	nowCost = element['now_cost']
	playerCosts = (costHistoryData or dict()).get(str(playerId), dict())
	lastCompletedGameWeek = _getLastCompletedGameWeek(bootstrapData)

	weekPointsTbl = dict()
	minutesTbl = dict()
	for week in range(1, lastCompletedGameWeek + 1):
		weekData = gameweekPlayerData.get(str(week))
		assert weekData is not None, f"Error: no gameweek {week} data found (missing key in fpl_gameweek_player_data.json)."
		gwElement = next((e for e in weekData['elements'] if e['id'] == playerId), None)
		assert gwElement is not None, f"Error: no gameweek {week} data for player id {playerId} ('{playerName}')."
		weekPointsTbl[week] = int(gwElement['stats']['total_points'])
		minutesTbl[week] = int(gwElement['stats']['minutes'])

	breakdown = []
	cumulativeTotal = 0
	formSum = 0
	pointsSoFar = []
	for week in range(1, lastCompletedGameWeek + 1):
		weekPoints = weekPointsTbl[week]
		cumulativeTotal += weekPoints
		pointsSoFar.append(weekPoints)
		formSum += weekPoints
		prevWeek = week - numWeeksForForm
		if prevWeek in weekPointsTbl:
			formSum -= weekPointsTbl[prevWeek]
		cost = playerCosts.get(str(week), nowCost)
		breakdown.append({
			'week': week,
			'cost': cost / 10.0,
			'weekPoints': weekPoints,
			'minutesPlayed': minutesTbl[week],
			'totalPoints': cumulativeTotal,
			'form': formSum / numWeeksForForm,
			'medianPoints': _median(pointsSoFar),
		})
	return breakdown
