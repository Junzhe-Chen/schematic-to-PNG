# Sch2PNG

Turn Cadence Virtuoso schematics into clean, high-resolution PNGs for reports and presentations. Export from a SKILL menu, with Python handling rendering, cropping and annotation placement. Choose W/L, finger and multiplier labels, customise colours and text size, and export with a white or transparent background.

Click an example to compare the original schematic and export. Click either image to open it at full size. The examples use custom annotation and I/O colours.

<details>
<summary><strong>Amplifier — before and after</strong></summary>

<table>
  <tr>
    <th width="50%" align="center">Before: Virtuoso schematic</th>
    <th width="50%" align="center">After: Sch2PNG export</th>
  </tr>
  <tr>
    <td width="50%" align="center" valign="middle">
      <a href="docs/images/amplifier-before.png"><img src="docs/images/amplifier-before.png" alt="Amplifier in Virtuoso" width="440"></a>
    </td>
    <td width="50%" align="center" valign="middle">
      <a href="docs/images/amplifier-after.png"><img src="docs/images/amplifier-after.png" alt="Amplifier exported with W/L, nf and m annotations" width="440"></a>
    </td>
  </tr>
</table>

</details>

<details>
<summary><strong>Current generator — before and after</strong></summary>

<table>
  <tr>
    <th width="50%" align="center">Before: Virtuoso schematic</th>
    <th width="50%" align="center">After: Sch2PNG export</th>
  </tr>
  <tr>
    <td width="50%" align="center" valign="middle">
      <a href="docs/images/current-generator-before.png"><img src="docs/images/current-generator-before.png" alt="Current generator in Virtuoso" width="440"></a>
    </td>
    <td width="50%" align="center" valign="middle">
      <a href="docs/images/current-generator-after.png"><img src="docs/images/current-generator-after.png" alt="Current generator exported with W/L annotations" width="440"></a>
    </td>
  </tr>
</table>

</details>

<details>
<summary><strong>Settings in Virtuoso</strong></summary>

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
