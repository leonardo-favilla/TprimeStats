import ROOT
import argparse
import json
from loadHists import loadHists

parser  = argparse.ArgumentParser(description='Process ROOT files to fix zero bin contents in histograms.')
parser.add_argument("-i", "--infile",       type=str,               help='Input ROOT file', required=True)
parser.add_argument("-j", "--jsonInput",    type=str,               help='Settings JSON file (backgrounds and real-data flags of the categories, for the pseudo-data)', required=True)
parser.add_argument("-u", "--unblind",      action="store_true",    help="Real data in all the categories: data_obs is never rebuilt")
args    = parser.parse_args()

infilename      = args.infile
outfilename     = infilename.replace(".root","_zerosFixed.root")

outfile         = ROOT.TFile.Open(outfilename, "RECREATE")
thrInput        = 0.00000001 # if content less than this threshold
thrOutput       = 0.000001  # set value to this
histo_dict      = loadHists(infilename)
with open(args.jsonInput) as file:
    jsonInput   = json.load(file)
backgrounds     = jsonInput["processes"]["backgrounds"]
# categories with pseudo-data (sum of the backgrounds, CollectHistos.py): blinded and without the real-data flag
pseudo_data_cats = [] if args.unblind else [cat for cat, useRealData in jsonInput["categories"] if not useRealData]

print(histo_dict.keys())

fixed_dict      = {}
for histo_name,histo in histo_dict.items():
    tmp = histo.Clone(histo_name)
    tmp.SetDirectory(0)
    if "data_obs" not in histo_name: # never touch data
        for i in range(0, histo.GetNbinsX()+2):
            if histo.GetBinContent(i) < thrInput :
                print(f"Setting bin {i} of histogram {histo.GetName()} to {thrOutput} because it content is {histo.GetBinContent(i)} which is below the threshold {thrInput}")
                tmp.SetBinContent(i, thrOutput)
                tmp.SetBinError(i, thrOutput*0.99)
    fixed_dict[histo_name] = tmp

# processes absent from a category (nominal empty: every bin 1..N below thrInput, now thrOutput) but with a non-empty
# systematic variation (a few MC events migrating in): combine turns up/nominal into a huge normalization factor
# (e.g. x1e5), which blows up the toys and the fits. The variations of an absent process are set equal to its nominal.
processes       = backgrounds + jsonInput["processes"].get("signals", [])
categories      = [cat for cat, _ in jsonInput["categories"]]
prefixes        = sorted([(f"hist_{p}_{c}_", p, c) for p in processes for c in categories], key=lambda x: -len(x[0]))
variations_of   = {}            # (process, category) -> names of its Up/Down histograms (longest matching prefix)
for histo_name in fixed_dict:
    if not (histo_name.endswith("Up") or histo_name.endswith("Down")):
        continue
    for prefix, p, c in prefixes:
        if histo_name.startswith(prefix):
            variations_of.setdefault((p, c), []).append(histo_name)
            break
n_absent        = 0
for (p, c), names in variations_of.items():
    nominal_name = f"hist_{p}_{c}_nominal"
    if nominal_name not in histo_dict:
        continue
    raw_nominal = histo_dict[nominal_name]
    # only the bins used by combine (1..N): under/overflow are not in the datacard
    if any(raw_nominal.GetBinContent(i) >= thrInput for i in range(1, raw_nominal.GetNbinsX()+1)):
        continue
    n_absent += 1
    changed = [n for n in names if fixed_dict[n].Integral() > 10*fixed_dict[nominal_name].Integral()]
    print(f"{p} absent from {c} (empty nominal): its {len(names)} variations set to the nominal"
          + (f"; the non-empty ones were: " + ", ".join(f"{n[len(f'hist_{p}_{c}_'):]} ({fixed_dict[n].Integral():.3g})" for n in changed) if changed else ""))
    for n in names:
        tmp = fixed_dict[nominal_name].Clone(n)
        tmp.SetDirectory(0)
        fixed_dict[n] = tmp
print(f"{n_absent} (process, category) pairs with an empty nominal: variations set to the nominal")

# pseudo-data = sum of the fixed backgrounds, i.e. exactly the background model of the datacards: the pseudo-data of CollectHistos.py
# are the sum of the raw backgrounds, lower than the model in the bins where a background is negative (set to thrOutput above)
# real data is never changed
for cat in pseudo_data_cats:
    data_name   = f"hist_data_obs_{cat}_nominal"
    if data_name not in fixed_dict:
        raise RuntimeError(f"{data_name} not found in {infilename}: categories of {args.jsonInput} different from the ones of the file")
    pseudo      = None
    for process in backgrounds:
        bkg     = fixed_dict[f"hist_{process}_{cat}_nominal"]
        if pseudo is None:
            pseudo = bkg.Clone(data_name)
            pseudo.SetDirectory(0)
        else:
            pseudo.Add(bkg)
    old         = fixed_dict[data_name]
    for i in range(0, old.GetNbinsX()+2):
        if abs(pseudo.GetBinContent(i) - old.GetBinContent(i)) > 1e-6*max(1., abs(pseudo.GetBinContent(i))):
            print(f"Pseudo-data {cat} bin {i}: {old.GetBinContent(i)} -> {pseudo.GetBinContent(i)} (sum of the fixed backgrounds)")
    fixed_dict[data_name] = pseudo

outfile.cd()
for histo_name, tmp in fixed_dict.items():
    tmp.Write(histo_name, ROOT.TObject.kOverwrite)
outfile.Close()
print(f"Histograms with fixed zero bins{' and pseudo-data rebuilt in ' + ', '.join(pseudo_data_cats) if pseudo_data_cats else ''} saved to {outfilename}")
