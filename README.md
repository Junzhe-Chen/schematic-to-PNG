# Sch2PNG

Turn Cadence Virtuoso schematics into clean, high-resolution PNGs for reports and presentations. Export from a SKILL menu, with Python handling rendering, cropping and annotation placement. Choose W/L, finger and multiplier annotations or resistor and capacitor values, customise colours and text size, and export with a white or transparent background.

Click an image to view it full size.

### Two-stage amplifier

| Virtuoso | Sch2PNG export |
| :---: | :---: |
| <a href="docs/images/two-stage-before-aligned.svg"><img src="docs/images/two-stage-before-aligned.svg" alt="Two-stage amplifier in Virtuoso" width="600"></a> | <a href="docs/images/two-stage-after-aligned.svg"><img src="docs/images/two-stage-after-aligned.svg" alt="Two-stage amplifier exported by Sch2PNG" width="600"></a> |

### Folded cascode amplifier

| Virtuoso | Sch2PNG export |
| :---: | :---: |
| <a href="docs/images/amplifier-before-aligned.svg"><img src="docs/images/amplifier-before-aligned.svg" alt="Folded cascode amplifier in Virtuoso" width="600"></a> | <a href="docs/images/amplifier-after-aligned.svg"><img src="docs/images/amplifier-after-aligned.svg" alt="Folded cascode amplifier exported by Sch2PNG" width="600"></a> |

### LDO

| Virtuoso | Sch2PNG export |
| :---: | :---: |
| <a href="docs/images/ldo-before-aligned.svg"><img src="docs/images/ldo-before-aligned.svg" alt="LDO in Virtuoso" width="600"></a> | <a href="docs/images/ldo-after-aligned.svg"><img src="docs/images/ldo-after-aligned.svg" alt="LDO exported by Sch2PNG" width="600"></a> |

### Bandgap reference

| Virtuoso | Sch2PNG export |
| :---: | :---: |
| <a href="docs/images/bandgap-before-aligned.svg"><img src="docs/images/bandgap-before-aligned.svg" alt="Bandgap reference in Virtuoso" width="600"></a> | <a href="docs/images/bandgap-after-aligned.svg"><img src="docs/images/bandgap-after-aligned.svg" alt="Bandgap reference exported by Sch2PNG" width="600"></a> |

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
