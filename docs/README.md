# Sch2PNG user guide

[Project overview and quick installation](../README.md) · [Code guide](code-guide.md)

Open a schematic and choose **Sch2PNG → Settings…** to choose labels, styling and the destination. Click **OK**, then **Sch2PNG → Export PNG**. Rendering runs in the background; the completion dialog reports the result and the CIW contains the detailed log.

## Install and load

Use the Linux machine running Virtuoso. From this repository's directory:

```bash
python3 -m pip install --user -r requirements.txt
mkdir -p "$HOME/.cadence/skill/Sch2PNG"
cp Sch2PNG.il Sch2PNG.py "$HOME/.cadence/skill/Sch2PNG/"
python3 -c 'import sys, resvg_py, PIL; print(sys.executable)'
```

The pinned dependencies require Python 3.11 or newer. With a virtual environment, activate it first and omit `--user`. Use the executable printed above in **Settings… → Python executable** if Virtuoso finds a different Python. Install DejaVu Sans, place `DejaVuSans.ttf` beside the Python file, or select another font in Settings.

Paste this in the Virtuoso CIW:

```lisp
load(strcat(getShellEnvVar("HOME") "/.cadence/skill/Sch2PNG/Sch2PNG.il"))
```

Open a new schematic tab so its menu is built. To load automatically, add the same line near the end of the existing `.cdsinit` that Virtuoso actually loads, after site and PDK menu setup. Restart Virtuoso and open a schematic. Keep the SKILL and Python files together.

To update, back up local edits, repeat the install/copy commands for both scripts, then restart Virtuoso. Reloading refreshes this version's Settings form; existing editor windows can still hold their earlier menu, so open a fresh schematic tab. The extension does not change bindkeys. To add **Ctrl+Shift+E**, check the existing binding first, then use:

```lisp
hiSetBindKey("Schematics" "Ctrl Shift <Key>E" "Sch2PNG()")
```

## Choose the labels and drawing style

| Setting | Meaning | Default |
| --- | --- | --- |
| **Include W/L** | Replace numeric `w=`/`w:` and `l=`/`l:` pairs with compact upright W-over-L fractions in micrometres. | On |
| **Include finger count (nf)** | Rewrite visible `nf`, `finger` or `fingers` annotations as `nf=<count>`. | Off |
| **Include total multiplier (m)** | Rewrite `totalM` as `m=<total>`; use a standalone `m`, `mult` or `multiplier` when no nearby total is shown. | Off |
| **Ignore disabled instances and attached wires** | Exclude `nlAction="ignore"` instances and their dangling wire branches, using a temporary copy. | Off |
| **Include instance number (M0/I3)** | Retain visible instance identifiers from the schematic database. | Off |
| **Include instance name (cell/model)** | Retain visible cell names and the CDF `model` parameter, when available. | Off |
| **Output filename** | Custom basename for the SVG and PNG; blank uses `library-cell-view` directly in the selected folder. | Blank |
| **PNG width** | Output width in pixels; height follows the drawing's aspect ratio. | 4,400 |
| **Padding** | Margin around visible content, in SVG units. | 32 |
| **Line width** | Drawing stroke width in SVG units; wire ends and corners are rounded. | 3.5 |
| **Text scale (25–400%)** | Resize all labels, including W/L, without scaling circuit geometry. | 100% |
| **Annotation colour** | Shared six-digit hex colour for W/L text and dividing bars, `nf=` and `m=` labels. | `#222222` |
| **Bold annotations (W/L, nf, m)** | Make W/L, finger-count and multiplier text heavier. | Off |
| **White W/L background** | Add a small translucent white backdrop behind W/L fractions. | On |
| **Optimize annotation placement** | Move W/L, `nf=` and `m=` labels locally to reduce overlap with wires, symbols, text and other annotations. | On |
| **Transparent export background** | Export PNG/cleaned SVG with a transparent canvas. | Off |
| **Instance port colour** | Six-digit hex colour for instance pin markers and labels. | `#000000` |
| **I/O port colour** | Six-digit hex colour for top-level I/O arrows. | `#000000` |
| **I/O name colour** | Independent six-digit hex colour for top-level I/O names. | Initially matches I/O port colour |
| **Font file** | Explicit font path, or blank for automatic discovery. | Blank |

