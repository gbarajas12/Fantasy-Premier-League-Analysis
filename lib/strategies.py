from analyzer import StatType


class SquadSelector:
	# Called once per strategy (not per trial/week), for expensive-but-shared
	# setup, e.g. recomputing StatType.FORM for a non-default window. No-op by default.
	def prepare(self, analyzer):
		pass

	# Returns (statTypeForSquad, statTypeForCaptain). Called once per strategy,
	# not once per week - none of the built-in strategies need the stat choice
	# to vary mid-season. A future strategy that does would need
	# _evaluateStrategy's loop to call this per-week instead of using fixed values.
	def getStatTypes(self):
		raise NotImplementedError


class FixedStatSquadSelector(SquadSelector):
	def __init__(self, statTypeForSquad, statTypeForCaptain=None):
		self.statTypeForSquad = statTypeForSquad
		self.statTypeForCaptain = statTypeForCaptain if statTypeForCaptain is not None else statTypeForSquad

	def prepare(self, analyzer):
		# StatType.FORM is shared, mutable, per-player state (see
		# WindowedFormSquadSelector below) - a strategy using plain FORM must not
		# silently inherit whatever window a previously-run strategy in the same
		# compareStrategies() call left it in. Reset to the default window so
		# this selector's behavior doesn't depend on run order.
		if StatType.FORM in (self.statTypeForSquad, self.statTypeForCaptain):
			analyzer._computeFormStat()

	def getStatTypes(self):
		return (self.statTypeForSquad, self.statTypeForCaptain)


class WindowedFormSquadSelector(FixedStatSquadSelector):
	"""'Highest points over the past N game weeks.' Reuses StatType.FORM as the
	storage slot; prepare() recomputes it for window=windowSize (a uniform
	divisor never changes relative order, so this is equivalent to ranking by
	the raw N-week point sum)."""
	def __init__(self, windowSize):
		super().__init__(StatType.FORM, StatType.FORM)
		self.windowSize = windowSize

	def prepare(self, analyzer):
		analyzer._computeFormStat(self.windowSize)


class TransferPolicy:
	# Called once per strategy (not per trial/week), for expensive-but-shared
	# setup - mirrors SquadSelector.prepare(). No-op by default.
	def prepare(self, analyzer):
		pass

	# Returns [(playerOut, playerIn), ...] to apply for the upcoming week, or [].
	# Must stay cheap (O(squad size * candidate pool size) at most) - never call
	# _dfsFindBestSquad/findBestTransferOptions from here.
	def selectTransfers(self, analyzer, squadData, weekIdx, weekSquad, weekSubs, rng):
		raise NotImplementedError


class NoTransferPolicy(TransferPolicy):
	def selectTransfers(self, analyzer, squadData, weekIdx, weekSquad, weekSubs, rng):
		return []


# The stats a worst-stat transfer policy can rank players by, and the short
# names used for them in strategy names. All are per-week (StatType values in
# PlayerGameWeekData.statTbl), so a simulated week only sees data up to that week.
TRANSFER_STAT_NAMES = {
	StatType.FORM: "form",
	StatType.TOTAL_POINTS: "total_points",
	StatType.AVERAGE_POINTS_PER_MATCH: "avg_ppm",
	StatType.MEDIAN_POINTS_PER_MATCH: "median_ppm",
}
PER_MATCH_TRANSFER_STATS = (StatType.AVERAGE_POINTS_PER_MATCH, StatType.MEDIAN_POINTS_PER_MATCH)


