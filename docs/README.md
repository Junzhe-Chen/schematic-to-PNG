# Sch2PNG user guide

[Quick installation and examples](../README.md)

Open a schematic, choose **Sch2PNG → Settings…**, adjust the options and click **OK**. Choose **Sch2PNG → Export PNG** to export. The completion dialog reports the result; the CIW contains the detailed log.

## Install and update

On the Linux machine running Virtuoso, use **Python 3.11+** and run from the repository:

```bash
python3 -m pip install --user -r requirements.txt
mkdir -p "$HOME/.cadence/skill/Sch2PNG"
cp Sch2PNG.il Sch2PNG.py "$HOME/.cadence/skill/Sch2PNG/"
python3 -c 'import sys, resvg_py, PIL; print(sys.executable)'
```

With a virtual environment, activate it first and omit `--user`. If Virtuoso uses a different Python, enter the executable printed above in **Settings… → Python executable**. Install DejaVu Sans, place `DejaVuSans.ttf` beside the Python file, or select a font in Settings.

Load the extension in the Virtuoso CIW:

```lisp
load(strcat(getShellEnvVar("HOME") "/.cadence/skill/Sch2PNG/Sch2PNG.il"))
```

Open a new schematic tab to get the menu. For automatic loading, add this line to the active `.cdsinit` after site/PDK setup. Keep the two scripts together. To update, copy both scripts again and restart Virtuoso. Reloading retains existing session preferences, including colours; a fresh session starts with the defaults unless `.cdsinit` overrides them.

## Settings

| Setting | Purpose | Default |
| --- | --- | --- |
| **Include W/L** | Show numeric MOS width over length. | On |
| **Show W/L units (auto nm/um)** | Append units to each W/L value, using nm below 1 µm and µm otherwise. | Off |
| **Show component values (R/C)** | Keep visible resistance and capacitance values. | Off |
| **Include finger count (nf)** | Show visible finger counts as `nf=<count>`. | Off |
| **Include total multiplier (m)** | Show `totalM`, or a standalone multiplier, as `m=<total>`. | Off |
| **Include instance number (M0/I3)** | Keep visible instance identifiers. | Off |
| **Include instance name (cell/model)** | Keep visible cell/model names. | Off |
| **Hide MOSFET body connections** | Hide recognized body leads, attached branches and labels. | Off |
| **Ignore disabled instances and attached wires** | Remove ignored instances and unused wiring from the export. | Off |
| **Show ports on the node** | Add I/O symbols at available wire endpoints on matching I/O nets. | Off |
| **Ignore power port** | Skip new symbols for names containing `vdd` or `vss`, ignoring case. | On |
| **Output filename** | Custom basename; blank uses `library-cell-view`. | Blank |
| **PNG width** | Width in pixels; height preserves the aspect ratio. | 4,400 |
| **Padding** | Margin in SVG units. | 32 |
| **Line width** | Stroke width in SVG units, with rounded ends and corners. | 3.5 |
| **Text scale (25–400%)** | Resize labels without scaling circuit geometry. | 100% |
| **W/L, nf, m, R/C colour** | W/L text and fraction bars, `nf=`, `m=` and component values. | Blue `#0072B2` |
| **Bold annotations (W/L, nf, m, R/C)** | Use heavier annotation text. | Off |
| **White W/L background** | Add a small translucent white fraction backdrop. | On |
| **Optimize annotation placement** | Move W/L, nf and m annotations locally to reduce overlaps. | On |
| **Transparent export background** | Export PNG/cleaned SVG with a transparent canvas. | Off |
| **I/O port colour** | Top-level I/O arrows. | Vermilion `#D55E00` |
| **I/O name colour** | Top-level I/O names, independent of arrow colour. | Charcoal `#222222` |
| **Instance port colour** | Instance pin markers and labels. | Charcoal `#222222` |
| **Font file** | Explicit font path; blank selects one automatically. | Blank |

The defaults use blue annotations, vermilion I/O arrows and dark labels for a restrained, colourblind-friendly drawing on white. All four colours remain independently configurable. For a transparent export, use a light destination background and clear **White W/L background** if white patches are unwanted.

W/L, `nf=` and `m=` stay upright when devices are rotated or mirrored. Counts do not change W/L: `totalM` takes precedence over a nearby local multiplier, while simulator-only `simM` and fin-count `nfin` are omitted. Annotation placement keeps labels near their devices, but dense layouts can still contain overlaps. Reduce **Text scale** if needed.

