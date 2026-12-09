# TprimeStats

Statistical analysis (datacards, limits, impacts, GoF, bias test) for the T' → tZ search, based on combine.

## Environment setup (once)

```bash
cmsrel CMSSW_16_0_0
cd CMSSW_16_0_0/src
cmsenv
git clone https://github.com/cms-analysis/HiggsAnalysis-CombinedLimit.git HiggsAnalysis/CombinedLimit
git -C HiggsAnalysis/CombinedLimit checkout v11.1.0
git clone https://github.com/cms-analysis/CombineHarvester.git CombineHarvester
git -C CombineHarvester checkout v4.0.0
scram b -j 8
# cmsstyle (used by the plotting scripts) goes into the release's virtual env
scram-venv
cmsenv
PYTHONNOUSERSITE=1 python3 -m pip install cmsstyle
```

Documentation:
- combine v11 --> https://cms-analysis.github.io/HiggsAnalysis-CombinedLimit/latest/#within-cmssw-recommended-for-cms-users
- combine harvester --> https://cms-analysis.github.io/CombineHarvester/

To check the installed versions: `git -C HiggsAnalysis/CombinedLimit describe --tags` (same for `CombineHarvester`).

## Environment in every session: `tprime-limit.sh`

Create `~/tprime-limit.sh`:

```bash
#!/bin/bash
cd ~/CMSSW_16_0_0/src
cmsenv
# Keep user packages (notably NumPy 2.x) from overriding CMSSW dependencies.
# cmsstyle is installed in this release's scram-venv.
export PYTHONNOUSERSITE=1
cd ~/TprimeStats
```

and load it with:

```bash
source ~/tprime-limit.sh
```

Use `source`, not `bash` or `./`: otherwise the `cmsenv` environment is lost when the script ends.

## Configuration

Everything is driven by `settings.json`: input plots folder and output datacard folder per era (`plots-folder`, `dc-folder`), `processes` (backgrounds and signals), `samples`, `categories` and `systematics`.

Binning of the fit variable: `rebinning` = bin edges for all the categories (empty = production binning); `rebinning_regions` = `{category: edges}`, optional, replaces `rebinning` for the listed categories (e.g. a coarser high-MT binning only in the Resolved SRs). The edges must be edges of the production histograms.

Website: `website` = `{"local", "www", "url"}`, the plots of a folder under `local` are copied to the same path under `www` (step `w`, `publishWebsite.py`) and seen at `url` + that path.

`settings.json` is the reference configuration: change and commit it only for changes meant as the new default. For the day-to-day runs use a personal copy (git-ignored), `cp settings.json settings_<user>.json`, and pass it with `-j settings_<user>.json`; the snapshot of each run is saved anyway in its `dc-folder`. In the personal copy set your own paths in `dc-folder` and `website` (`local`, `www`, `url`: your EOS `stats` folder, your EOS `www` folder registered as a CERN website, and its URL), otherwise nothing is published (a folder outside `website.local` is refused).