class WorstStatTransferPolicy(TransferPolicy):
	"""Sells the squad members with the lowest statType and buys the
	highest-statType same-position replacements not already owned that fit the
	budget and the per-club cap, using FPL's free transfers. Never takes a
	points hit.

	Free transfers: FPL adds one each week and lets unused ones roll over, up to
	MAX_FREE_TRANSFERS banked. This policy makes no transfers for waitWeeks - 1
	weeks, then in the waitWeeks-th week spends every banked free transfer
	(min(waitWeeks, 5) of them), then starts waiting again. waitWeeks=1 (the
	default) is one transfer every week; waiting more than 5 weeks wastes the
	extra free transfers, same as real FPL. A free transfer that finds no valid
	replacement stays banked for the next batch (so even with waitWeeks=1, a
	week with no valid replacement means two transfers the week after).

	A batch of k transfers sells the first k squad members in sell order
	(_getSellOrder) and replaces each in turn with the best same-position player
	that fits the budget and club cap after the earlier swaps in the batch.

	statType is one of TRANSFER_STAT_NAMES: StatType.FORM (points over the
	trailing windowSize weeks; None = all previous weeks, i.e. points so far this
	season - not the analyzer's default form window), StatType.TOTAL_POINTS, or
	StatType.AVERAGE_POINTS_PER_MATCH / StatType.MEDIAN_POINTS_PER_MATCH (over
	the weeks the player played so far). windowSize only applies to FORM.

	The per-match stats use the same eligibility rules as findBestSquad's
	per-match squadOptimizationStat, but as of the simulated week
	(Analyzer._hasPlayedEnoughGamesForPerMatchStat, Analyzer._hasPlayedRecently):
	an ineligible player (played in under half the weeks so far, or no minutes
	in the last 3) is never bought, and an ineligible squad member is sold
	before any eligible one - so neither a few big matches nor an injured
	player's past average keeps him in the squad.

	For FORM, prepare() always sets the window explicitly, rather than trusting
	the paired SquadSelector to have set it up as a side effect - StatType.FORM
	is shared, mutable, per-player state, so this policy must not silently
	inherit whatever window a previously-run strategy in the same
	compareStrategies() call left it in.

	Keeps per-trial state (banked transfers, weeks waited), reset whenever a
	new trial starts (a different squadData, or the week going backwards)."""
	MAX_FREE_TRANSFERS = 5

	def __init__(self, statType=StatType.FORM, windowSize=None, waitWeeks=1):
		assert statType in TRANSFER_STAT_NAMES, f"Error: transfer stat must be one of {[s.name for s in TRANSFER_STAT_NAMES]}, got {statType!r}"
		assert windowSize is None or statType == StatType.FORM, f"Error: windowSize only applies to StatType.FORM, not {statType.name}"
		assert isinstance(waitWeeks, int) and waitWeeks >= 1, f"Error: waitWeeks must be a positive integer, got {waitWeeks!r}"
		self.statType = statType
		self.windowSize = windowSize
		self.waitWeeks = waitWeeks
		self._candidatePool = None  # lazily built once, shared across all trials/weeks
		self._eligibleIdsByWeek = None  # per-match stats only: {weekIdx: set of eligible playerIds}
		self._resetTrialState(None, None)

	def prepare(self, analyzer):
		if self.statType == StatType.FORM:
			# a window longer than the season never drops a week, so every FORM
			# value is the points over all previous weeks (a uniform divisor)
			analyzer._computeFormStat(self.windowSize if self.windowSize is not None else analyzer.lastCompletedGameWeek + 1)
		if self._candidatePool is None:
			# build it now, at the base prices, so its order doesn't depend on a simulated week
			self._candidatePool = analyzer._buildRandomSquadCandidatePool()
		if self.statType in PER_MATCH_TRANSFER_STATS and self._eligibleIdsByWeek is None:
			self._eligibleIdsByWeek = {
				weekIdx: {p.playerId for p in analyzer.playerNameTbl.values()
						  if analyzer._hasPlayedEnoughGamesForPerMatchStat(p, weekIdx) and analyzer._hasPlayedRecently(p, weekIdx=weekIdx)}
				for weekIdx in range(analyzer._getStartWeek(), analyzer.lastCompletedGameWeek + 1)}

	def _resetTrialState(self, squadData, weekIdx):
		self._squadData = squadData
		self._lastWeekIdx = weekIdx
		self.freeTransfers = 0
		self.weeksWaited = 0

	def _isEligible(self, playerData, weekIdx):
		return self._eligibleIdsByWeek is None or playerData.playerId in self._eligibleIdsByWeek[weekIdx]

	# squadData's players, the first to sell first: ineligible ones (per-match
	# stats only), then by increasing statType for weekIdx.
	def _getSellOrder(self, analyzer, squadData, weekIdx):
		allPlayers = [p for posList in squadData.positionTbl for p in posList]
		return sorted(allPlayers, key=lambda p: (self._isEligible(p, weekIdx), analyzer._getStatValueForWeek(p, self.statType, weekIdx)))

	def _findReplacement(self, analyzer, weekIdx, squadData, outPlayer):
		if self._candidatePool is None:
			self.prepare(analyzer)
		candidates = self._candidatePool[outPlayer.positionId - 1]
		if self._eligibleIdsByWeek is not None:
			candidates = [p for p in candidates if self._isEligible(p, weekIdx)]
		return analyzer._findReplacementPlayer(self.statType, weekIdx, candidates, squadData, outPlayer)

	def selectTransfers(self, analyzer, squadData, weekIdx, weekSquad, weekSubs, rng):
		if squadData is not self._squadData or self._lastWeekIdx is None or weekIdx <= self._lastWeekIdx:
			# the first transfer window of a trial follows the start week
			self._resetTrialState(squadData, weekIdx - 1)
		# one free transfer per call: a week a wrapping policy handled itself (a
		# WildcardTransferPolicy chip week) keeps the banked free transfers but
		# doesn't add one or count toward the wait
		self._lastWeekIdx = weekIdx
		self.freeTransfers = min(self.freeTransfers + 1, self.MAX_FREE_TRANSFERS)
		self.weeksWaited += 1
		if self.weeksWaited < self.waitWeeks:
			return []
		self.weeksWaited = 0
		# pick the replacements against a scratch copy, so each later swap in the
		# batch sees the squad, club counts and bank after the earlier ones
		workingSquad = type(squadData)(len(squadData.positionTbl))
		squadData.copyTo(workingSquad)
		transfers = []
		for outPlayer in self._getSellOrder(analyzer, squadData, weekIdx)[:self.freeTransfers]:
			replacement = self._findReplacement(analyzer, weekIdx, workingSquad, outPlayer)
			if replacement is None:
				continue
			analyzer._applyTransfers(workingSquad, [(outPlayer, replacement)])
			transfers.append((outPlayer, replacement))
		self.freeTransfers -= len(transfers)
		return transfers


