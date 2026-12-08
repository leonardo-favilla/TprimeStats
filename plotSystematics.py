import argparse
import json
import math
import os
import re
import ROOT
import cmsstyle as CMS
from utils import getLumi
ROOT.gROOT.SetBatch()
ROOT.gStyle.SetOptStat(0)
ROOT.gErrorIgnoreLevel = ROOT.kWarning                                      # no "Info in <TCanvas::Print>" for every saved plot

# Nominal (black), Up (blue) and Down (red) of every shape systematic, for every MC process and region of a histo<era>[_<suffix>].root
# Everything is read from the file: regions from hist_data_obs_<region>_nominal, processes from hist_<process>_<region>_nominal,
# systematics from hist_<process>_<region>_<syst>Up/Down (only the processes that have the systematic)
# Plots in <folder of the file>/systematics-plots/<syst>/<process>_<region>.png and .pdf (or in the folder given with -o)

parser = argparse.ArgumentParser(description="Nominal, Up and Down of every systematic, for every MC process and region of a histo.root")
parser.add_argument("-i", "--input",        dest="input",       required=True,  help="histo<era>[_<suffix>].root (CollectHistos.py, symmetrizeHistos.py, makePositiveHistos.py)")
parser.add_argument("-e", "--era",          dest="era",         default=None,   help="Era for the luminosity of the header, e.g. 2024 or 2023+2024 (default: from the file name histo<era>...)")
parser.add_argument("-j", "--jsonInput",    dest="jsonInput",   default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json"),
                                                                                help="Settings JSON file (lumi_dict and variable), default the settings.json of the repo")
parser.add_argument("--processes",          dest="processes",   default="",     help="Comma-separated processes to plot (default all the MC processes of the file)")
parser.add_argument("--systs",              dest="systs",       default="",     help="Comma-separated systematics to plot (default all the systematics of the file)")
parser.add_argument("-o", "--outdir",       dest="outdir",      default=None,   help="Output folder (default <folder of the file>/systematics-plots)")
args = parser.parse_args()

input_file  = os.path.abspath(args.input)
era         = args.era
if era is None:
    match = re.match(r"histo([0-9][0-9A-Za-z+]*?)(_.*)?\.root$", os.path.basename(input_file))
    if not match:
        raise SystemExit(f"Cannot read the era from the file name {os.path.basename(input_file)}: give it with -e")
    era = match.group(1)
with open(args.jsonInput) as file:
    jsonInput   = json.load(file)
lumi        = getLumi(jsonInput["lumi_dict"], era)
xtitles     = {"MT_T": "M_{T}^{T'} [GeV]"}
xtitle      = xtitles.get(jsonInput.get("variable", ""), jsonInput.get("variable", ""))
outdir      = os.path.abspath(args.outdir) if args.outdir else os.path.join(os.path.dirname(input_file), "systematics-plots")
only_procs  = set(p for p in args.processes.split(",") if p)
only_systs  = set(s for s in args.systs.split(",") if s)

colors      = {"nominal": ROOT.kBlack, "Up": ROOT.kBlue, "Down": ROOT.kRed}


############# Content of the file #############
def file_content(rootfile):
    """[(process, region, syst)] with nominal, Up and Down in the file"""
    names       = {key.GetName() for key in rootfile.GetListOfKeys()}
    regions     = sorted(n[len("hist_data_obs_"):-len("_nominal")] for n in names if n.startswith("hist_data_obs_") and n.endswith("_nominal"))
    if not regions:
        raise SystemExit(f"No hist_data_obs_<region>_nominal in {input_file}: not a histo.root of CollectHistos.py")
    bases       = {}                                                        # {"<process>_<region>": (process, region)}
    for n in names:
        if not (n.startswith("hist_") and n.endswith("_nominal")) or n.startswith("hist_data_obs_"):
            continue
        base = n[len("hist_"):-len("_nominal")]
        for region in sorted(regions, key=len, reverse=True):               # longest region first: a region can end with another one
            if base.endswith(f"_{region}"):
                bases[base] = (base[:-len(region)-1], region)
                break
    content     = []
    for n in names:
        if not (n.startswith("hist_") and n.endswith("Up")):
            continue
        stem = n[len("hist_"):-len("Up")]
        # longest base: the systematic is what follows "<process>_<region>_" (systematics can contain "_", e.g. QCDScale_TT)
        base = max((b for b in bases if stem.startswith(f"{b}_")), key=len, default=None)
        if base is None or f"hist_{stem}Down" not in names:
            continue
        process, region = bases[base]
        syst            = stem[len(base)+1:]
        if (only_procs and process not in only_procs) or (only_systs and syst not in only_systs):
            continue
        content.append((process, region, syst))
    return sorted(content, key=lambda c: (c[2], c[0], c[1]))


def get_hist(rootfile, name):
    hist = rootfile.Get(name)
    hist.SetDirectory(0)
    return hist


############# Plot #############
def redraw_cms_header(pad):
    """cmsDiCanvas draws the header with its own margins: after changing the margins remove it (TLatex) and draw it again"""
    for obj in list(pad.GetListOfPrimitives()):
        if obj.InheritsFrom("TLatex"):
            pad.GetListOfPrimitives().Remove(obj)
    CMS.CMS_lumi(pad, 0)


