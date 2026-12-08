# Search for the best squad for one week (the free hit chip), where only the
# active squad (the starting 11) matters. See Analyzer.findFreeHitSquad.
import itertools

# Cost weight used to break ties between equally valuable groups of players in
# favor of the cheaper one. Costs sum to about 1000 at most, so this can never
# outweigh a real difference in any of the squad optimization stats (>= 0.1).
COST_TIE_BREAK = 1e-5
EPSILON = 1e-9

# Every legal split of the starting squad over the positions, as a list of
# tuples of player counts by position.
def getFormations(minPositionCountTbl, maxPositionCountTbl, startingSquadSize):
	ranges = [range(lo, hi+1) for lo, hi in zip(minPositionCountTbl, maxPositionCountTbl)]
	return [counts for counts in itertools.product(*ranges) if sum(counts) == startingSquadSize]

# Drops the players that are never needed because enough others are at least as
# valuable and no more expensive. Such a better player can replace a given player
# unless the better player is already picked (at most numSlots-1 of them are) or
# his club is full (true of at most numFullClubs clubs). So a player is dropped
# only if, even without the numFullClubs clubs that have the most better players,
# at least numSlots better players remain.
def pruneDominatedPlayers(playerList, getValue, getCost, numSlots, numFullClubs):
	ordered = sorted(playerList, key=lambda p: (-getValue(p), getCost(p), p.playerId))
	result = list()
	for i, playerData in enumerate(ordered):
		clubCounts = dict()
		for other in ordered[:i]: # at least as valuable
			if getCost(other) <= getCost(playerData):
				clubCounts[other.teamId] = clubCounts.get(other.teamId, 0) + 1
		if sum(sorted(clubCounts.values(), reverse=True)[numFullClubs:]) < numSlots:
			result.append(playerData)
	return result

# Exhaustive branch and bound for the most valuable group of players (cheapest on
# ties) with exactly counts[posIdx] players from candidates[posIdx], costing at
# most budget, and with no club exceeding maxPerClub (clubCounts, {teamId: count},
# holds players already picked from each club).
# Only groups scoring more than minScore are considered. isAcceptable, if given, is
# called on each improved group (player list, cost) and can reject it.
# Returns (score, player list), or None if there is no such group. Scores are only
# comparable with each other (see COST_TIE_BREAK).
#
# The bound prices money at a fixed rate: each player is worth
# reduced = value - rate*cost, so no group within budget can be worth more than
# rate*budget plus the sum of its reduced values, and the best completion of a
# partial group by reduced value is just the first few remaining candidates. This
# holds for any rate >= 0; we use the one giving the tightest bound at the start.
def searchBestPlayers(candidates, counts, budget, clubCounts, maxPerClub, getValue, getCost, minScore=float('-inf'), isAcceptable=None):
	numPositions = len(counts)
	if any(len(candidates[posIdx]) < counts[posIdx] for posIdx in range(numPositions)):
		return None

	def score(playerData):
		return getValue(playerData) - COST_TIE_BREAK*getCost(playerData)
	scored = [[(score(p), p) for p in posList] for posList in candidates]

	def startBound(rate):
		return rate*budget + sum(sum(sorted((s - rate*getCost(p) for s, p in scored[posIdx]), reverse=True)[:counts[posIdx]])
								 for posIdx in range(numPositions))
	low = 0.0
	high = max([0.0] + [s for posList in scored for s, p in posList])
	if high > 0: # startBound is convex
		for _ in range(50):
			a, b = low + (high-low)/3, high - (high-low)/3
			if startBound(a) <= startBound(b):
				high = b
			else:
				low = a
	rate = low

	tables = list() # per position: [(reduced value, player score, PlayerData)], best first
	sums = list() # per position: running sums of reduced values
	minCosts = list() # per position: minCosts[posIdx][k] is the cost of the k cheapest candidates
	for posIdx in range(numPositions):
		table = sorted(((s - rate*getCost(p), s, p) for s, p in scored[posIdx]), key=lambda x: (-x[0], getCost(x[2]), x[2].playerId))
		tables.append(table)
		sums.append([0] + list(itertools.accumulate(x[0] for x in table)))
		minCosts.append([0] + list(itertools.accumulate(sorted(getCost(x[2]) for x in table))))
	# bound and cheapest cost for all of the positions after posIdx
	laterBound = [sum(sums[q][counts[q]] for q in range(posIdx+1, numPositions)) for posIdx in range(numPositions)]
	laterCost = [sum(minCosts[q][counts[q]] for q in range(posIdx+1, numPositions)) for posIdx in range(numPositions)]

	clubCounts = dict(clubCounts)
	picked = list()
	best = [minScore, None]

	def search(posIdx, startIdx, numLeft, curScore, curReduced, curCost):
		while numLeft == 0:
			posIdx += 1
			if posIdx == numPositions:
				if curCost <= budget and curScore > best[0] + EPSILON and (isAcceptable is None or isAcceptable(picked, curCost)):
					best[:] = [curScore, picked.copy()]
				return
			startIdx, numLeft = 0, counts[posIdx]
		table, posSums = tables[posIdx], sums[posIdx]
		for i in range(startIdx, len(table) - numLeft + 1):
			bound = rate*budget + curReduced + posSums[i+numLeft] - posSums[i] + laterBound[posIdx]
			if bound <= best[0] + EPSILON:
				return # candidates only get worse from here
			reduced, playerScore, playerData = table[i]
			cost = curCost + getCost(playerData)
			if cost + minCosts[posIdx][numLeft-1] + laterCost[posIdx] > budget:
				continue
			numFromClub = clubCounts.get(playerData.teamId, 0)
			if numFromClub >= maxPerClub:
				continue
			clubCounts[playerData.teamId] = numFromClub + 1
			picked.append(playerData)
			search(posIdx, i+1, numLeft-1, curScore + playerScore, curReduced + reduced, cost)
			picked.pop()
			clubCounts[playerData.teamId] = numFromClub

	search(-1, 0, 0, 0.0, 0.0, 0)
	return None if best[1] is None else (best[0], best[1])
