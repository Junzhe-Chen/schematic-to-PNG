# Sch2PNG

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