Instance number means an identifier such as `M0`, not multiplicity such as `m=4`. Counts use `nf=` and `m=` without changing W/L or multiplying values. `totalM` takes precedence over a local multiplier in the same annotation column. Simulator-only `simM` and fin-count `nfin` labels are omitted because they are not necessarily total multipliers or finger counts. Both count checkboxes can be enabled together. Wire/pin labels remain visible regardless of the instance checkboxes.

W/L always reads upright with width above length; `nf=` and `m=` remain horizontal even when the component is rotated or mirrored. Their source positions are transformed into the schematic's coordinates before drawing the upright text. Port, wire and instance labels keep their original orientation.

W/L fractions use measured text widths and tight spacing around the dividing bar. **White W/L background** adds a small white backdrop at 88% opacity; clear the checkbox to remove it. **Annotation colour** and **Bold annotations** apply together to W/L, `nf=` and `m=`. Set **Text scale** to 80% for smaller labels or 125% for larger labels. Larger labels can overlap nearby circuit geometry.

**Optimize annotation placement** measures the existing drawing and checks nearby label positions. When the source annotation column identifies a unique device, it keeps W/L with that device's `nf=` and `m=` labels and compares the original arrangement with compact layouts below, to the left or to the right of the fraction. Ambiguous labels remain separate. It favours less overlap while keeping annotations close to their source positions; circuit geometry and ordinary wire/port/instance labels stay fixed. The search is deterministic and limited to a local area, so very crowded schematics can still contain overlaps. Clear the checkbox to restore the previous placement, including fraction-only staggering.

Enable **Transparent export background** for PNG alpha transparency. The W/L backdrop is independent: turn **White W/L background** off as well to remove its white patches. Wire ends, wire corners and fraction-bar ends are rounded.

These options retain labels already present in the SVG. Make hidden labels visible in Virtuoso before exporting. Cell/model identification uses database values and exact text matches on annotation layers; custom PDK label formats or differently named model parameters may need adaptation. Rotated annotations and first-tspan offsets are supported. Unsupported W/L expressions and genuinely ambiguous pairs produce a diagnostic with the offending width and position; disable **Include W/L** to export without fractions. A schematic with no MOS dimensions exports normally.

The label and drawing settings affect the PNG and Python's cleaned SVG output. The SVG saved by the Virtuoso menu is the Cadence export with current visibility, no grid and no selection boxes; when disabled-instance filtering is enabled, it reflects the filtered copy. **Export SVG Only** needs neither Python nor its dependencies.

## Ignoring commented or disabled instances