class WildcardTransferPolicy(TransferPolicy):
	"""Plays the wildcard chip: in the gameweeks in wildcardWeeks, unlimited
	transfers rebuild the squad into the best squad by points over the trailing
	windowSize weeks (see Analyzer.getBestSquadForWeek, an exhaustive search
	computed once and cached, shared by every trial); in every other week it defers to
	baseTransferPolicy. FPL allows one wildcard in each half of the season, so at
	most one of wildcardWeeks may be in gameweeks 1-19 and one in 20-38.

	wildcardWeeks are the gameweeks the chip is played IN. Transfers chosen after
	gameweek G-1 take effect in gameweek G, so the chip can't be played in
	gameweek 1 (the starting squad is fixed before it). The rebuild uses the
	data up to gameweek G-1 only. Weeks past the available data are ignored with
	a warning. Stateless across trials."""
	NUM_GAMEWEEKS = 38
	LAST_FIRST_HALF_WEEK = 19

	def __init__(self, baseTransferPolicy, wildcardWeeks, windowSize):
		wildcardWeeks = list(wildcardWeeks)
		for week in wildcardWeeks:
			assert isinstance(week, int) and 2 <= week <= self.NUM_GAMEWEEKS, f"Error: wildcard week must be an integer from 2 to {self.NUM_GAMEWEEKS}, got {week!r}"
		assert len(set(wildcardWeeks)) == len(wildcardWeeks), f"Error: duplicate wildcard weeks: {wildcardWeeks}"
		assert sum(1 for week in wildcardWeeks if week <= self.LAST_FIRST_HALF_WEEK) <= 1, f"Error: at most one wildcard may be played in gameweeks 1-{self.LAST_FIRST_HALF_WEEK}: {wildcardWeeks}"
		assert sum(1 for week in wildcardWeeks if week > self.LAST_FIRST_HALF_WEEK) <= 1, f"Error: at most one wildcard may be played in gameweeks {self.LAST_FIRST_HALF_WEEK + 1}-{self.NUM_GAMEWEEKS}: {wildcardWeeks}"
		assert isinstance(windowSize, int) and windowSize >= 1, f"Error: wildcard windowSize must be a positive integer, got {windowSize!r}"
		self.baseTransferPolicy = baseTransferPolicy
		self.wildcardWeeks = frozenset(wildcardWeeks)
		self.windowSize = windowSize

	def prepare(self, analyzer):
		self.baseTransferPolicy.prepare(analyzer)
		for week in sorted(self.wildcardWeeks):
			if week - 1 < analyzer._getStartWeek() or week > analyzer.lastCompletedGameWeek:
				print(f"WARNING: wildcard week {week} is outside the available data (gameweeks {analyzer._getStartWeek()+1}-{analyzer.lastCompletedGameWeek}), so it will never be played")

	def selectTransfers(self, analyzer, squadData, weekIdx, weekSquad, weekSubs, rng):
		if weekIdx + 1 not in self.wildcardWeeks:
			return self.baseTransferPolicy.selectTransfers(analyzer, squadData, weekIdx, weekSquad, weekSubs, rng)
		# the best squad the trial's money buys: its bank plus what fully liquidating
		# its current squad would net at the taxed sell price (Analyzer._getSellPrice).
		# Conservative for players the rebuild ends up keeping - they're never
		# actually sold, so they really keep their full nowCost value - but that
		# only makes this a safe underestimate of the true ceiling, never an
		# overspend once the resulting transfers are applied.
		bank = squadData.bank if squadData.bank is not None else analyzer.budget - squadData.totalCost
		liquidationValue = sum(analyzer._getSellPrice(squadData, p) for posList in squadData.positionTbl for p in posList)
		targetSquad = analyzer.getBestSquadForWeek(weekIdx, self.windowSize, liquidationValue + bank)
		transfers = []
		for posIdx, targetPlayers in enumerate(targetSquad):
			currentPlayers = squadData.positionTbl[posIdx]
			targetIds = {p.playerId for p in targetPlayers}
			currentIds = {p.playerId for p in currentPlayers}
			outPlayers = [p for p in currentPlayers if p.playerId not in targetIds]
			inPlayers = [p for p in targetPlayers if p.playerId not in currentIds]
			assert len(outPlayers) == len(inPlayers)
			transfers.extend(zip(outPlayers, inPlayers))
		return transfers