**Show W/L units (auto nm/um)** labels width and length independently: `1.2 µm` over `800 nm`, for example. Values strictly below 1 µm use nanometres; exactly 1 µm stays `1 µm`. With this option off, both numbers remain in micrometres without suffixes. It applies only when **Include W/L** is on and does not change `nf=` or `m=`.

**Show component values (R/C)** retains visible parameter labels named `r`, `res`, `resistance`, `c`, `cap` or `capacitance` (case-insensitive), such as `r=200K` and `c=4p`. Values and expressions stay as exported, at their original positions and orientations. They use the annotation colour, bold and text-scale settings; W/L units do not affect them.

Labels must already be visible in Virtuoso. The instance options match database identifiers and cell/model values to visible annotation text; custom PDK formats may need adaptation. Unsupported W/L expressions or ambiguous pairs report an error; disable **Include W/L** to export without fractions.

**Hide MOSFET body connections** preserves gate, drain, source and source-direction arrows. Body branches stop at shared connections. Unsupported or ambiguous custom MOS symbols are left intact; capacitor pins and unrelated supply labels remain.

**Show ports on the node** uses exact net-name matches to existing top-level I/O ports. It attaches additional symbols at free wire endpoints, using **I/O port colour** for symbols and **I/O name colour** for names. Existing top-level ports stay in place; component pins, endpoints already occupied by ports and ambiguous matches are skipped. **Ignore power port** only prevents new symbols on names containing `vdd` or `vss` in any letter case, such as `AVDD` or `Vss_core`; existing power labels and symbols remain. Clear it to include those nets.

Drawing options affect the PNG and Python's cleaned SVG. **Export SVG Only** saves the original Cadence drawing and needs no Python dependencies. Neither operation edits the original schematic.

## Ignore disabled instances

Enable **Ignore disabled instances and attached wires** for instances marked `nlAction="ignore"` by Cadence's Ignore Instances action. The extension filters a temporary copy, so the source library must be writable. Export again after changing this option: an existing SVG cannot identify disabled devices by itself.

The export removes ignored devices, unused branches ending at shared junctions, isolated wire islands and obsolete connection dots. A direct branch from an ignored device to a surviving component pin is retained. Named supply stubs attached to surviving pins and connections between remaining components stay intact; a disconnected stub is removed even if its net name is used elsewhere.

Python performs the final wire/dot cleanup in the PNG and cleaned SVG; **Export SVG Only** retains the Cadence snapshot. Filtering does not interpret text headings, ADE-only exclusions or simulator-specific `nlIgnore` rules.

## Output files and folders

By default, exports go to `assets/cadence-export/` under the current Virtuoso working directory. `Sch2PNGGetOutputDir()` prints the resolved root in the CIW.

With **Output filename** blank, `analog_lib/current_gen/schematic` produces `analog_lib-current_gen-schematic.svg` and `analog_lib-current_gen-schematic.png` directly in that folder. A custom name such as `current-source` produces `current-source.svg` and `current-source.png`. Enter a basename, not a path; optional `.png` or `.svg` extensions are accepted.

- **Export PNG To…** changes the output folder for one export.
- **Settings… → Output folder / Browse…** sets it for the session. Missing directories are created.
- **Use Project Default**, or a blank output folder, restores the default.

Relative folders follow the current Virtuoso working directory; `~/Pictures/IC` and absolute paths are also accepted. Type paths without shell quotes. The active schematic tab is exported; open a child cell in its own tab to export it.

Repeated exports replace the same destination files. Keep manually edited SVGs elsewhere. Failed PNG rendering preserves the last successful PNG, and the source SVG remains available. **Cancel Running Exports** stops active rendering; wait for its completion before starting another export to the same path.

## Keep preferences across sessions

Settings normally last for the current Virtuoso session. Add your overrides **after** the load line in `.cdsinit`, for example:

```lisp
Sch2PNGSetOutputDir("figures/schematics")
Sch2PNGPython = "/absolute/path/to/python3"
Sch2PNGOptions['fractions] = t
Sch2PNGOptions['showWLUnits] = nil
Sch2PNGOptions['showComponentValues] = nil
Sch2PNGOptions['fingers] = t
Sch2PNGOptions['multiplier] = t
Sch2PNGOptions['hideBody] = nil
Sch2PNGOptions['showPortsOnNode] = nil
Sch2PNGOptions['ignorePowerPort] = t
Sch2PNGOptions['ignoreDisabled] = nil
Sch2PNGOptions['instanceNumber] = nil
Sch2PNGOptions['instanceName] = nil
Sch2PNGOptions['textScale] = 100.0
Sch2PNGOptions['annotationColor] = "#0072B2"
Sch2PNGOptions['annotationBold] = nil
Sch2PNGOptions['annotationBackground] = t
Sch2PNGOptions['optimizeAnnotations] = t
Sch2PNGOptions['transparentBackground] = nil
Sch2PNGOptions['color] = "#D55E00"
Sch2PNGOptions['ioLabelColor] = "#222222"
Sch2PNGOptions['instanceColor] = "#222222"
Sch2PNGOutputName = "" ; blank selects automatic naming
Sch2PNGFontFile = ""   ; blank selects a font automatically
```

