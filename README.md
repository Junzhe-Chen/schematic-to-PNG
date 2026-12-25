# Sch2PNG

Turn Cadence Virtuoso schematics into clean, high-resolution PNGs for reports and presentations. Export from a SKILL menu, with Python handling rendering, cropping and annotation placement. Choose W/L, finger and multiplier labels, customise colours and text size, and export with a white or transparent background.

Examples with custom annotation and I/O colours:

| Before: Virtuoso schematic | After: Sch2PNG export |
| :---: | :---: |
| [<img src="docs/images/amplifier-before.png" alt="Amplifier in Virtuoso" width="440">](docs/images/amplifier-before.png) | [<img src="docs/images/amplifier-after.png" alt="Amplifier exported with W/L, nf and m annotations" width="440">](docs/images/amplifier-after.png) |
| [<img src="docs/images/current-generator-before.png" alt="Current generator in Virtuoso" width="440">](docs/images/current-generator-before.png) | [<img src="docs/images/current-generator-after.png" alt="Current generator exported with W/L annotations" width="440">](docs/images/current-generator-after.png) |

<details>
<summary>Settings in Virtuoso</summary>

<img src="docs/images/settings.png" alt="Sch2PNG settings for output, annotations, colours and disabled-instance filtering" width="420">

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
