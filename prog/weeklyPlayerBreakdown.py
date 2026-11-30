import argparse
import json
import os
import sys
import pathlib
sys.path.insert(0, "%s/../lib" % pathlib.Path(__file__).parent.resolve())
import fpl_data_files
import weekly_player_data

if __name__ == '__main__':

	parser = argparse.ArgumentParser(description="Writes a week-by-week stat breakdown (cost, points, minutes played, etc.) for one player to a TSV file. Standalone - reads the JSON files grab_fpl_data.py writes directly, without going through Analyzer. Run grab_fpl_data.py to generate the data directory.")
	parser.add_argument('fplDataDir', help='Directory of FPL data files, as written by grab_fpl_data.py')
	parser.add_argument('playerName', help="Player's full name, exactly as it appears in the FPL database (e.g. 'Mohamed Salah')")
	parser.add_argument('outputFile', help='Name of file to which the weekly breakdown will be written, as TSV')
	parser.add_argument('--numWeeksForForm', type=int, default=3, help='Trailing window size (in weeks) for the Form column. Defaults to 3.')
	args = parser.parse_args()

	def readJson(fn):
		path = os.path.join(args.fplDataDir, fn)
		assert os.path.isfile(path), f"Error: {fn} not found in FPL data directory {args.fplDataDir}. Run grab_fpl_data.py to generate it."
		with open(path, 'r') as fIn:
			return json.load(fIn)

	bootstrapData = readJson(fpl_data_files.TOP_LEVEL_FN)
	gameweekPlayerData = readJson(fpl_data_files.GAMEWEEK_PLAYER_FN)
	costFn = os.path.join(args.fplDataDir, fpl_data_files.GAMEWEEK_COST_FN)
	costHistoryData = None
	if os.path.isfile(costFn):
		with open(costFn, 'r') as fIn:
			costHistoryData = json.load(fIn)

	breakdown = weekly_player_data.getWeeklyBreakdown(bootstrapData, gameweekPlayerData, args.playerName, costHistoryData, args.numWeeksForForm)
	with open(args.outputFile, 'w') as fOut:
		fOut.write("Week\tCost\tWeekPoints\tMinutesPlayed\tTotalPoints\tForm\tMedianPoints\n")
		for row in breakdown:
			fOut.write("%d\t%.1f\t%d\t%d\t%d\t%.2f\t%.1f\n" % (
				row['week'], row['cost'], row['weekPoints'], row['minutesPlayed'],
				row['totalPoints'], row['form'], row['medianPoints']))
	print(f"Wrote {len(breakdown)} week(s) of data for {args.playerName} to {args.outputFile}")
