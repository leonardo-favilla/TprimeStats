import subprocess
import os
import optparse
import json

# Prefit and postfit plots of a mass point: background-only FitDiagnostics fit in <signal folder>/prepostfit/, then plotPrePostFit.py
# --robustHesse 1: without it the covariance matrix is often not accurate (covQual 2) and combine does not save the uncertainties of the shapes
usage = "python3 doPrePostFit.py"
parser = optparse.OptionParser(usage)
parser.add_option("-e", "--era",       dest="era",       type=str, default="2022",          help="Era of the datacard")
parser.add_option("-m", "--massPoint", dest="massPoint", type=int, default=700,             help="Tprime mass point")
parser.add_option("-j", "--jsonInput", dest="jsonInput",           default="settings.json", help="Settings JSON file")
parser.add_option("-u", "--unblind",   dest="unblind",   action="store_true", default=False, help="Fit to real data (legend \"Data\" in all the plots)")
parser.add_option(      "--suffix",    dest="suffix",    type=str, default="",              help="Suffix of the datacard folder (e.g. TprimeToTZ_700_<suffix>)")
parser.add_option('--sigpath',        dest='sigpath',         type=str,   default = '',                                   help='Input the signal path as an argument rather than deriving it here')
parser.add_option('--signal',        dest='signal',         type=str,   default = '',                                   help='Input the signal as well')
(opt, args) = parser.parse_args()

with open(opt.jsonInput) as file:
    jsoninput = json.load(file)

era             = opt.era
mass            = str(opt.massPoint)
dc_folder       = jsoninput["dc-folder"][era]
sig_folder      = f"{dc_folder}/TprimeToTZ_{mass}{f'_{opt.suffix}' if opt.suffix else ''}" if opt.sigpath=='' else opt.sigpath
prepostfit_dir  = f"{sig_folder}/prepostfit/"
signal          = f"TprimeToTZ_{mass}" if opt.signal =='' else opt.signal
fit_options     = "--skipSBFit --robustHesse 1 --saveShapes --saveWithUncertainties --numToysForShapes 20 --rMin -250 --rMax 250"

print(f"Running prefit/postfit for era {era}, mass {mass} in {prepostfit_dir}")
os.makedirs(prepostfit_dir, exist_ok=True)

subprocess.run(f"text2workspace.py ../{signal}.txt -m 125 -o workspace_{signal}.root",                          shell=True, check=True, cwd=prepostfit_dir)
subprocess.run(f"combine -M FitDiagnostics -d workspace_{signal}.root -m 125 {fit_options} -n _prepostfit",      shell=True, check=True, cwd=prepostfit_dir)
subprocess.run(f"python3 plotPrePostFit.py -i {prepostfit_dir}/fitDiagnostics_prepostfit.root -d {sig_folder}/{signal}.txt -e {era} -j {opt.jsonInput} {'-u' if opt.unblind else ''}", shell=True, check=True, cwd=".")
