import math
import subprocess
import os
import optparse
import json
import shutil

# Prefit and postfit plots of a mass point: background-only FitDiagnostics fit in <signal folder>/prepostfit/, then plotPrePostFit.py
# --robustHesse 1: without it the covariance matrix is often not accurate (covQual 2) and combine does not save the uncertainties of the shapes
# Band of the shapes (--saveWithUncertainties): combine samples the nuisances N times (--numToysForShapes) and in every bin takes
# sigma^2 = sum_t (x_t - x_bestfit)^2 / N. The sampling is slow (numerical integrals of every process at every sampling), so the N
# samplings are split in --jobs FitDiagnostics run in parallel with seeds seed, seed+1, ... (same fit in all of them), and merged:
# same contents, sigma^2 = sum_k n_k sigma_k^2 / sum_k n_k, which is the formula of combine on all the samplings together
usage = "python3 doPrePostFit.py"
parser = optparse.OptionParser(usage)
parser.add_option("-e", "--era",       dest="era",       type=str, default="2022",          help="Era of the datacard")
parser.add_option("-m", "--massPoint", dest="massPoint", type=int, default=700,             help="Tprime mass point")
parser.add_option("-j", "--jsonInput", dest="jsonInput",           default="settings.json", help="Settings JSON file")
parser.add_option("-u", "--unblind",   dest="unblind",   action="store_true", default=False, help="Fit to real data (legend \"Data\" in all the plots)")
parser.add_option("-t", "--toys",      dest="toys",      type=int, default=200,             help="Samplings of the nuisances for the band (--numToysForShapes, in total)")
parser.add_option("-s", "--seed",      dest="seed",      type=int, default=123456,          help="Random seed of the first job")
parser.add_option(      "--jobs",      dest="jobs",      type=int, default=8,               help="FitDiagnostics run in parallel, each with toys/jobs samplings")
parser.add_option(      "--outdir",    dest="outdir",    type=str, default="prepostfit",    help="Subfolder of the signal folder for the outputs")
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
prepostfit_dir  = f"{sig_folder}/{opt.outdir}/"
signal          = f"TprimeToTZ_{mass}" if opt.signal =='' else opt.signal
toys_per_job    = math.ceil(opt.toys / opt.jobs)                                   # rounded up: every job gets the same number of samplings
seeds           = [opt.seed + i for i in range(opt.jobs)]
fit_options     = f"--skipSBFit --robustHesse 1 --saveShapes --saveWithUncertainties --numToysForShapes {toys_per_job} --rMin -250 --rMax 250"
merged_file     = f"{prepostfit_dir}/fitDiagnostics_prepostfit.root"


def merge_fitdiagnostics(files, weights, output):
    """one fitDiagnostics file from the same fit run with different seeds: contents of the first file (checked equal in all),
    errors of the shapes and normalizations and covariances (total_covar) = weighted mean of the squared errors / covariances"""
    import ROOT
    shutil.copy(files[0], output)
    out     = ROOT.TFile.Open(output, "UPDATE")
    inputs  = [ROOT.TFile.Open(f) for f in files]
    wsum    = sum(weights)
    for shapes_dir in ["shapes_prefit", "shapes_fit_b", "shapes_fit_s"]:
        if not out.Get(shapes_dir):
            continue
        for channel in [k.GetName() for k in out.Get(shapes_dir).GetListOfKeys()]:
            path = f"{shapes_dir}/{channel}"
            for key in out.Get(path).GetListOfKeys():
                if not key.GetClassName().startswith(("TH1", "TH2")):
                    continue                                                # data (TGraphAsymmErrors): same in all files
                hists   = [f.Get(f"{path}/{key.GetName()}") for f in inputs]
                merged  = out.Get(f"{path}/{key.GetName()}")
                for b in range(merged.GetNcells()):
                    contents = [h.GetBinContent(b) for h in hists]
                    if key.GetClassName().startswith("TH2"):                # total_covar: covariances, mean of the files
                        merged.SetBinContent(b, sum(w*c for w, c in zip(weights, contents)) / wsum)
                        continue
                    if max(contents) - min(contents) > 1e-6 * max(abs(c) for c in contents) + 1e-12:
                        raise RuntimeError(f"{path}/{key.GetName()} bin {b}: different contents {contents}, the fits are not the same")
                    merged.SetBinError(b, math.sqrt(sum(w*h.GetBinError(b)**2 for w, h in zip(weights, hists)) / wsum))
    out.Write("", ROOT.TObject.kOverwrite)                                  # all the modified histograms at once (one write per object is very slow)
    for norm_set in ["norm_prefit", "norm_fit_b", "norm_fit_s"]:            # normalizations per process (RooRealVar with error)
        merged = out.Get(norm_set)
        if not merged:
            continue
        sets = [f.Get(norm_set) for f in inputs]
        for var in merged:
            var.setError(math.sqrt(sum(w*s.find(var.GetName()).getError()**2 for w, s in zip(weights, sets)) / wsum))
        out.WriteTObject(merged, norm_set, "Overwrite")
    out.Close()


print(f"Running prefit/postfit for era {era}, mass {mass} in {prepostfit_dir}: {opt.jobs} jobs x {toys_per_job} samplings")
os.makedirs(prepostfit_dir, exist_ok=True)

subprocess.run(f"text2workspace.py ../{signal}.txt -m 125 -o workspace_{signal}.root", shell=True, check=True, cwd=prepostfit_dir)
jobs = []
for seed in seeds:
    log = open(f"{prepostfit_dir}/fit_{seed}.log", "w")
    jobs.append(subprocess.Popen(f"combine -M FitDiagnostics -d workspace_{signal}.root -m 125 {fit_options} -s {seed} -n _prepostfit_{seed}",
                                 shell=True, cwd=prepostfit_dir, stdout=log, stderr=subprocess.STDOUT))
failed = [seed for seed, job in zip(seeds, jobs) if job.wait() != 0]
if failed:
    raise RuntimeError(f"FitDiagnostics failed for seeds {failed}, see {prepostfit_dir}/fit_<seed>.log")
merge_fitdiagnostics([f"{prepostfit_dir}/fitDiagnostics_prepostfit_{seed}.root" for seed in seeds], [toys_per_job]*len(seeds), merged_file)
print(f"Merged {opt.jobs} fits in {merged_file}")
subprocess.run(f"python3 plotPrePostFit.py -i {merged_file} -d {sig_folder}/{signal}.txt -e {era} -j {opt.jsonInput} {'-u' if opt.unblind else ''}", shell=True, check=True, cwd=".")
