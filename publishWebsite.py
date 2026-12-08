import argparse
import json
import os
import shutil
import subprocess

# Copy of all the plots (png and pdf) of a folder to the website, with the same subfolders:
# <website.local>/<path> -> <website.www>/<path> (key "website" of the settings), seen at <website.url>/<path>
# pdf without a png next to it (e.g. impacts.pdf): the png is made on the website with pdftoppm (one png per page)
# Files already on the website and not older than the local ones are not copied again

parser = argparse.ArgumentParser(description="Publish the png and pdf plots of a folder on the website")
parser.add_argument("-i", "--input",        dest="input",       required=True,              help="Folder to publish (e.g. the dc-folder of a production), with all its subfolders")
parser.add_argument("-j", "--jsonInput",    dest="jsonInput",   default="settings.json",    help="Settings JSON file (key \"website\": {\"local\": ..., \"www\": ..., \"url\": ...})")
args = parser.parse_args()

with open(args.jsonInput) as file:
    website     = json.load(file).get("website")
if not website:
    raise SystemExit(f"No \"website\" key in {args.jsonInput} (e.g. a settings snapshot older than publishWebsite.py): use a current settings file")
local_root      = os.path.abspath(website["local"])
www_root        = os.path.abspath(website["www"])
input_dir       = os.path.abspath(args.input)
if os.path.commonpath([input_dir, local_root]) != local_root:
    raise SystemExit(f"{input_dir} is not inside {local_root} (website.local of {args.jsonInput}): nothing published")
www_dir         = www_root + input_dir[len(local_root):]


def is_new(src, dst):
    """True if dst does not exist or is older than src"""
    return not os.path.exists(dst) or os.path.getmtime(dst) < os.path.getmtime(src)


# pdftoppm (poppler-utils) is on lxplus but not on the condor nodes: there the pdf are copied without png, made at the next
# publication from lxplus (name-1.png missing -> converted), instead of stopping the copy of all the other plots
pdftoppm    = shutil.which("pdftoppm")
copied, converted, not_converted = 0, 0, []
for folder, _, files in os.walk(input_dir):
    web_folder  = www_dir + folder[len(input_dir):]
    plots       = [f for f in files if f.endswith((".png", ".pdf"))]
    if not plots:
        continue
    os.makedirs(web_folder, exist_ok=True)
    for f in plots:
        src     = f"{folder}/{f}"
        dst     = f"{web_folder}/{f}"
        if is_new(src, dst):
            shutil.copy2(src, dst)
            copied += 1
        name    = f[:-len(".pdf")]
        if f.endswith(".pdf") and f"{name}.png" not in files:
            # one png per page, name-1.png, name-2.png, ... (pdftoppm numbering): remade when the pdf is newer than name-1.png
            if is_new(src, f"{web_folder}/{name}-1.png"):
                if not pdftoppm:
                    not_converted.append(src)
                    continue
                subprocess.run(["pdftoppm", "-png", "-r", "150", "-cropbox", src, f"{web_folder}/{name}"], check=True)
                converted += 1

print(f"Copied {copied} plots, made png of {converted} pdf, in {www_dir}")
if not_converted:
    print(f"WARNING: pdftoppm not found (e.g. on a condor node), no png made for {len(not_converted)} pdf: run publishWebsite.py again from lxplus to make them")
    for src in not_converted:
        print(f"  {src}")
print(f"Website: {website['url'].rstrip('/')}{input_dir[len(local_root):]}/")