Luminosity:
- integrated luminosity per era (`lumi_dict`): [PdmVRun3Analysis](https://twiki.cern.ch/twiki/bin/viewauth/CMS/PdmVRun3Analysis)
- luminosity uncertainty (`systematics.lumi`, `lumi-combinations`): [LumiRecommendationsRun3](https://twiki.cern.ch/twiki/bin/view/CMS/LumiRecommendationsRun3)

## Full analysis

```bash
python3 perform-statistical-analysis.py -e 2023 -m csmdlp
```

- `-m <letters>`: steps to run (c=collect, s=symmetrize JES/JER, m=fix zero-content bins, d=datacards, l=limits, p=Brazil plot, i=impacts, g=GoF, b=bias, f=prefit/postfit plots, y=systematics plots, w=website), default `csmdlpbig` (no `f`, `y`, `w`: add them when needed, e.g. `-m csmdlpigbfyw --testMasses 1000,2000`). `s` and `m` add `symmetrized`/`zerosFixed` to the suffix, so keep them also when rerunning without collecting (e.g. `-m smdlp`)
- `-s <suffix>`: label the whole run (e.g. `histo2023_<suffix>.root`, `TprimeToTZ_<mass>_<suffix>/`)
- `-u`: unblind (use data instead of the background sum)
- `--testMasses <masses>`: comma-separated masses in GeV (e.g. `1000`) for impacts, GoF, bias and prefit/postfit; default all masses
- `--prepostfitToys <n>`: samplings for the band of the prefit/postfit plots (`f`), default 200 (e.g. 20 for quick tests)
- `-v <variant>`: extra label for a datacard-level variation (`TprimeToTZ_<mass>_<suffix>_<variant>/`)
- `--dryrun`: only write `commands_<suffix>.sh`, without running it

The zero fix (`m`) sets the MC bins below 1e-8 (zero or negative, e.g. from negative weights) to 1e-6. Real data are never changed; in the blinded categories (without the real-data flag and without `-u`) the pseudo-data are rebuilt as the sum of the fixed backgrounds, so that they are exactly the background model of the datacards (the pseudo-data of `CollectHistos.py` are the sum of the raw backgrounds, lower than the model in the bins where a background is negative, so Data/MC was not 1 in those bins of the prefit plots).

A copy of the settings and the list of executed commands (`settings_<suffix>.json`, `commands_<suffix>.sh`) is saved in the `dc-folder`, together with the limits (`Limits_<era>_<suffix>.json`).

The impacts (`i`) are done on the Asimov dataset twice, background only and with r = median expected limit of that mass (`-t -1 --expectSignal 0/<r exp.>`, read from the `out.log` of the limits), in `TprimeToTZ_<mass>_<suffix>/impacts_r0/` and `impacts_rexpected/`. With `-u`, or when a category has the real-data flag, the impacts are done once on `data_obs` (`impacts_data/`) and the GoF uses toys generated after the fit to the data (`--postfitToys`).

The prefit/postfit plots (`f`, ~35 min per mass) come from a background-only `FitDiagnostics` fit (`--robustHesse 1`, otherwise combine often drops the uncertainties of the postfit shapes), in `TprimeToTZ_<mass>_<suffix>/prepostfit/prefit/` and `postfit/`: one png+pdf per bin of the datacard (stack of the backgrounds, background uncertainty, data or pseudo-data, prefit signal, Data/MC ratio).

The systematics plots (`y`, `plotSystematics.py`) are made from the histo file used by the datacards (`histo<era>_<suffix>.root`, after `s` and `m`), in `<dc-folder>/systematics-plots/<syst>/<process>_<region>.png` and `.pdf`: nominal (black), Up (blue) and Down (red) of every shape systematic, for every MC process (backgrounds and signals) that has it and every region, with the Up/Nom and Down/Nom ratio. Everything (regions, processes, systematics) is read from the file. Several histo files in the same folder write to the same `systematics-plots/`: the last run wins.

The website step (`w`) runs last and copies all the png/pdf of the `dc-folder` (all subfolders) to the website, same paths (see `website` in [Configuration](#configuration)); a pdf without png (impacts) gets one png per page. For combined eras it also publishes the `systematics-plots/` of each era (in that era's `dc-folder`) when `y` is in the mode.

If a step fails (e.g. the impacts), the next steps are still run, but the script exits with an error at the end.

## Combining eras

```bash
python3 perform-statistical-analysis.py -e 2023+2024 -s <suffix> -m csmdlp
```

- The histogram steps (c, s, m) are run for each era, in that era's `dc-folder`.
- One datacard per era is written in `<dc-folder of 2023+2024>/TprimeToTZ_<mass>_<suffix>/<era>/`, and the two are merged with `combineCards.py` into `TprimeToTZ_<mass>.txt` (bins prefixed `y<era>_`).
- Systematics with `"correlated": false` in the settings (JES, JER) get one nuisance per era (`jesTotal_2023`, `jesTotal_2024`, ...); all the others stay correlated.
- The luminosity uncertainty follows the correlation scheme of LumiRecommendationsRun3 for the combined years (`lumi-combinations` in the settings): 2022EE counts as 2022 and 2023postBPix as 2023.
- `commands_<suffix>.sh` in the combination `dc-folder` contains all the steps of all eras, to reproduce the result from scratch.

## Running on HTCondor

Long runs survive the logout from lxplus only on batch. One job per settings file; the eras run in sequence inside the job, each one with all its steps. The options `-m`, `-s`, `-u`, `-v`, `--testMasses`, `--verbose` go to `perform-statistical-analysis.py`, only when given (otherwise its defaults are used); any other option is an error:

```bash
python3 condor_submitter.py -j settings.json -e 2024 -m csmdlpig --testMasses 1000          # one job: one settings file, one era
python3 condor_submitter.py -j settings.json -e 2023 2024 2023+2024 -m csmdlpig --testMasses 1000,2000   # one job, the three eras in sequence; impacts/gof/bias at 1 and 2 TeV
python3 condor_submitter.py -j settingsA.json settingsB.json -e 2023+2024 2023 2024 -m csmdlpig --testMasses 1000   # two jobs, three eras each
python3 condor_submitter.py --status                 # all jobs in condor/, or give the job folders
python3 condor_submitter.py --resubmit condor/<launchtime>_*   # failed/removed jobs among these, only the eras not DONE
```

- `--flavour` (default `tomorrow` = 1 day), `--cpus` (default 8), `--cmssw` (default `~/CMSSW_16_0_0/src`), `--dryrun` (write the job files, or show what would be resubmitted, without submitting)
- job files and logs in `condor/<launchtime>_<settings>/`, with a copy of the settings (the batch nodes don't see local `/tmp`) and `job.json` (eras and options, used by `--status` and `--resubmit`)
- the job state comes from `condor_q` (JobTag = name of the job folder): a job out of the queue with eras not DONE (failed, removed or lost) is resubmitted by `--resubmit`; held jobs are not
- a failed era doesn't stop the next ones: each era leaves `DONE_<era>` or `FAILED_<era>` in the job folder, and the job exits with an error if any era failed

## Single steps

```bash
python3 CollectHistos.py -e 2023 --addSyst                      # collect histograms -> histo2023.root
python3 symmetrizeHistos.py -i <dc-folder>/histo2023.root -s jesTotal,jer   # symmetrize JES/JER
python3 makePositiveHistos.py -i <dc-folder>/histo2023_symmetrized.root -j settings.json   # fix zero-content bins, pseudo-data = sum of the fixed backgrounds (-u: real data everywhere)
python3 CreateDatacards.py -e 2023 --addSyst --addMCStat        # write datacards
python3 RunLimits.py -e 2023                                    # limits, 8 masses in parallel (--jobs) -> Limits_2023.json
python3 BrazilPlot.py -e 2023                                   # limits (Brazil plot)
python3 signal-efficiency.py -e 2024 -i <dc-folder>              # signal acceptance x efficiency vs m_T, one plot per top category with the regions of the "plots" dictionary in the script, reads <dc-folder>/histo<era>.root and saves the plots in <dc-folder>/signal-efficiency/
python3 CompareLimits.py -i <dc-folder A>/Limits_2024_<suffix>.json <dc-folder B>/Limits_2024_<suffix>.json -l "A" "B" -o CompareLimits   # median expected limits of several runs vs Full Run 2 expected and theory; --bands: also the edges of the +-1 sigma (dashed) and +-2 sigma (dotted) bands, in the colour of each input; --ratio: lower pad with the ratio to the first input
python3 doImpacts.py -e 2023 -m 1000 --outdir impacts_rexpected --expectSignal expected   # impacts on Asimov (-t -1), --expectSignal 0, 1, ... or expected (median expected limit)
python3 doGoodnessOfFit.py -e 2023 -m 1000 -t 500               # goodness of fit (+ plot); --postfitToys on real data (toys generated after a fit to the data)
python3 doBiasTest.py -e 2023 -m 1000 -t 500                    # bias test (--robustFit 1), injected r x toy chunks in parallel (--jobs 8, --split 5)
python3 doPrePostFit.py -e 2024 -m 1000                          # prefit/postfit plots: b-only FitDiagnostics in TprimeToTZ_1000/prepostfit/ + plotPrePostFit.py; -u on real data; band from -t 200 samplings split in --jobs 8 fits in parallel (8 CPUs), merged
python3 plotSystematics.py -i <dc-folder>/histo2024_symmetrized_zerosFixed.root   # nominal/Up/Down of every systematic, process and region -> <dc-folder>/systematics-plots/<syst>/<process>_<region>.png/.pdf; era from the file name (or -e), lumi from -j (default the settings.json of the repo); --processes TT,QCD and --systs jesTotal,jer to plot only some
python3 publishWebsite.py -i <folder> -j settings.json           # png/pdf of <folder> (any folder under website.local: a production, one mass, the CompareLimits plots, <dc-folder>/systematics-plots) on the website
```

To redo only the prefit/postfit plots: `python3 plotPrePostFit.py -i <dc-folder>/TprimeToTZ_1000/prepostfit/fitDiagnostics_prepostfit.root -d <dc-folder>/TprimeToTZ_1000/TprimeToTZ_1000.txt -e 2024 -j settings.json` (`--fit s` for the s+b postfit, if the fit was run without `--skipSBFit`; legend "Data" with `-u` or for the categories with the real-data flag, "Pseudo-data" otherwise).

To redo only the GoF plot: `python3 plotGoodnessOfFit.py -i <dc-folder>/TprimeToTZ_1000/gof/gof.json -e 2023 -m 1000`.
