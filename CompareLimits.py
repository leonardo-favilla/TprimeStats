import ROOT
import cmsstyle as CMS
from array import array
from samples import *
import argparse
import glob
import json
import os
from utils import unpackLabel, getLumi, run2_limits, theory_width5
ROOT.gROOT.SetBatch()

usage = "python3 CompareLimits.py -i <dc-folder A>/Limits_2024_<suffix>.json <dc-folder B>/Limits_2024_<suffix>.json [-l labelA labelB] [-o CompareLimits]"
parser = argparse.ArgumentParser(description="Compare the expected limits (median) of several runs, together with the Full Run 2 expected limit and the theory cross section", usage=usage)
parser.add_argument('-i', '--inputs',       type=str,   nargs='+',  required=True,          help='Limits_<era>_<suffix>.json files written by RunLimits.py')
parser.add_argument('-l', '--labels',       type=str,   nargs='+',  default=[],             help='Legend labels, one per input (default: name of the folder of each json)')
parser.add_argument('-o', '--output',       type=str,               default='CompareLimits',help='Output file name without extension (.png and .pdf are written)')
parser.add_argument('--ymin',               type=float,             default=1e-3,           help='Minimum of the y axis [pb]')
parser.add_argument('--ymax',               type=float,             default=None,           help='Maximum of the y axis [pb] (default: 50 x the largest value)')
parser.add_argument('--rectangular',        action='store_true',                            help='Rectangular canvas instead of the square one')
parser.add_argument('--ratio',              action='store_true',                            help='Lower pad with the ratio of each input to the first one (same masses only)')
parser.add_argument('--bands',              action='store_true',                            help='Also the edges of the expected +-1 sigma (dashed) and +-2 sigma (dotted) bands of every input, in its colour')
parser.add_argument('--ratioTitle',         type=str,               default='Ratio to ref.',help='y title of the ratio pad (the first input is the reference, "(ref.)" added to its label)')
opt = parser.parse_args()

if opt.labels and len(opt.labels) != len(opt.inputs):
    parser.error(f"{len(opt.labels)} labels for {len(opt.inputs)} inputs")

def eraFromName(path):
    # Limits_<era>_<suffix>.json, as written by RunLimits.py
    return os.path.basename(path).removeprefix("Limits_").removesuffix(".json").split("_")[0]

eras        = [eraFromName(f) for f in opt.inputs]
labels      = opt.labels or [os.path.basename(os.path.dirname(os.path.abspath(f))) + (f" ({era})" if len(set(eras)) > 1 else "") for f, era in zip(opt.inputs, eras)]
if opt.ratio:
    labels[0] += " (ref.)"
colors      = [CMS.p10.kBlue, CMS.p10.kYellow, CMS.p10.kViolet, CMS.p10.kGreen, CMS.p10.kOrange, CMS.p10.kCyan, CMS.p10.kBrown, CMS.p10.kGray, CMS.p10.kAsh]

# expected limit in pb = median r x theory cross section of each mass
# (values of the json: r quantiles 2.5%, 16%, 50%, 84%, 97.5%; with --bands also the 68% and 95% bands, in pb)
graphs, all_y, points, bands = [], [], [], []
for f, era in zip(opt.inputs, eras):
    with open(f) as file:
        limits = json.load(file)
    masses, xsec, y, q = [], [], [], []
    for signal, values in limits.items():
        mass, model = unpackLabel(signal)
        sigma       = sample_dict[f"{signal}_{era.split('+')[0]}"].sigma
        masses.append(mass)
        xsec.append(sigma)
        y.append(values[2] * sigma)
        if opt.bands:
            q.append([v * sigma for v in values])
    graphs.append(ROOT.TGraph(len(masses), array('d', masses), array('d', y)))
    if opt.bands:
        # band edges: quantiles 16%/84% (+-1 sigma) and 2.5%/97.5% (+-2 sigma)
        bands.append([ROOT.TGraph(len(masses), array('d', masses), array('d', [v[k] for v in q])) for k in (1, 3, 0, 4)])
        all_y += [v[4] for v in q]
    points.append(dict(zip(masses, y)))
    all_y += y
    print(f"{f}: era {era}, " + ", ".join(f"{m:.1f} TeV {v:.3g} pb" for m, v in zip(masses, y)))
    if len(graphs) == 1:
        th = ROOT.TGraph(len(masses), array('d', masses), array('d', xsec))   # theory curve from the first input
        x_min, x_max = min(masses), max(masses)
        all_y += xsec

exprun2 = ROOT.TGraph(len(run2_limits["mass"]), array('d', run2_limits["mass"]), array('d', run2_limits["expected"]))
all_y  += run2_limits["expected"]

# luminosity in the label only when all inputs are the same era; lumi_dict from the settings saved next to the json
lumi = ""
settings = glob.glob(f"{os.path.dirname(os.path.abspath(opt.inputs[0]))}/settings*.json")
if len(set(eras)) == 1 and settings:
    with open(settings[0]) as file:
        lumi = getLumi(json.load(file)["lumi_dict"], eras[0])

