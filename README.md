# Sch2PNG for Cadence Virtuoso

Open a schematic and choose **Sch2PNG → Export PNG**. By default, both files go under the current Virtuoso working directory. For a cell named `current_gen`, you get these files.

| File under the working directory | Contents |
| --- | --- |
| `assets/cadence-export/current_gen.svg` | Original black-on-white Cadence export with current layer visibility, no grid or selection boxes |
| `assets/cadence-export/current_gen.png` | Cropped image with the selected W/L and drawing settings |

The renderer runs in the background. A modeless message shows the output path when it finishes. The CIW contains the detailed log.

## Choose where to save

Run `Sch2PNGGetOutputDir()` in the CIW to see the current destination. The default is `<getWorkingDir()>/assets/cadence-export/`. For a project opened from `~/IC_projects/signal_synth_2027`, that is `~/IC_projects/signal_synth_2027/assets/cadence-export/`.

- **One export** — Choose **Sch2PNG → Export PNG To…** and select a folder. The SVG and PNG go directly into that folder. Cancel leaves the files and settings unchanged.
- **For this session** — Choose **Sch2PNG → Settings… → Browse…**, select a folder and click **OK**. You can also type a new folder in **Output folder**. Missing directories are created at export time. This setting affects **Export PNG** and **Export SVG Only**.
- **Restore the default** — Click **Use Project Default** or clear **Output folder**, then click **OK**.

| Output folder entry | Destination |
| --- | --- |
| Blank | `assets/cadence-export/` in the current project |
| `figures/schematics` | `figures/schematics/` under the current Virtuoso working directory, even when you change projects |
| `~/Pictures/IC` | `Pictures/IC/` under your Linux home directory |
| `/data/team/figures` | That exact absolute folder |

Type the path without quotes in the GUI. Use a directory name, leaving the filenames to Sch2PNG. A folder picked with **Browse…** is stored as an absolute path.

### CIW commands

| Command | Result |
| --- | --- |
| `Sch2PNGGetOutputDir()` | Show the resolved save folder |
| `Sch2PNGSetOutputDir("figures/schematics")` | Set a folder relative to each project |
| `Sch2PNGExportTo("~/Pictures/IC")` | Export once to the specified directory |
| `Sch2PNGExportTo()` | Open the one-time directory picker |
| `Sch2PNGSetOutputDir()` | Restore the project default |

To keep a preferred folder across restarts, place the following line **after** the Sch2PNG load command in your active `.cdsinit`. Substitute your preferred directory.

```lisp
Sch2PNGSetOutputDir("figures/schematics")
```

## Updating the previous version

Only the SKILL file and this guide changed. Back up any local edits. From the folder containing the new archive, run the following command to update just the extension and guide.

```bash
unzip -o Sch2PNG.zip Sch2PNG/Sch2PNG.il Sch2PNG/README.md -d "$HOME/.cadence/skill"
```

If the startup load command is already in place, restart Virtuoso. Otherwise, follow step 2. To reload during a session, close the previous Settings dialog, run the load command and open a new schematic tab.

## 1. Install on the Linux machine running Virtuoso

From a terminal in the directory containing the ZIP, run the following.

```bash
mkdir -p "$HOME/.cadence/skill"
unzip Sch2PNG.zip -d "$HOME/.cadence/skill"
python3 -c 'import sys, resvg_py, PIL; print(sys.executable)'
```

The last command prints the Python executable. If a module is missing, install it with the same Python you use for schematic processing.

```bash
python3 -m pip install --user resvg-py pillow
```

If you already use a virtual environment, use that environment's Python and omit `--user`. Keep `Sch2PNG.il` and `Sch2PNG.py` in the same folder. The package includes the corrected cropping code. There is no dependency on the previous SKILL file or the old Python filename.

## 2. Test the menu

Enter this in the Virtuoso CIW.

```lisp
load(strcat(getShellEnvVar("HOME") "/.cadence/skill/Sch2PNG/Sch2PNG.il"))
```