Enable **Ignore disabled instances and attached wires** for devices marked with the schematic instance property `nlAction="ignore"` (Cadence's Ignore Instances action). Sch2PNG records their pin locations in an independent temporary cell, removes the instances, and traces the wire branches left at those locations. It removes each dangling branch up to a surviving pin or wire junction, including labels on removed wire portions. Connections between remaining components and top-level I/O ports stay intact.

Tracing uses physical wire segments, so it also removes an isolated source stub whose net name is used elsewhere. Whole-net checks alone cannot identify those stubs, as explained in [Cadence's discussion of dangling schematic wires](https://community.cadence.com/cadence_technology_forums/f/custom-ic-skill/37956/detect-and-optional-remove-dangling-floating-schematic-lines). Unrelated floating wires are not cleanup starting points.

The copy is exported, closed and deleted; the original schematic is not edited or saved.

The source library must be writable when a filtered copy is needed. This option does not infer status from a "DUMMY SOURCE" text heading, and does not apply ADE-only/configuration exclusions or simulator-specific `nlIgnore` rules. A flat SVG does not retain these database properties, so filtering must happen during a new Cadence export. Python verifies the filtering marker supplied by SKILL instead of guessing which drawing elements are disabled.

## Output folders and filenames

Run `Sch2PNGGetOutputDir()` in the CIW to see the output root. Its default is `<getWorkingDir()>/assets/cadence-export/`.

With **Output filename** blank, a schematic in `analog_lib/current_gen/schematic` produces:

| File relative to the output root | Contents |
| --- | --- |
| `analog_lib-current_gen-schematic.svg` | Original Cadence SVG |
| `analog_lib-current_gen-schematic.png` | Processed, cropped PNG |

Both files are saved directly in the selected output folder, with hyphens between library, cell and view. A custom filename, such as `current-source`, instead writes `current-source.svg` and `current-source.png` there. Enter a filename rather than a path; Sch2PNG manages the extensions and accepts an optional `.png` or `.svg` suffix. Clear it to restore automatic naming. Existing exports in the older subfolder layout are left in place.

- **Export PNG To…** chooses another output root for one export. It uses the current filename setting. Cancel writes nothing and leaves settings unchanged.
- **Settings… → Output folder / Browse…** changes the root for this session. Missing directories are created during export.
- **Use Project Default**, or a blank output folder, restores the default root. The filename setting is independent.

| Output folder entry | Root directory |
| --- | --- |
| Blank | `assets/cadence-export/` under the current Virtuoso working directory |
| `figures/schematics` | A directory relative to the current working directory, following project changes |
| `~/Pictures/IC` | `Pictures/IC/` under the Linux home directory |
| `/data/team/figures` | That absolute directory |

Type paths without shell quotes. A directory chosen with Browse is stored as an absolute path. The active displayed schematic determines the export; open a child schematic in its own tab to export it. Repeated exports replace the same destination files. Keep manually edited SVGs elsewhere.

## CIW commands and persistent preferences

| Command | Action |
| --- | --- |
| `Sch2PNG()` | Export PNG from the active schematic |
| `Sch2PNGExportSVG()` | Export only the original SVG |
| `Sch2PNGExportTo()` | Choose an output root for one export |
| `Sch2PNGExportTo("~/Pictures/IC")` | Export once under the specified root |
| `Sch2PNGSettings()` | Open Settings |
| `Sch2PNGGetOutputDir()` | Show the resolved output root |
| `Sch2PNGSetOutputDir("figures/schematics")` | Set a project-relative root |
| `Sch2PNGSetOutputDir()` | Restore the default root |
| `Sch2PNGCancel()` | Request cancellation of this session's running PNG exports |

Settings are session preferences. To keep them across restarts, add assignments **after** the load line in the active `.cdsinit`, for example:

```lisp
Sch2PNGSetOutputDir("figures/schematics")
Sch2PNGPython = "/absolute/path/to/python3"
Sch2PNGOptions['fractions] = t
Sch2PNGOptions['instanceNumber] = t
Sch2PNGOptions['instanceName] = nil
Sch2PNGOptions['fingers] = nil
Sch2PNGOptions['multiplier] = nil
Sch2PNGOptions['textScale] = 100.0 ; percentage, 25 through 400
Sch2PNGOptions['annotationColor] = "#222222"
Sch2PNGOptions['annotationBold] = nil
Sch2PNGOptions['annotationBackground] = t ; nil removes the white W/L backdrop
Sch2PNGOptions['optimizeAnnotations] = t ; nil restores previous label placement
Sch2PNGOptions['transparentBackground] = nil ; t exports a transparent canvas
Sch2PNGOptions['ignoreDisabled] = nil
Sch2PNGOptions['instanceColor] = "#000000"
Sch2PNGOptions['color] = "#000000" ; top-level I/O arrow colour
Sch2PNGOptions['ioLabelColor] = "#000000" ; top-level I/O name colour
Sch2PNGOutputName = "" ; automatic naming; or a custom base name
Sch2PNGFontFile = ""   ; automatic font; or an absolute font path
```

**Cancel Running Exports** is also available in the menu and Settings. The destination stays busy until the process exits, preventing a cancelled job from overwriting a new one. Cancellation does not undo a file that was already successfully published. The source SVG remains available, and failed PNG rendering preserves the previous PNG. Separate Virtuoso sessions have private render inputs; if deliberately aimed at the same final path, the last completed export wins.

## Use Python directly

The input must be a raw Cadence SVG; cleanup depends on Cadence's element classes and annotation conventions.

```bash
# PNG only; default width is 4,400 pixels.
python3 Sch2PNG.py input.svg --png output.png

# Also save a cleaned SVG, independently of the original input.
python3 Sch2PNG.py input.svg --output cleaned.svg --png output.png

# Adjust drawing settings and disable fractions.
python3 Sch2PNG.py input.svg --png output.png --show-wl false \
  --png-width 2200 --line-width 2.5 --padding 24 --io-color '#0066A6'

# Show nf=/m= labels, reduce text size and colour ports/names independently.
python3 Sch2PNG.py input.svg --png output.png --show-fingers true \
  --show-multiplier true --text-scale 0.8 \
  --instance-port-color '#0066A6' --io-color '#A60040' --io-label-color '#222222'

# Give W/L, nf= and m= a shared colour and heavier text.
python3 Sch2PNG.py input.svg --png output.png --show-fingers true \
  --show-multiplier true --annotation-color '#174A7E' --bold-annotations true

# Keep upright W/L labels without a white backdrop.
python3 Sch2PNG.py input.svg --png output.png --annotation-background false

# Restore previous annotation placement instead of local overlap optimization.
python3 Sch2PNG.py input.svg --png output.png --optimize-annotations false

# Transparent canvas with no white W/L patches.
python3 Sch2PNG.py input.svg --png transparent.png \
  --transparent-background true --annotation-background false

# Select a font explicitly.
python3 Sch2PNG.py input.svg --png output.png --font-file /path/to/font.ttf

# Interactive prompts, or command-line help.
python3 Sch2PNG.py
python3 Sch2PNG.py --help
```

With no output options, Python writes a PNG beside the input with the same base name. `--output` writes a cleaned SVG, while `--stdout` emits cleaned SVG XML. Even cleaned-SVG processing needs both dependencies because cropping measures rendered pixels. Input, metadata and output paths must differ. When using the interactive SVG option, choose a different basename or directory from the input.

If `--io-label-color` is omitted, I/O names use `--io-color` for compatibility with earlier commands. Settings stores the two colours independently; on first upgrade the name colour starts with the existing I/O port colour.

The Virtuoso extension supplies instance metadata automatically. Standalone Python needs an explicit UTF-8 TSV file to distinguish identifiers from cell/model names. Each line is either `number`, a tab and an identifier, or `name`, a tab and a cell/model name. For example:

```bash
printf 'number\tM0\nnumber\tI3\nname\tnmos4\n' > labels.tsv
python3 Sch2PNG.py input.svg --png output.png \
  --instance-labels labels.tsv \
  --show-instance-number true --show-instance-name true
```

The two instance flags, finger labels and multiplier labels default to `false`. `--ignore-disabled true` requires metadata from a filtered Cadence export; it cannot filter a standalone SVG without database status. Metadata is matched against existing annotation text; it does not create missing labels.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Menu absent or old | Load the SKILL file manually and open a fresh schematic tab. Check `deGetAppInfo("schematic")->userMenuTrigList` for `Sch2PNGMenuTrigger`. Place the startup load after scripts that reset triggers. |
| SVG in an unexpected place | Check the output root and custom filename. Automatic paths now include library, cell and view. |
| SVG succeeds, PNG fails | Read the CIW log; check the Python executable, dependencies and adjacent `Sch2PNG.py`. The Python field accepts an executable path/name without arguments. |
| Missing instance text | Enable its checkbox and its visibility in Virtuoso. Check whether the displayed text exactly matches the database identifier, cell name or CDF model value. |
| Unsupported or ambiguous W/L | Both `:` and `=` annotations are accepted. Read the reported width, position and candidate count; use numeric dimensions or disable W/L for unsupported expressions. |
| Disabled-source filtering fails | Use `nlAction="ignore"` on the instances and ensure the source library is writable. Check the CIW for temporary-copy or cleanup errors. ADE-only exclusions are not read. |
| Text cannot render | Install DejaVu Sans, place `DejaVuSans.ttf` beside the script or select a valid font file. |
| Export stays busy | Use **Cancel Running Exports** and wait for the exit callback. Check the CIW for cancellation errors. |
| PNG appears unchanged after failure | Failed renders keep the last successful PNG. Check the completion message and CIW rather than assuming the file is new. |

To remove the extension, remove its load line and any associated bindkey from `.cdsinit`, then restart Virtuoso.

## References

- [Cadence: instance annotation layers and visibility](https://community.cadence.com/cadence_technology_forums/f/custom-ic-design/15692/ploting-schematic-without-showing-component-parameters)
- [Cadence: reading instance CDF parameters, including defaults](https://community.cadence.com/cadence_technology_forums/f/custom-ic-skill/14846/a-skill-function-or-skill-routine-to-readout-a-cdf-parameter-from-an-instance)
- [Cadence: SVG export and visibility support](https://community.cadence.com/cadence_technology_forums/f/custom-ic-skill/59279/images-of-symbol-view-generated-with-higeneratethumbnails-do-no-show-text)