# Styling
CMS.SetExtraText("Work in progress")
iPos = 11
CMS.SetLumi(lumi, run="Run 3", round_lumi=3)
CMS.SetEnergy(13.6)
CMS.ResetAdditionalInfo()
y_str = "#sigma(pp#rightarrowTbq) #times BR(T#rightarrowtZ) [pb]"
if opt.ratio:
    # ratio of each input to the first one, at the masses they have in common
    ratios = []
    for pts in points[1:]:
        common = sorted(set(pts) & set(points[0]))
        ratios.append(ROOT.TGraph(len(common), array('d', common), array('d', [pts[m] / points[0][m] for m in common])))
    dev  = max([abs(ratios[i].GetPointY(k) - 1) for i in range(len(ratios)) for k in range(ratios[i].GetN())] + [0.01])
    rmax = 1.5 * dev
    canv = CMS.cmsDiCanvas("comparelimits", x_min-0.05, x_max+0.05, opt.ymin, opt.ymax or max(all_y)*50, 1 - rmax, 1 + rmax,
                           "T' mass [TeV]", y_str, opt.ratioTitle, square=not opt.rectangular, extraSpace=0.05, iPos=iPos)
    canv.cd(1).SetLogy()
    # cmsDiCanvas scales the lower-pad text with the pad height: the ratio y labels end up on top of the y title and the
    # lowest label of the upper pad (10^-3) is cut by the lower pad -> smaller labels/titles, fewer divisions, lowest upper label hidden
    frame = lambda pad: [o for o in pad.GetListOfPrimitives() if o.InheritsFrom("TH1")][0]
    hup, hdw = frame(canv.cd(1)), frame(canv.cd(2))
    hup.GetYaxis().SetLabelSize(hup.GetYaxis().GetLabelSize() * 0.85)
    hup.GetYaxis().ChangeLabel(1, -1, 0)
    hdw.GetYaxis().SetLabelSize(hdw.GetYaxis().GetLabelSize() * 0.65)
    hdw.GetYaxis().SetTitleSize(hdw.GetYaxis().GetTitleSize() * 0.75)
    hdw.GetYaxis().SetTitleOffset(hdw.GetYaxis().GetTitleOffset() * 1.25)
    hdw.GetYaxis().SetNdivisions(504)
    hdw.GetXaxis().SetLabelSize(hdw.GetXaxis().GetLabelSize() * 0.8)
    hdw.GetXaxis().SetTitleSize(hdw.GetXaxis().GetTitleSize() * 0.85)
    canv.cd(1)
else:
    canv = CMS.cmsCanvas("comparelimits", x_min-0.05, x_max+0.05, opt.ymin, opt.ymax or max(all_y)*50, "T' mass [TeV]", y_str, square=not opt.rectangular, extraSpace=0.05, iPos=iPos)
    canv.SetLogy()
    if opt.rectangular:
        CMS.GetCmsCanvasHist(canv).GetYaxis().SetTitleOffset(1.15)   # the y title overlaps the 10^n labels otherwise

leg = CMS.cmsLeg(0.50, 0.89 - 0.037*(len(graphs)+4+2*opt.bands), 0.93, 0.89, textSize=0.028)
leg.SetHeader("95% CL expected limits")
if opt.bands:
    # band edges first, so that every median line stays on top: +-1 sigma dashed, +-2 sigma dotted, no fill
    for edges, color in zip(bands, colors):
        for k, g2 in enumerate(edges):
            CMS.cmsDraw(g2, "L", lcolor=color, lwidth=1, lstyle=ROOT.kDashed if k < 2 else ROOT.kDotted)
for g, label, color in zip(graphs, labels, colors):
    CMS.cmsDraw(g, "LP", marker=20, msize=0.8, mcolor=color, lcolor=color, lwidth=2)
    leg.AddEntry(g, label, "LP")
CMS.cmsDraw(exprun2, "L", lcolor=ROOT.kBlack, lwidth=2, lstyle=ROOT.kDashed)
leg.AddEntry(exprun2, "Full Run 2 (137 fb^{-1})", "L")
CMS.cmsDraw(th, "L", lcolor=ROOT.TColor.GetColor("#bd1f01"), lwidth=2)
leg.AddEntry(th, "#sigma(NLO), Singlet T, #Gamma/m_{T}<0.01", "L")
thw5 = ROOT.TGraph(len(theory_width5["mass"]), array('d', theory_width5["mass"]), array('d', theory_width5["xsec"]))
CMS.cmsDraw(thw5, "L", lcolor=ROOT.kBlue+2, lwidth=2)
leg.AddEntry(thw5, "#sigma(NLO), Singlet T, #Gamma/m_{T}=0.05", "L")
if opt.bands:
    # one generic entry per band (grey), the colour is the one of each input
    leg1 = ROOT.TGraph(); leg1.SetLineColor(ROOT.kGray+2); leg1.SetLineStyle(ROOT.kDashed); leg1.SetLineWidth(1)
    leg2 = ROOT.TGraph(); leg2.SetLineColor(ROOT.kGray+2); leg2.SetLineStyle(ROOT.kDotted); leg2.SetLineWidth(1)
    leg.AddEntry(leg1, "68% expected", "L")
    leg.AddEntry(leg2, "95% expected", "L")

if opt.ratio:
    canv.cd(2)
    one = ROOT.TLine(x_min-0.05, 1, x_max+0.05, 1)
    one.SetLineStyle(ROOT.kDashed)
    one.Draw()
    # the reference too (flat at 1, its colour), to show which curve the others are divided by
    ref = ROOT.TGraph(len(points[0]), array('d', sorted(points[0])), array('d', [1.0] * len(points[0])))
    for g, color in zip([ref] + ratios, colors):
        CMS.cmsDraw(g, "LP", marker=20, msize=0.8, mcolor=color, lcolor=color, lwidth=2)
    canv.cd(1)
else:
    CMS.CMS_lumi(canv, iPos)   # cmsDiCanvas draws it in the upper pad
CMS.SaveCanvas(canv, f"{opt.output}.png", False)
CMS.SaveCanvas(canv, f"{opt.output}.pdf")
