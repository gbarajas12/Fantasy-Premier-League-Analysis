import argparse
import sys
import pathlib
sys.path.insert(0, "%s/../lib" % pathlib.Path(__file__).parent.resolve())
import analyzer
			
if __name__ == '__main__':

	parser = argparse.ArgumentParser(description='Finds the best team by a specified metric, given the FPL database. Run grab_fpl_data.py to generate the data directory')
	parser.add_argument('fplDataDir', help='Directory of FPL data files, as written by grab_fpl_data.py')
	parser.add_argument('outputFile', help='Name of file to which best team information will be written')
	parser.add_argument('-c', '--configFile', required=False, help='Name of the file that configures analysis (e.g. which players to exclude)')
	parser.add_argument('--inputSquad', required=False, help='Name of file containing input squad. If provided, will output best transfer choices.')
	parser.add_argument('--maxNumTransfers', required=False, help='Maximum number of transfers allowed from input squad. If specified, will find best transfers instead of best overall team.')
	parser.add_argument('--squadStat', required=False, default='total_points', choices=list(analyzer.VALID_SQUAD_OPTIMIZATION_STATS), help='Stat findBestSquad/findBestTransferOptions optimizes for when choosing the 15-man squad. Defaults to total_points.')
	parser.add_argument('--outputSquadJSON', required=False, help='Name of file to which the resulting squad will be written as json, in the same format as the --inputSquad file. For best transfers, this is the input squad with the transfers applied.')
	parser.add_argument('--freeHit', action='store_true', help='Optimize the active squad (starting 11) rather than the full squad of 15: the substitutes get the least money possible, and then only what the best active squad leaves over. With --inputSquad, allows unlimited transfers from that squad, with the budget being its bank plus what its players sell for (after the tax on profits). Otherwise, the budget is the one in the config file.')
	args = parser.parse_args()
	if args.freeHit and args.maxNumTransfers is not None:
		parser.error('--freeHit allows unlimited transfers, so it cannot be combined with --maxNumTransfers')

	inputSquadFn = vars(args)['inputSquad']
	maxNumTransfers = vars(args)['maxNumTransfers']
	fplDataDir = vars(args)['fplDataDir']
	squadStat = vars(args)['squadStat']
	outputSquadJson = vars(args)['outputSquadJSON']
	outFn = vars(args)['outputFile']
	configFn = vars(args)['configFile']

	analyzer = analyzer.Analyzer()
	if configFn is not None:
		analyzer.readConfigFile(configFn)
	analyzer.readDataFromDir(fplDataDir)
	#analyzer._runLinearRegression()
	if inputSquadFn is not None and maxNumTransfers is not None:
		maxNumTransfers = int(maxNumTransfers)
		analyzer.findBestTransferOptions(inputSquadFn, maxNumTransfers, outFn, squadStat, outputSquadJson)
	elif args.freeHit:
		analyzer.findFreeHitSquad(outFn, squadStat, outputSquadJson, inputSquadFn)
	else:
		analyzer.findBestSquad(outFn, squadStat, outputSquadJson)