def ratio_hist(var, nom, name):
    """var / nominal, 1 in the bins with nominal <= 0 (no relative variation defined)"""
    ratio = var.Clone(name)
    ratio.SetDirectory(0)
    for i in range(1, nom.GetNbinsX()+1):
        n = nom.GetBinContent(i)
        ratio.SetBinContent(i, var.GetBinContent(i)/n if n > 0 else 1.)
        ratio.SetBinError(i, 0.)
    return ratio


def ratio_half_width(ratios, default=0.5):
    """half width of the ratio panel around 1: the default one, enlarged (up to 1) to show all the bins"""
    max_deviation = max(abs(r.GetBinContent(i) - 1) for r in ratios for i in range(1, r.GetNbinsX()+1))
    return min(max(default, math.ceil(12*max_deviation)/10), 1.0)          # 1.2 x max deviation, rounded up to 0.1


def plot(nom, up, down, process, region, syst, filename):
    r_up        = ratio_hist(up,   nom, f"ratio_up_{process}_{region}_{syst}")
    r_down      = ratio_hist(down, nom, f"ratio_down_{process}_{region}_{syst}")
    half_width  = ratio_half_width([r_up, r_down])
    xmin        = nom.GetXaxis().GetXmin()
    xmax        = nom.GetXaxis().GetXmax()
    ymin        = 1e-3                                                      # log scale: bins at 1e-6 (zero fix) stay below the axis, their variations are in the ratio
    ymax        = 1e3 * max(max(h.GetMaximum() for h in (nom, up, down)), ymin)

    canvas      = CMS.cmsDiCanvas(f"c_{process}_{region}_{syst}", xmin, xmax, ymin, ymax, 1 - half_width, 1 + half_width,
                                  xtitle, "Events", "Var./Nom.", square=True, iPos=0)
    # wider left margin than cmsDiCanvas (0.15): the y labels have up to 5 digits; y titles moved by the same factor
    for i_pad in [1, 2]:
        pad     = canvas.cd(i_pad)
        frame   = pad.GetListOfPrimitives().FindObject("hframe")
        pad.SetLeftMargin(0.18)
        frame.GetYaxis().SetTitleOffset(1.35 * frame.GetYaxis().GetTitleOffset())
        if i_pad == 2:
            frame.GetYaxis().SetNdivisions(505)
    canvas.cd(1).SetLogy()
    redraw_cms_header(canvas.cd(1))

    canvas.cd(1)
    label       = ROOT.TLatex()
    label.SetNDC()
    label.SetTextFont(42)
    label.SetTextSize(0.035)
    label.DrawLatex(0.22, 0.86, process)
    label.DrawLatex(0.22, 0.81, region)
    CMS.cmsDraw(nom,  "HISTSAME", lcolor=colors["nominal"], lwidth=2, fstyle=0, msize=0)
    CMS.cmsDraw(up,   "HISTSAME", lcolor=colors["Up"],      lwidth=2, fstyle=0, msize=0)
    CMS.cmsDraw(down, "HISTSAME", lcolor=colors["Down"],    lwidth=2, fstyle=0, msize=0)
    legend      = CMS.cmsLeg(0.58, 0.68, 0.92, 0.84, textSize=0.038)
    legend.AddEntry(nom,  "Nominal",        "l")
    legend.AddEntry(up,   f"{syst} Up",     "l")
    legend.AddEntry(down, f"{syst} Down",   "l")
    legend.Draw()
    ROOT.gPad.RedrawAxis()

    canvas.cd(2)
    line        = ROOT.TLine(xmin, 1, xmax, 1)
    CMS.cmsDrawLine(line, lcolor=ROOT.kGray+1, lstyle=ROOT.kDashed, lwidth=1)
    CMS.cmsDraw(r_up,   "HISTSAME", lcolor=colors["Up"],   lwidth=2, fstyle=0, msize=0)
    CMS.cmsDraw(r_down, "HISTSAME", lcolor=colors["Down"], lwidth=2, fstyle=0, msize=0)
    ROOT.gPad.RedrawAxis()

    canvas.SaveAs(f"{filename}.png")
    canvas.SaveAs(f"{filename}.pdf")
    canvas.Close()


############# Loop on the systematics, processes and regions of the file #############
CMS.SetExtraText("Work in progress")
CMS.SetLumi(lumi, run=None)
CMS.SetEnergy(13.6)

rootfile    = ROOT.TFile.Open(input_file)
content     = file_content(rootfile)
if not content:
    raise SystemExit(f"No nominal/Up/Down histograms to plot in {input_file}" + (" for the given --processes/--systs" if only_procs or only_systs else ""))
for process, region, syst in content:
    os.makedirs(f"{outdir}/{syst}", exist_ok=True)
    name    = f"hist_{process}_{region}"
    plot(get_hist(rootfile, f"{name}_nominal"), get_hist(rootfile, f"{name}_{syst}Up"), get_hist(rootfile, f"{name}_{syst}Down"),
         process, region, syst, f"{outdir}/{syst}/{process}_{region}")
rootfile.Close()

systs       = sorted({c[2] for c in content})
print(f"{len(content)} plots (png + pdf) of {len(systs)} systematics ({', '.join(systs)}), "
      f"{len({c[0] for c in content})} processes, {len({c[1] for c in content})} regions, era {era}")
print(f"Plots saved in {outdir}")
