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

# Pre-fit and post-fit plots of every bin of a datacard: stack of the backgrounds, total background uncertainty, data and Data/MC ratio
# Prefit and postfit are two plots with the same look, from shapes_prefit and shapes_fit_b (or shapes_fit_s) of the fitDiagnostics file
# Adapted from plot_TopSF_stacks.py of TprimeAnalysis (postselection_prefitTopSF)
# The fitDiagnostics file must be made with --saveShapes --saveWithUncertainties (and --robustHesse 1, otherwise the
# covariance is often not accurate and combine skips the uncertainties): doPrePostFit.py runs the fit and this script

parser = argparse.ArgumentParser(description="Prefit and postfit plots from a fitDiagnostics file")
parser.add_argument("-i", "--input",        dest="input",       required=True,                  help="fitDiagnostics file (--saveShapes --saveWithUncertainties)")
parser.add_argument("-d", "--datacard",     dest="datacard",    required=True,                  help="Datacard (.txt) used for the fit, for the binning of the fit variable")
parser.add_argument("-e", "--era",          dest="era",         default="2024",                 help="Era, e.g. 2024 or 2023+2024 (luminosity of the header)")
parser.add_argument("-j", "--jsonInput",    dest="jsonInput",   default="settings.json",        help="Settings JSON file")
parser.add_argument("--fit",                dest="fit",         default="b", choices=["b", "s"], help="Postfit shapes of the background-only (b, default) or signal+background (s) fit")
parser.add_argument("-u", "--unblind",      dest="unblind",     action="store_true",            help="Fit to real data in all the bins (legend \"Data\"); otherwise only the categories with the real-data flag in the settings")
parser.add_argument("-o", "--outdir",       dest="outdir",      default=None,                   help="Output folder, plots in its prefit/ and postfit/ (default: folder of the fitDiagnostics file)")
args = parser.parse_args()

with open(args.jsonInput) as file:
    jsonInput   = json.load(file)
lumi            = getLumi(jsonInput["lumi_dict"], args.era)
outdir          = args.outdir if args.outdir else os.path.dirname(os.path.abspath(args.input))
for sub in ["prefit", "postfit"]:
    os.makedirs(f"{outdir}/{sub}", exist_ok=True)
real_data       = {cat for cat, useRealData in jsonInput["categories"] if useRealData}  # categories fitted to real data also when blinded

backgrounds     = {                                                         # colors, labels and order (from the bottom of the stack) of the analysis framework stacks (produce_stacks.py)
                    "TT":       {"color": ROOT.TColor.GetColor("#e42536"),  "label": "t#bar{t}"},
                    "TW":       {"color": ROOT.TColor.GetColor("#ffcc00"),  "label": "tW"},
                    "QCD":      {"color": ROOT.TColor.GetColor("#bebdb8"),  "label": "QCD"},
                    "ZJets":    {"color": ROOT.TColor.GetColor("#86c8dd"),  "label": "Z (#nu#nu) + Jets"},
                    "WJets":    {"color": ROOT.TColor.GetColor("#caeba5"),  "label": "W (#it{l}#nu) + Jets"},
                    }
band_color      = ROOT.TColor.GetColor("#333333")                           # uncertainty band and signal line as in the framework stacks
signal_color    = ROOT.kGreen+1
xtitles         = {"MT_T": "M_{T}^{T'} [GeV]"}
xtitle          = xtitles.get(jsonInput.get("variable", ""), jsonInput.get("variable", ""))
fit_dirs        = {"b": "shapes_fit_b", "s": "shapes_fit_s"}
fit_labels      = {"b": "Postfit (B-only)", "s": "Postfit (S+B)"}


############# Inputs #############
def detached_clone(hist, name):
    """clone not attached to the current directory: otherwise it is deleted when the open ROOT file is closed"""
    clone = hist.Clone(name)
    clone.SetDirectory(0)
    return clone


def datacard_binnings(datacard):
    """{bin: data_obs histogram of the shapes file} from the shapes lines of the datacard (also combineCards cards)"""
    folder  = os.path.dirname(os.path.abspath(datacard))
    shapes  = {}                                                            # {(process, bin): (file, pattern)}
    with open(datacard) as card:
        for line in card:
            words = line.split()
            if len(words) >= 5 and words[0] == "shapes":
                shapes[(words[1], words[2])] = (words[3], words[4])
    bins    = []
    with open(datacard) as card:
        for line in card:
            words = line.split()
            if words and words[0] == "bin" and len(words) > 1:
                bins = words[1:]                                            # first "bin" line: the list of the bins (observation)
                break
    binnings = {}
    for b in bins:
        for key in [("data_obs", b), ("*", b), ("data_obs", "*"), ("*", "*")]:
            if key in shapes:
                file_name, pattern = shapes[key]
                break
        rootfile    = ROOT.TFile.Open(os.path.join(folder, file_name))
        hist_name   = pattern.replace("$CHANNEL", b).replace("$PROCESS", "data_obs")
        binnings[b] = detached_clone(rootfile.Get(hist_name), f"binning_{b}")
        rootfile.Close()
    return binnings