Use `Sch2PNG()` to export, `Sch2PNGExportSVG()` for the original SVG, `Sch2PNGSettings()` to open Settings, or `Sch2PNGCancel()` to cancel rendering. `Sch2PNGExportTo("~/Pictures/IC")` exports once to another folder; `Sch2PNGSetOutputDir()` restores the default folder.

## Use Python directly

Input must be a raw Cadence SVG. Both compact layer names (`device`, `wire`, `pin`) and expanded names (`device_drawing`, `wire_drawing`, `pin_drawing`) are supported. Run `python3 Sch2PNG.py` for interactive prompts, or use:

```bash
# Render a PNG, optionally saving the cleaned SVG too.
python3 Sch2PNG.py input.svg --png output.png --output cleaned.svg

# Show finger and multiplier annotations with heavier text.
python3 Sch2PNG.py input.svg --png output.png \
  --show-fingers true --show-multiplier true --bold-annotations true

# Append W/L units, using nm for values below 1 µm.
python3 Sch2PNG.py input.svg --png output.png --show-wl-units true

# Include visible resistor and capacitor values.
python3 Sch2PNG.py input.svg --png output.png --show-component-values true

# Adjust colours independently and reduce label size.
python3 Sch2PNG.py input.svg --png output.png --text-scale 0.8 \
  --annotation-color '#0072B2' --io-color '#D55E00' \
  --io-label-color '#222222' --instance-port-color '#222222'

# Hide MOS body connections and use a fully transparent background.
python3 Sch2PNG.py input.svg --png output.png --hide-body true \
  --transparent-background true --annotation-background false

# Attach I/O ports to matching wire endpoints, excluding VDD/VSS names.
python3 Sch2PNG.py input.svg --png output.png \
  --show-ports-on-node true --ignore-power-port true

python3 Sch2PNG.py --help
```

Without output options, Python saves a PNG beside the input with the same basename. `--output` saves a cleaned SVG and `--stdout` prints its XML. Input, metadata and output paths must differ. Both dependencies are required even for cleaned SVG output. An omitted `--io-label-color` defaults to `#222222` independently of `--io-color`.

Virtuoso supplies instance metadata automatically. Standalone Python needs a UTF-8 TSV file to retain instance identifiers or cell/model names:

```bash
printf 'number\tM0\nnumber\tI3\nname\tnmos4\n' > labels.tsv
python3 Sch2PNG.py input.svg --png output.png --instance-labels labels.tsv \
  --show-instance-number true --show-instance-name true
```

Metadata matches existing annotation text; it does not create hidden labels. `--ignore-disabled true` requires the filtering marker supplied by a fresh, filtered Cadence export.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Menu absent or old | Load the updated SKILL file and open a fresh schematic tab. Put the `.cdsinit` load after site/PDK setup. |
| SVG succeeds, PNG fails | Read the CIW log. Check the Python executable, installed dependencies and adjacent `Sch2PNG.py`. The Python field accepts a path/name without arguments. |
| No visible circuit found | Update `Sch2PNG.py` for compact Cadence layer-name support. The check measures visible pixels after filtering; also check for hidden elements or a `viewBox` outside the drawing. |
| Unexpected output location | Check **Output folder**, **Output filename** and `Sch2PNGGetOutputDir()`. |
| Missing instance text | Enable the checkbox and make the labels visible in Virtuoso. Custom PDK labels may not match database names. |
| Unsupported or ambiguous W/L | Use numeric dimensions or disable **Include W/L**; the error identifies the problematic annotation. |
| Disabled filtering fails | Check `nlAction="ignore"`, source-library write permission and the CIW log. Export a new SVG. |
| Text cannot render | Install DejaVu Sans, place `DejaVuSans.ttf` beside the script or select a valid font file. |
| Export stays busy | Cancel running exports and wait for completion; check the CIW for errors. |
| PNG appears unchanged after failure | A failed render preserves the previous PNG. Check the completion dialog and CIW. |

To uninstall, remove the load line and any custom bindkey from `.cdsinit`, then restart Virtuoso.
