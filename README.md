# Sch2PNG for Cadence Virtuoso

Export schematics as clean, cropped PNGs from the Virtuoso menu, keeping the original SVG. Choose whether to include transistor W/L, instance numbers (`M0`, `I3`) and cell/model names (`nmos4`), and give the output a custom filename.

## Load the SKILL extension into Cadence

1. On the Linux machine running Virtuoso, open a terminal in this repository and install the renderer with Python 3.11 or newer:

   ```bash
   python3 -m pip install --user -r requirements.txt
   mkdir -p "$HOME/.cadence/skill/Sch2PNG"
   cp Sch2PNG.il Sch2PNG.py "$HOME/.cadence/skill/Sch2PNG/"
   ```

2. Paste this into the Virtuoso **CIW** (Command Interpreter Window):

   ```lisp
   load(strcat(getShellEnvVar("HOME") "/.cadence/skill/Sch2PNG/Sch2PNG.il"))
   ```

3. Open a new schematic tab. Choose **Sch2PNG → Settings…** for label options and the output filename, then **Export PNG**.

For automatic loading, add the same `load(...)` line near the end of the active `.cdsinit`, after site/PDK setup, and restart Virtuoso. Keep both scripts together. If using a virtual environment, omit `--user` and select its Python executable in Settings. Install DejaVu Sans or select a font file there if needed.

## Output and options

Automatic exports go to `assets/cadence-export/<library>/<cell>/<view>.svg` and `.png` under the Virtuoso working directory. A custom **Output filename** saves that basename directly in the selected output folder. Repeated exports to the same path replace the previous files.

W/L is enabled by default; instance number and name labels are optional. Label options affect the PNG and Python's cleaned SVG output. **Export SVG Only** preserves Cadence's original visible drawing. Hidden instance labels must first be made visible in Virtuoso.

- [Full user guide](docs/README.md): folders, filenames, settings, CLI and troubleshooting.
- [Code guide](docs/code-guide.md): architecture, fixes and validation.
- [Sch2PNG.il](Sch2PNG.il): Virtuoso UI and background export jobs.
- [Sch2PNG.py](Sch2PNG.py): SVG cleanup, labels, cropping and rendering.

To process an existing raw Cadence SVG or run the regression tests:

```bash
python3 Sch2PNG.py input.svg --png output.png
python3 -m unittest discover -s tests -v
```
