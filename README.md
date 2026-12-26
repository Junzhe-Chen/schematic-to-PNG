# Sch2PNG

Turn Cadence Virtuoso schematics into clean, high-resolution PNGs for reports and presentations. Export from a SKILL menu, with Python handling rendering, cropping and annotation placement. Choose W/L, finger and multiplier labels, customise colours and text size, and export with a white or transparent background.

Use **Show export** and **Show Virtuoso** to jump between aligned views in this README.

[Amplifier](#amplifier-in-virtuoso) · [Current generator](#current-generator-in-virtuoso)

### Amplifier in Virtuoso

[**Show export →**](#amplifier-export)

[![Amplifier in Virtuoso](docs/images/amplifier-before-aligned.svg)](#amplifier-export)

### Amplifier export

[**← Show Virtuoso**](#amplifier-in-virtuoso)

[![Amplifier exported with signal ports attached and power ports excluded](docs/images/amplifier-after-aligned.svg)](#amplifier-in-virtuoso)

**Show ports on the node** and **Ignore power port** enabled.

### Current generator in Virtuoso

[**Show export →**](#current-generator-export)

[![Current generator in Virtuoso](docs/images/current-generator-before-aligned.svg)](#current-generator-export)

### Current generator export

[**← Show Virtuoso**](#current-generator-in-virtuoso)

[![Current generator exported by Sch2PNG](docs/images/current-generator-after-aligned.svg)](#current-generator-in-virtuoso)

<details>
<summary>Settings in Virtuoso</summary>

<a href="docs/images/settings.png"><img src="docs/images/settings.png" alt="Sch2PNG settings for output, annotations, colours and disabled-instance filtering" width="420"></a>

</details>

## Setup

1. On the Linux machine running Virtuoso, run from this repository with **Python 3.11+**:

   ```bash
   python3 -m pip install --user -r requirements.txt
   mkdir -p "$HOME/.cadence/skill/Sch2PNG"
   cp Sch2PNG.il Sch2PNG.py "$HOME/.cadence/skill/Sch2PNG/"
   ```

2. Load the SKILL file in the Virtuoso **CIW**:

   ```lisp
   load(strcat(getShellEnvVar("HOME") "/.cadence/skill/Sch2PNG/Sch2PNG.il"))
   ```

   For automatic loading, add this line to the active `.cdsinit` after site/PDK setup.

3. Open a new schematic tab and choose **Sch2PNG → Export PNG**. If needed, select your Python executable and font in **Sch2PNG → Settings…**.

[Settings, command-line usage and troubleshooting](docs/README.md)