def data_graph_from_fitdiag(fit_graph, binning):
    """data of fitDiagnostics (TGraphAsymmErrors with unit-width bins), moved to the bin centers of the datacard histograms"""
    graph = ROOT.TGraphAsymmErrors()
    for i in range(fit_graph.GetN()):
        graph.SetPoint(i, binning.GetBinCenter(i+1), fit_graph.GetPointY(i))
        graph.SetPointError(i, 0., 0., fit_graph.GetErrorYlow(i), fit_graph.GetErrorYhigh(i))
    return graph


def hist_with_binning(fit_hist, binning, name):
    """fitDiagnostics shapes have unit-width bins: same contents and errors with the binning of the datacard histograms"""
    hist = detached_clone(binning, name)
    hist.Reset()
    for i in range(1, binning.GetNbinsX()+1):
        hist.SetBinContent(i, fit_hist.GetBinContent(i))
        hist.SetBinError(i, fit_hist.GetBinError(i))
    return hist


def ratio_graph(data_graph, mc_hist):
    """data/MC with the data errors divided by MC; bins without data or MC are not drawn"""
    graph = ROOT.TGraphAsymmErrors()
    for i in range(data_graph.GetN()):
        data    = data_graph.GetPointY(i)
        mc      = mc_hist.GetBinContent(i+1)
        if data <= 0 or mc <= 0:
            continue
        n = graph.GetN()
        graph.SetPoint(n, data_graph.GetPointX(i), data/mc)
        graph.SetPointError(n, 0., 0., data_graph.GetErrorYlow(i)/mc, data_graph.GetErrorYhigh(i)/mc)
    return graph


def relative_band(hist):
    """band around 1 with the relative uncertainty of hist (bins with content 0: no band)"""
    band = detached_clone(hist, hist.GetName() + "_relative")
    for i in range(1, hist.GetNbinsX()+1):
        content = hist.GetBinContent(i)
        band.SetBinContent(i, 1.)
        band.SetBinError(i, hist.GetBinError(i)/content if content > 0 else 0.)
    return band


def ratio_half_width(graph, default):
    """half width of the ratio panel around 1: the default one, enlarged (up to 1) to show all the points"""
    max_deviation = max([abs(graph.GetPointY(i) - 1) for i in range(graph.GetN())], default=0.)
    return min(max(default, math.ceil(12*max_deviation)/10), 1.0)                   # 1.2 x max deviation, rounded up to 0.1


def has_errors(hist):
    """False if all the bin errors are 0 (FitDiagnostics without --saveWithUncertainties)"""
    return any(hist.GetBinError(i) > 0 for i in range(1, hist.GetNbinsX()+1))


############# Plots #############
def redraw_cms_header(pad):
    """cmsDiCanvas draws the header with its own margins: after changing the margins remove it (TLatex) and draw it again"""
    for obj in list(pad.GetListOfPrimitives()):
        if obj.InheritsFrom("TLatex"):
            pad.GetListOfPrimitives().Remove(obj)
    CMS.CMS_lumi(pad, 0)


def make_canvas(name, binning, ymin, ymax, half_width):
    """canvas with the main pad (Events, log scale) and the ratio pad (Data/MC in [1 - half_width, 1 + half_width])"""
    CMS.SetExtraText("Work in progress")
    CMS.SetLumi(lumi, run=None)
    CMS.SetEnergy(13.6)
    xmin    = binning.GetXaxis().GetXmin()
    xmax    = binning.GetXaxis().GetXmax()
    canvas  = CMS.cmsDiCanvas(name, xmin, xmax, ymin, ymax, 1 - half_width, 1 + half_width,
                              xtitle, "Events", "Data/MC", square=True, iPos=0)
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
    return canvas