class Strategy:
	# A complete strategy is always both a squad selection AND a transfer
	# policy - pass NoTransferPolicy() explicitly for a strategy that never
	# transfers, rather than leaving transfers out as if they were optional.
	def __init__(self, name, squadSelector, transferPolicy):
		self.name = name
		self.squadSelector = squadSelector
		self.transferPolicy = transferPolicy


# Builds the strategies to compare from lists of settings (see the constants below,
# and prog/compareWildcardStrategySweep.py for a much longer list):
#   baseline: total-points squad selection, no transfers - everything else is
#     compared against this.
#   squad_form_<N>w: pick the squad by highest points over the trailing N weeks,
#     never transfer.
#   transfer_form_<N>w: baseline squad selection, but sell the worst-FORM player(s)
#     using a trailing N-week window (WorstStatTransferPolicy). A window of None
#     is named transfer_form_all and uses all previous weeks.
#   transfer_<stat>: the same, selling by a non-FORM stat in transferStats
#     (<stat> is its TRANSFER_STAT_NAMES name).
#   Both of the above are built for each wait W in transferWaits: W=1 transfers
#     every week and keeps the plain name; W>1 banks free transfers and spends
#     them all every W weeks, named with a _bank<W> suffix.
#   squad_transfer_form_<N>w: squad_form_<N>w plus weekly transfer_form_<N>w.
#   squad_transfer_form_<N>w_wc<a>_<b>: that, plus a wildcard played in gameweeks a
#     and b (see WildcardTransferPolicy: at most one per half-season). Use windows
#     that are also in squadFormWindows to have the matching no-wildcard strategy
#     to compare to.
def buildStrategies(squadFormWindows, transferFormWindows, wildcardWindows, wildcardSchedules,
					transferWaits=(1,), transferStats=()):
	for statType in transferStats:
		assert statType in TRANSFER_STAT_NAMES and statType != StatType.FORM, f"Error: transferStats takes the non-FORM stats in TRANSFER_STAT_NAMES (FORM uses transferFormWindows), got {statType!r}"

	def waitName(waitWeeks):
		return "" if waitWeeks == 1 else f"_bank{waitWeeks}"

	def windowName(windowSize):
		return "all" if windowSize is None else f"{windowSize}w"

	strategies = [
		Strategy("baseline", FixedStatSquadSelector(StatType.TOTAL_POINTS), NoTransferPolicy()),
	]
	for windowSize in squadFormWindows:
		strategies.append(Strategy(
			f"squad_form_{windowSize}w",
			WindowedFormSquadSelector(windowSize=windowSize),
			NoTransferPolicy(),
		))
	for windowSize in transferFormWindows:
		for waitWeeks in transferWaits:
			strategies.append(Strategy(
				f"transfer_form_{windowName(windowSize)}{waitName(waitWeeks)}",
				FixedStatSquadSelector(StatType.TOTAL_POINTS),
				WorstStatTransferPolicy(StatType.FORM, windowSize, waitWeeks),
			))
	for statType in transferStats:
		for waitWeeks in transferWaits:
			strategies.append(Strategy(
				f"transfer_{TRANSFER_STAT_NAMES[statType]}{waitName(waitWeeks)}",
				FixedStatSquadSelector(StatType.TOTAL_POINTS),
				WorstStatTransferPolicy(statType, waitWeeks=waitWeeks),
			))
	for windowSize in squadFormWindows:
		strategies.append(Strategy(
			f"squad_transfer_form_{windowSize}w",
			WindowedFormSquadSelector(windowSize=windowSize),
			WorstStatTransferPolicy(StatType.FORM, windowSize),
		))
	for windowSize in wildcardWindows:
		for schedule in wildcardSchedules:
			strategies.append(Strategy(
				f"squad_transfer_form_{windowSize}w_wc{'_'.join(str(week) for week in schedule)}",
				WindowedFormSquadSelector(windowSize=windowSize),
				WildcardTransferPolicy(WorstStatTransferPolicy(StatType.FORM, windowSize), schedule, windowSize),
			))
	return strategies


