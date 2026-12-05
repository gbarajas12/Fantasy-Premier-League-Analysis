import argparse
import sys
import pathlib
sys.path.insert(0, "%s/../lib" % pathlib.Path(__file__).parent.resolve())
import analyzer
import strategies

if __name__ == '__main__':

	parser = argparse.ArgumentParser(description='Compares season-long FPL strategies across randomly generated starting squads. Run grab_fpl_data.py to generate the data directory')
	parser.add_argument('fplDataDir', help='Directory of FPL data files, as written by grab_fpl_data.py')
	parser.add_argument('outputFile', help='Name of file to which the strategy comparison summary will be written')
	parser.add_argument('-c', '--configFile', required=False, help='Name of the file that configures analysis (e.g. which players to exclude)')
	parser.add_argument('--numTrials', type=int, default=20, help='Number of randomly generated starting squads to run each strategy against')
	parser.add_argument('--bankWeeks', type=int, nargs='+', required=False, help='Weeks to wait between batches of transfers (one free transfer is added per week, up to 5 banked; 1 = a transfer every week). Each transfer strategy is run once per value, named with a _bank<W> suffix for W > 1. Default: %s' % strategies.TRANSFER_WAITS)
	statNames = [name for name in strategies.TRANSFER_STAT_NAMES.values() if name != 'form']
	parser.add_argument('--transferStats', nargs='+', choices=statNames, required=False, help='Also run a transfer_<stat> strategy (sell the worst player(s) by that stat) for each of these stats. Default: %s' % [strategies.TRANSFER_STAT_NAMES[s] for s in strategies.TRANSFER_STATS])
	parser.add_argument('--seed', type=int, required=False, help='Random seed, for reproducible comparisons')
	args = parser.parse_args()

	analyzer = analyzer.Analyzer()
	if args.configFile is not None:
		analyzer.readConfigFile(args.configFile)
	analyzer.readDataFromDir(args.fplDataDir)
	strategyList = strategies.buildDefaultStrategies(
		args.bankWeeks,
		None if args.transferStats is None else strategies.parseTransferStatNames(args.transferStats))
	results = analyzer.compareStrategies(strategyList, args.numTrials, seed=args.seed, outFn=args.outputFile)
	for name, pointsList in analyzer.sortStrategyResultsByMeanPoints(results):
		print("%s: mean=%.1f n=%d" % (name, sum(pointsList) / len(pointsList), len(pointsList)))
