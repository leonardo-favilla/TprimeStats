import subprocess
import json
import argparse
import os
import shutil
from utils import unpackLabel

parser = argparse.ArgumentParser(description='Process some integers.')
parser.add_argument('-e', '--era',          type=str,               default='2023',             help='Era of the datacard')
parser.add_argument('-j', '--jsonInput',    type=str,               default='settings.json',    help='Settings JSON file')
#parser.add_argument('-p', '--positive',     action="store_true",                                help='Fix zero bin contents in histograms')
parser.add_argument("-u", "--unblind",      action="store_true",                                help="Use data instead of the background sum")
parser.add_argument('-s', '--suffix',       type=str,               default='',                 help='Suffix labelling the whole run (e.g. histo2023_<suffix>.root)')
parser.add_argument('-m', '--mode',       type=str,               default='csmdlpbig',                 help='Operation mode - each letter activates one part: c=collect histos; s=symmetrize the JES/JER/unclustEn systematics of the settings (jesTotal,jer or the split sources); m=make positive /fix histograms, d=datacard creation, l=limit evaluation, p=plot limit (brazil plot), i=impacts, g=gof, b=bias, f=prefit/postfit plots (not in the default), y=nominal/Up/Down plots of the systematics from the final histo<era>.root, in systematics-plots/ (not in the default), w=copy the plots of the dc-folder to the website (not in the default)')
parser.add_argument('--dryrun',       action="store_true", default=False,                 help='just get run the commands file without executing them')
parser.add_argument('--verbose',       type=int,               default=0,                 help='Verbosity level')
parser.add_argument('-v', '--variant',       type=str,               default='',                 help='Suffix labelling the variant at datacard level)')
parser.add_argument('--testMasses',       type=str,               default='',                 help='Comma-separated masses in GeV for impacts/gof/bias/prefit-postfit (e.g. 1000), default all')
parser.add_argument('--prepostfitToys',   type=int,               default=200,                help='Samplings of the nuisances for the prefit/postfit band (step f)')
args = parser.parse_args()


#--mode: c-collect s-symmetrize JES/JER/unclustEn (from the settings) m-makepositive (zero fix) y-systematics plots d-createdatacard l-limits p-plotbrazil i-impacts g-gof b-bias f-prefit/postfit w-website ; default: csmdlpbig

era             = args.era
unblind         = "--unblind" if args.unblind else ""
histo_suffix    = args.suffix                                                       # suffix of histo<era>_<suffix>.root
sym_suffix      = "_".join(s for s in [args.suffix, "symmetrized" if "s" in args.mode else ""] if s)  # suffix of histo<era>_<suffix>_symmetrized.root
suffix          = "_".join(s for s in [sym_suffix, "zerosFixed" if "m" in args.mode else "" ] if s)   # suffix of the whole run
variant         = args.variant
suffix_dc       = "_".join(s for s in [suffix, variant ] if s)   # suffix for the datacard-level variation
doRun           = not args.dryrun
verbose         = args.verbose

with open(args.jsonInput) as file:
    print("Opening JSON file {}".format(args.jsonInput))
    jsoninput   = json.load(file)

output_dir      = jsoninput["dc-folder"][era].rstrip("/")
# fits on real data (in all categories with -u, or in the categories with the real-data flag): impacts on data_obs and GoF with postfit toys
realData        = args.unblind or any(flag for _, flag in jsoninput["categories"])
massPoints      = [ unpackLabel(signal,verbose)[0] for signal in jsoninput["processes"]["signals"]]



# Save a copy of the settings and the list of commands in the output folder, to be able to rerun exactly the same analysis
os.makedirs(output_dir, exist_ok=True)
settings_file   = f"{output_dir}/settings{f'_{suffix}' if suffix else ''}.json"
commands_file   = f"{output_dir}/commands{f'_{suffix}' if suffix else ''}.sh"
shutil.copy(args.jsonInput, settings_file)
with open(commands_file, "w") as f:
    f.write(f"cd {os.getcwd()}\n")

suffix_opt      = f"--suffix {suffix}" if suffix else ""
variant_opt      = f"--variant {variant}" if variant else ""
suffix_dc_opt      = f"--suffix {suffix_dc}" if variant else suffix_opt


def write_run(cmd, doRun=True):
    with open(commands_file, "a") as f:
        print(f"Writing: {cmd}")
        f.write(cmd + "\n")
    if(doRun):
        print(f"Running: {cmd}")
        subprocess.run(cmd, shell=True, check=True)