def plot_stack(fitdiagfile, fit_dir, fit_label, b, binning, filename):
    """stack of the backgrounds of <fit_dir>/<b>, total background uncertainty, data, prefit signal and Data/MC ratio"""
    directory   = fitdiagfile.Get(f"{fit_dir}/{b}")
    prefit_dir  = fitdiagfile.Get(f"shapes_prefit/{b}")
    names       = [key.GetName() for key in directory.GetListOfKeys()]
    bkg         = {p: hist_with_binning(directory.Get(p), binning, f"{fit_dir}_{b}_{p}") for p in backgrounds if p in names}
    total       = hist_with_binning(directory.Get("total_background"), binning, f"{fit_dir}_{b}_total")
    signals     = [key.GetName() for key in prefit_dir.GetListOfKeys() if key.GetName().startswith("TprimeToTZ")]
    signal      = hist_with_binning(prefit_dir.Get(signals[0]), binning, f"{fit_dir}_{b}_signal") if signals else None
    data_graph  = data_graph_from_fitdiag(prefit_dir.Get("data"), binning)

    ymax        = max(total.GetMaximum(), max(data_graph.GetPointY(i) + data_graph.GetErrorYhigh(i) for i in range(data_graph.GetN())))
    half_width  = ratio_half_width(ratio_graph(data_graph, total), 0.5)
    canvas      = make_canvas(f"c_{os.path.basename(filename)}", binning, 1e-2, 1e4*ymax, half_width)

    canvas.cd(1)
    region      = ROOT.TLatex()
    region.SetNDC()
    region.SetTextFont(42)
    region.SetTextSize(0.035)
    region.DrawLatex(0.22, 0.86, f"{b}, {fit_label}")
    legend      = CMS.cmsLeg(0.55, 0.82 - 0.05*(len(bkg) + 3), 0.92, 0.82, textSize=0.038)
    category    = re.sub(r"^y[0-9]+_", "", b)                               # bins of combined cards: y<era>_<category>
    legend.AddEntry(data_graph, "Data" if args.unblind or category in real_data else "Pseudo-data", "pe")
    stack       = ROOT.THStack(f"stack_{fit_dir}_{b}", "")
    for p, hist in bkg.items():
        hist.SetFillColor(backgrounds[p]["color"])
        hist.SetLineColor(backgrounds[p]["color"])
        stack.Add(hist)
    for p in reversed(list(bkg)):                                           # legend from the top of the stack
        legend.AddEntry(bkg[p], backgrounds[p]["label"], "f")
    stack.Draw("HIST SAME")
    if has_errors(total):
        CMS.cmsDraw(total, "E2SAME", fcolor=band_color, fstyle=3004, msize=0, lwidth=0)
        legend.AddEntry(total, "Bkg. unc.", "f")
    if signal is not None:
        mass = int(re.search(r"TprimeToTZ_(\d+)", signals[0]).group(1))
        CMS.cmsDraw(signal, "HISTSAME", lcolor=signal_color, lstyle=ROOT.kDashed, lwidth=2, fstyle=0, msize=0)
        legend.AddEntry(signal, f"T ({mass/1000:.1f}TeV) #rightarrow tZ, prefit", "l")
    CMS.cmsDraw(data_graph, "PZ", marker=20, mcolor=ROOT.kBlack, lcolor=ROOT.kBlack)
    legend.Draw()
    ROOT.gPad.RedrawAxis()

    canvas.cd(2)
    band        = relative_band(total)
    if has_errors(total):
        CMS.cmsDraw(band, "E2SAME", fcolor=band_color, fstyle=3004, msize=0, lwidth=0)
    line        = ROOT.TLine(binning.GetXaxis().GetXmin(), 1, binning.GetXaxis().GetXmax(), 1)
    CMS.cmsDrawLine(line, lcolor=ROOT.kGray+1, lstyle=ROOT.kDashed, lwidth=1)
    ratio       = ratio_graph(data_graph, total)
    CMS.cmsDraw(ratio, "PZ", marker=20, mcolor=ROOT.kBlack, lcolor=ROOT.kBlack)
    ROOT.gPad.RedrawAxis()

    canvas.SaveAs(f"{filename}.png")
    canvas.SaveAs(f"{filename}.pdf")
    canvas.Close()


############# Loop on the bins of the datacard #############
binnings    = datacard_binnings(args.datacard)
fitdiagfile = ROOT.TFile.Open(args.input)
fit_dir     = fit_dirs[args.fit]
if not fitdiagfile.Get(fit_dir):
    raise RuntimeError(f"{fit_dir} not found in {args.input}: run FitDiagnostics with --saveShapes (and a converged {args.fit} fit)")
for b, binning in binnings.items():
    plot_stack(fitdiagfile, "shapes_prefit", "Prefit", b, binning, f"{outdir}/prefit/prefit_{b}")
    plot_stack(fitdiagfile, fit_dir, fit_labels[args.fit], b, binning, f"{outdir}/postfit/postfit_{args.fit}_{b}")
fitdiagfile.Close()
print(f"Plots saved in {outdir}/prefit and {outdir}/postfit")