# The default, small, representative set that compareStrategies.py runs. Edit
# these (windows in gameweeks; a schedule is the gameweeks the wildcard is played
# in) to change it. The long list lives in prog/compareWildcardStrategySweep.py.
SQUAD_FORM_WINDOWS = [3, 5, 10]
TRANSFER_FORM_WINDOWS = [None, 3, 5, 10]
WILDCARD_WINDOWS = [10]
WILDCARD_SCHEDULES = [[10, 30]]
TRANSFER_WAITS = [1, 2, 5] # weeks between batches of banked free transfers (1 = every week)
TRANSFER_STATS = [] # non-FORM stats (TRANSFER_STAT_NAMES) to also run transfer_<stat> strategies for


# Converts TRANSFER_STAT_NAMES names (e.g. "avg_ppm") to StatTypes.
def parseTransferStatNames(names):
	statsByName = {name: statType for statType, name in TRANSFER_STAT_NAMES.items()}
	for name in names:
		assert name in statsByName, f"Error: unknown transfer stat {name!r}, expected one of {sorted(statsByName)}"
	return [statsByName[name] for name in names]


# Each argument, if given, overrides its constant above (compareStrategies.py's
# --bankWeeks and --transferStats).
def buildDefaultStrategies(transferWaits=None, transferStats=None):
	return buildStrategies(SQUAD_FORM_WINDOWS, TRANSFER_FORM_WINDOWS, WILDCARD_WINDOWS, WILDCARD_SCHEDULES,
						   TRANSFER_WAITS if transferWaits is None else transferWaits,
						   TRANSFER_STATS if transferStats is None else transferStats)