fitoptions=""#we should give as arguments to the limit functions some options - there might be the need
# histogram steps are done era by era: for combined eras (e.g. 2023+2024) they are repeated for each era, so that the commands file of the combination contains everything
for sub_era in era.split("+"):
    sub_era_dir = jsoninput["dc-folder"][sub_era].rstrip("/")
    if ("c" in args.mode):
        write_run(f"python3 CollectHistos.py -e {sub_era} -j {settings_file} --addSyst {f'--suffix {histo_suffix}' if histo_suffix else ''} {unblind}",doRun=False)

    if ("s" in args.mode):
        # JES/JER/unclustered-energy systematics of the settings (jesTotal,jer; or the split sources jer0-5, jesRegrouped_*, unclustEn)
        sym_systs = ",".join(s["name"] for s in jsoninput["systematics"].values() if s.get("name","").startswith(("jes","jer","unclustEn")))
        write_run(f"python3 symmetrizeHistos.py -i {sub_era_dir}/histo{sub_era}{f'_{histo_suffix}' if histo_suffix else ''}.root -s {sym_systs}",doRun=False)

    if ("m" in args.mode):
        write_run(f"python3 makePositiveHistos.py -i {sub_era_dir}/histo{sub_era}{f'_{sym_suffix}' if sym_suffix else ''}.root -j {settings_file} {unblind}",doRun=False)

    if ("y" in args.mode):
        # nominal/Up/Down of every systematic, from the histo file used by the datacards, in <sub_era_dir>/systematics-plots/
        write_run(f"python3 plotSystematics.py -i {sub_era_dir}/histo{sub_era}{f'_{suffix}' if suffix else ''}.root -e {sub_era} -j {settings_file}",doRun=False)

if ("d" in args.mode):
    write_run(f"python3 CreateDatacards.py -e {era} -j {settings_file} --addSyst --addMCStat {suffix_opt} {variant_opt} {unblind}",doRun=False)

if ("l" in args.mode):
    write_run(f"python3 RunLimits.py -e {era} -j {settings_file} {suffix_dc_opt} {unblind}",doRun=False)

if ("p" in args.mode):
    write_run(f"python3 BrazilPlot.py -e {era} -j {settings_file} {suffix_dc_opt} {unblind}",doRun=False)

#unpackLabel(signal,verbose)[0] for signal in jsoninput["processes"]["signals"]]
for signal in jsoninput["processes"]["signals"]:
    mass=str(int(1000*unpackLabel(signal,verbose)[0]))
    if args.testMasses and mass not in args.testMasses.split(","): continue
    signalpath=output_dir+"/"+signal+"_"+suffix_dc+"/"
    # Minuit fallback (Simplex, then Migrad with tolerance 1), only for the fits that fail: otherwise a failed conditional fit
    # at a crossing (status -1) makes combineTool drop the parameter from impact.json
    impactOptions = "--robustFit 1 --cminDefaultMinimizerStrategy=1 --setParameterRanges r=-100,100 --cminFallbackAlgo Minuit2,Simplex,0:0.1 --cminFallbackAlgo Minuit2,Migrad,0:1" # -t -1 --autoBoundsPOIs r --autoRange 1 --cminDefaultMinimizerStrategy=1
    if("i" in args.mode):
        if realData:
            # impacts on data_obs (no Asimov)
            write_run(f"python3 doImpacts.py -e {era} -m {mass} --signal {signal} --sigpath {signalpath} -j {settings_file} {suffix_opt} --outdir impacts_data --FitOption '{impactOptions}'",doRun=False)
        else:
            # impacts on the Asimov dataset, background only (r=0) and with r = median expected limit of the mass, each in its own folder
            for r in ["0", "expected"]:
                write_run(f"python3 doImpacts.py -e {era} -m {mass} --signal {signal} --sigpath {signalpath} -j {settings_file} {suffix_opt} --outdir impacts_r{r} --expectSignal {r} --FitOption '{impactOptions}'",doRun=False)
    if("g" in args.mode):
        write_run(f"python3 doGoodnessOfFit.py -e {era} -m {mass} --signal {signal} --sigpath {signalpath} -j {settings_file} -t 500 -s 123456 {suffix_opt} {'--postfitToys' if realData else ''}",doRun=False)
    if("b" in args.mode):
        write_run(f"python3 doBiasTest.py -e {era} -m {mass} --signal {signal} --sigpath {signalpath} -j {settings_file} -t 500 {suffix_opt}",doRun=False)
    if("f" in args.mode):
        write_run(f"python3 doPrePostFit.py -e {era} -m {mass} --signal {signal} --sigpath {signalpath} -j {settings_file} {suffix_opt} -t {args.prepostfitToys} {'-u' if args.unblind else ''}",doRun=False)

# last step: the plots of all the steps above on the website (also after a failed step, with what exists)
if ("w" in args.mode):
    write_run(f"python3 publishWebsite.py -i {output_dir} -j {settings_file}",doRun=False)
    # combined eras: the systematics plots are in the dc-folder of each era, outside output_dir
    for sub_era in era.split("+"):
        sub_era_dir = jsoninput["dc-folder"][sub_era].rstrip("/")
        if "y" in args.mode and sub_era_dir != output_dir:
            write_run(f"python3 publishWebsite.py -i {sub_era_dir}/systematics-plots -j {settings_file}",doRun=False)


#The best way is to first write, then run, otherwise when it fails it does not write and one cannot run the failed command for debugging
# a failed command doesn't stop the next ones, but the script exits with an error at the end
if(doRun):
    subprocess.run(f"rc=0; trap 'rc=1' ERR; source {commands_file}; exit $rc", shell=True, check=True, executable="/bin/bash")
