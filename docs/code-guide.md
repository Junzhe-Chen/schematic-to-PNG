# Code guide

[Project overview](../README.md) · [User guide](README.md)

Sch2PNG separates Virtuoso integration from image processing. It transforms Cadence's exported drawing; it does not simulate a circuit or infer electrical connectivity.

## Export flow

```mermaid
flowchart LR
    A[Active schematic] --> B[SKILL: optional filtered copy and private SVG]
    B --> C[Publish original SVG]
    B --> D[Python: clean and label]
    E[Instance metadata and settings] --> D
    D --> F[Measure crop and render]
    F --> G[Publish PNG]
    G --> H[CIW log and completion dialog]
```

**Export SVG Only** stops after the original SVG is published. Python can additionally save a cleaned SVG using `--output`.

## Sch2PNG.il

[The SKILL extension](../Sch2PNG.il) owns the menus, settings, paths and background jobs.

| Functions | Responsibility |
| --- | --- |
| `Sch2PNGSettings`, `Sch2PNGApplySettings` | Create and validate preferences for W/L, instance/finger/multiplier labels, text scale, annotation colour/bold/background/placement, disabled-instance filtering, filename, folders, dimensions, separate instance-port/I/O-arrow/I/O-name colours, font and Python. A UI revision marker rebuilds older forms when reloading. New schematic tabs receive the updated menu. |
| `Sch2PNGGetOutputDir`, `Sch2PNGOutputStem` | Resolve paths and normalise a custom filename. An optional `.png`/`.svg` suffix is removed. Blank selects `<library>-<cell>-<view>` directly in the output folder. |
| `Sch2PNGRun` | Validate the active schematic, reserve a job directory, export `source.svg`, publish the original SVG, and start Python when requested. Startup failures clean up the private files. Disabled-instance filtering uses an independent temporary database copy and hidden export window; only that copy is edited. |
| `Sch2PNGInstancePinBoxes`, `Sch2PNGRemoveDisabledWires` | Capture ignored instances' transformed master-pin locations before deletion, protect surviving component/I/O pins, and apply physical wire trimming only in the export copy. Attached labels on removed portions are deleted. |
| `Sch2PNGPruneWireData` | Build a graph of wire segments qualified by net identity, split at vertices and pin locations, and prune leaf branches starting at removed pins. Stop at surviving pins or junctions; preserve other branches and physically separate wires sharing a net name. |
| `Sch2PNGExtractConnections`, `Sch2PNGDisabledNetFigures`, `Sch2PNGRemoveOrphanNets` | Refresh and verify connectivity, then remove affected logical nets with neither instance terminals nor a top-level terminal. Physical tracing handles dangling source stubs on otherwise live named nets. |
| `Sch2PNGWriteLabels` | Write the enabled label categories to `labels.tsv`: `inst~>name` for identifiers; cell names and available CDF model values for names. This keeps Python from guessing whether a string denotes an instance or a parameter. A `filtered` record confirms that `nlAction="ignore"` filtering was applied in Cadence. |
| `Sch2PNGPublishSVG` | Copy to a temporary file on the destination filesystem, then rename it into place. Each job has its own source snapshot, so another export cannot change the SVG being rendered. |
| `Sch2PNGStart`, `Sch2PNGFinished` | Quote every shell argument, launch Python with `ipcBeginProcess`, log both streams and report completion. The callback removes private files and clears the busy state. |
| `Sch2PNGCancel` | Request termination of this session's jobs. The destination remains busy until the exit callback. A separate cancellation flag avoids mistaking the kill callback for a successful export. |

Settings persist for the session. Assignments after the load line in `.cdsinit` make preferences persistent. Same-path exports deliberately replace previous files; custom names and concurrent sessions targeting the same path use last-completed-write behavior. Private snapshots prevent input corruption but do not impose a global output lock.

## Sch2PNG.py

[The Python renderer](../Sch2PNG.py) uses the standard XML parser, `resvg_py` for rasterisation and Pillow for image/font checks.

1. **Options and input.** `main()` parses CLI options, fills defaults and validates paths. `interactive_options()` provides terminal prompts when the input filename is omitted. All input, metadata and output paths must differ.
2. **Instance labels.** `read_instance_labels()` reads explicit number/name identities from TSV. `clean()` retains matching annotation text according to the two independent switches. It preserves the text elements, transforms and tspans. Pin/wire labels stay independent; unrelated notes are not retained by these switches; finger and multiplier annotations have their own independent switches. Hidden labels are not reconstructed.
3. **W/L fractions.** `transistor_labels()` accepts numeric MOS W/L annotations with either `:` or `=` separators and converts them to micrometres with `Decimal`. Malformed, nonpositive, extreme or unsupported expressions raise useful errors. Pairing compares actual text baselines in the same parent and orientation, including per-label translations and first-tspan offsets such as `dy="1em"`. It requires exactly one compatible length and rejects ambiguity. Unmatched colon-only widths, such as capacitor annotations, are left out.
4. **Coordinate handling.** `parse_transform()`, `matrix_multiply()` and `annotation_contexts()` compose SVG matrix, translation, scaling, rotation and skew transforms. W/L pairing still uses the source orientation, while generated W/L fractions and rewritten `nf=`/`m=` labels are drawn upright at their transformed positions. Rotation and reflection are removed from their final orientation, including inherited transforms. Text-anchor resolution handles presentation attributes, inline style and inheritance. Fractions use an 18-unit base font, measured glyph widths and tight bar spacing; collision avoidance and crop bounds follow the selected text scale. When enabled, a white rectangle at 88% opacity is drawn behind each fraction, sharing its upright transform and measured bounds.
5. **Cleanup and fonts.** `clean()` keeps selected Cadence classes, styles wires and ports, shrinks junction dots and pin markers, and inserts the fractions. `parameter_labels()` selects canonical `nf=`/`m=` text, preferring a nearby total multiplier over a local alias; `simM` and `nfin` are omitted. Count expressions are preserved without evaluation. `rewrite_parameter()` preserves the first glyph's baseline when flattening tspans. Both instance pins and top-level I/O labels use `pin_label`, so `io_port_labels()` associates labels with nearby `annotate_drawing9` arrows before resizing text. `scale_text()` resolves inherited font sizes once and freezes em-based positions, avoiding double scaling of nested tspans. `resolve_font()` chooses an actual font file; `verify_font_rendering()` checks that sample text produces visible pixels. Both discovery and the probe are cached.
6. **Cropping.** `crop_to_drawing()` includes generated fractions and upright count-label bounds in its initial measurement canvas, then measures rendered alpha pixels. It expands again if visible content touches an edge, converts the result into SVG units and adds padding. This handles annotations moved entirely beyond the original viewport. `normalize_root_transform()` moves an outer SVG transform into drawing coordinates using its native viewport and transform origin before cropping or resizing.
7. **Output.** `render()` sets the requested PNG dimensions on a temporary SVG root and preserves aspect ratio. The transparent-background option disables the PNG canvas fill and clears SVG background CSS; the optional white W/L backdrop stays independent. `save_png()` and `save_svg()` use `save_atomic()` to stage complete files before replacement. Rendering or staging failures therefore preserve the previous destination file.