Open a new schematic tab. For a tab that was already open, save any edits and reopen the tab so Virtuoso builds its menus. In the Schematic Editor menu bar, choose the desired command.

| Menu item | Action |
| --- | --- |
| **Export PNG** | Save the source SVG and start the PNG renderer |
| **Export PNG To…** | Choose another folder for one PNG and its source SVG |
| **Export SVG Only** | Save the original SVG, leaving any PNG unchanged. This action works without Python. |
| **Settings…** | Change export settings for this Virtuoso session. Click **OK**, then choose **Export PNG**. |

The default PNG width is 4,400 pixels. Padding is 32 SVG units, line width is 3.5 SVG units, I/O colour is black (`#000000`) and W/L fractions are enabled. When no MOS dimensions are present, the renderer skips fractions. If the dimensions are ambiguous, inspect the CIW or disable fractions and export again.

The active schematic determines the filename. To export a child, open its schematic in its own tab. An instance selection or edit-in-place session still targets the displayed parent. Repeated exports reuse the same paths, including cells with the same name in different libraries or views. Keep manually edited SVGs elsewhere.

## 3. Load on startup

Append the same `load(...)` line near the end of the existing `.cdsinit` that Virtuoso loads, after site and PDK menu setup. Restart Virtuoso and open a schematic. Keep the old `jcExportSVG.il` load line only if you still use its separate command or shortcut.

If Virtuoso finds a different Python than your terminal, paste the absolute path printed in step 1 into **Sch2PNG → Settings… → Python executable**. To make that choice permanent, add the following line after the load command in your active `.cdsinit`, replacing the example path.

```lisp
Sch2PNGPython = "/absolute/path/to/python3"
```

The menu leaves bindkeys unchanged. To use **Ctrl+Shift+E** for PNG export, check **CIW → Options → Bindkeys** first. Replace the earlier SVG binding if that is what you intend.

```lisp
hiSetBindKey("Schematics" "Ctrl Shift <Key>E" "Sch2PNG()")
```

## 4. Troubleshooting

| Symptom | Check |
| --- | --- |
| The menu is absent | Load the file manually and open a fresh schematic from Library Manager. Check `deGetAppInfo("schematic")->userMenuTrigList` in the CIW for `Sch2PNGMenuTrigger`. If another startup script clears triggers, move the load line after it. |
| The SVG is in an unexpected folder | Check `Sch2PNGGetOutputDir()` in the CIW. Use `Sch2PNGSetOutputDir()` to restore the project default. |
| SVG succeeds but PNG fails | Check the CIW, the executable in **Settings…**, and the path printed by `Sch2PNGScript` in the CIW. The Python field accepts an executable name or absolute path, without command-line arguments. |
| Text cannot be rendered | Install DejaVu Sans or place `DejaVuSans.ttf` next to the Python file. |
| A new PNG is missing after a failed export | The previous PNG is kept if rendering fails. Use the completion message and CIW log to identify the latest successful run. |

For a direct test, activate a schematic and run `Sch2PNG()`, `Sch2PNGExportSVG()` or `Sch2PNGSettings()` in the CIW. To remove the menu, remove its load line and any associated shortcut from your startup file, then restart Virtuoso.

## Cadence references

- [Directory selection and paths returned by the Virtuoso file dialog](https://wyz569.github.io/virtuoso/doc/skuiref/chap5_re_hiGetExistingDirectory.html)
- [Schematic Editor menu triggers](https://community.cadence.com/cadence_technology_forums/f/custom-ic-skill/35664/unable-to-to-add-pull-down-menu-to-the-schematic-window)
- [Schematic SVG export](https://wyz569.github.io/virtuoso/doc/skcompref/chap2_re_schExportSvg.html)
- [Background processes and callbacks](https://wyz569.github.io/virtuoso/doc/skipcref/ipcskill_re_ipcBeginProcess.html)