Annotation colour is shared by W/L text and fraction bars, `nf=` and `m=`. Bold mode adds a subtle same-colour outline to annotation glyphs, producing consistent heavier text even when a selected font has no separate bold face. The outline scales with text size; ordinary wire, pin and instance labels keep their own styling.

I/O arrow geometry and I/O names have separate colour settings. Python defaults an omitted `io_label_color` to `io_color`; the SKILL form initialises its new name-colour preference from the existing arrow colour, then retains independent choices across reloads.

With placement optimization enabled, Python measures the drawing with annotation elements excluded, then evaluates nearby positions using visible circuit coverage, label bounds, other annotation boxes and distance from the source position. It groups W/L with `nf=`/`m=` only when the original annotation column gives unambiguous ownership. For each group it compares the original arrangement with compact layouts below, left or right of the fraction; ambiguous labels are placed independently. Circuit geometry and ordinary labels remain fixed. The bounded, deterministic search reduces overlap without claiming a global optimum or a collision-free result in dense layouts. Disabling it retains the previous placement and fraction-only staggering.

The parser targets raw Cadence SVG conventions, not arbitrary SVG authoring features. The optional annotation matching is deliberately exact: a custom PDK's label text may need additional metadata or class support.

## Fixes and validation

The implementation addresses the earlier review findings:

| Earlier issue | Current behavior |
| --- | --- |
| W/L fractions lost element and ancestor transforms | Transforms determine source positions and scale; final W/L and count text stays upright. Inherited/inline anchors are resolved. |
| Same-named cells in different libraries collided | Automatic filenames include library, cell and view, joined by hyphens in a flat output folder. Custom names are an explicit override. |
| Malformed W/L caused an uncaught decimal exception | Strict parsing and controlled conversion produce a concise error; disabling W/L bypasses fraction parsing. |
| Shifted fractions could be missed by crop measurement | Generated bounds extend the first probe before rendering. |
| Cleaned SVGs were written directly | SVG and PNG outputs are staged before replacement. |
| Background jobs shared a mutable source path | Each job owns a reserved directory and immutable source snapshot. |
| Hung jobs lacked a cancellation action | Menu and Settings expose cancellation, with cleanup on process exit. |
| Font choice was unavailable in the GUI | Settings exposes the renderer's font-file option. |
| Reloaded scripts retained outdated forms | UI revision handling rebuilds the form; fresh tabs receive the new menu. |

Install [requirements.txt](../requirements.txt), then run:

```bash
python3 -m unittest discover -s tests -v
```

After loading `Sch2PNG.il`, the CIW can run the pure wire-geometry checks:

```lisp
load("/absolute/path/to/schematic-to-PNG/tests/test_wire_cleanup.il")
```

These checks use synthetic wire data and do not edit cellviews. They cover named source stubs, bent branches, mid-segment junctions, partial wire trimming, direct pin connections, multiple removed branches, bus taps, unchanged unrelated wires and transformed coordinates. They require Cadence's SKILL interpreter and were not executed in the local Python environment.

The supplied real schematic was also rendered successfully with 67 W/L fractions; its 13 top-level I/O labels were identified separately from instance labels. The full user schematic is not included in the repository.

The Python regression suite uses synthetic fixtures under [tests/fixtures](../tests/fixtures). It covers transforms and anchors, grouping, units, malformed/ambiguous dimensions, scaled off-canvas fraction cropping, inherited font sizes, canonical counts, total-multiplier precedence, annotation colour isolation, backdrop contrast, bold ink coverage, all instance-toggle combinations, exact matching and preserved baselines, metadata errors, output dimensions and failed-write preservation. Raster tests render actual PNGs; they skip when dependencies are missing.

Validation was performed with Python 3.15.0, `resvg-py` 0.6.0 and Pillow 13.0.0. The pinned dependency set requires Python 3.11 or newer. The SKILL file was statically checked for balanced syntax and reviewed against Cadence API documentation; a real exported schematic was tested, but no live Virtuoso runtime was available. Confirm the menu layout, visibility settings, CDF labels and cancellation on the intended Virtuoso installation.
