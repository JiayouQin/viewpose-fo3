# ViewPose for Fallout 3

Open a first-person animation with a weapon mesh, scrub the motion and edit the hands, fingers and moving parts. Export the result as a ViewPose clip.

The **Chinese Assault Rifle** example pairs the original Fallout 3 rifle with two AK-74U reloads. The editor reads the rifle, hands, skeleton and textures from your own game archives. The two included `.vpc` files contain motion and visibility data.

## Open the editor

Use Python 3.11 or 3.12 with Tk and an OpenGL 3.3 driver. Run these commands from the project folder in a Python virtual environment.

```sh
python -m pip install -r requirements.txt
python editor/studio.py
```

1. Type or browse to the Fallout 3 folder containing `Data/Fallout - Meshes.bsa` and `Data/Fallout - Textures.bsa`.
2. Choose **Magazine swap** (2.867 s) or **Empty reload** (3.000 s) to open the example. For your own files, type or browse to a weapon `.nif` and a first-person `.kf` or `.vpc`, then select **Open files**.
3. Select **Play loop** or drag the timeline. Pick a hand, finger or weapon part, adjust its pose and select **+ Add key**. Use **Key all** to capture the whole pose.
4. **Ctrl+S** saves edits under `~/Documents/ViewPose/Projects`. Reopen the same input pair to resume. **Export VPC…** writes a separate VPC3 animation. KF files are input only.

## Manual paths

```sh
python editor/studio.py --game "/path/to/Fallout 3" --mesh "/path/to/rifle.nif" --animation "/path/to/reload.kf"
python editor/studio.py --game "/path/to/Fallout 3" --sample
python editor/studio.py --game "/path/to/Fallout 3" --sample-empty
```

Set `FALLOUT3_DIR` to omit `--game`. Use `--at-ms 850` to start at a specific frame, `--work-dir PATH` to move working copies outside the game or `--stage-only` to prepare the project without opening a window.

The mesh needs a NiNode root. A KF must contain a first-person NiControllerSequence. A VPC needs matching node names on the weapon and skeleton. For custom textures, keep the original `Meshes/` and `Textures/` folder layout.

## Optional in-game example

The sample player targets the standard Chinese Assault Rifle (`0000080B`) in first person on Fallout 3 1.7.0.3 with FOSE. The editor works independently of FOSE.

Build the 32-bit plugin with Bash and the MinGW-w64 i686 C and C++ compilers. Then stage the example outside the game.

```sh
bash runtime/build.sh
python sample/chinese.py --game "/path/to/Fallout 3" --stage out --plugin build/ViewPose.dll
```

Load the contents of `out/Data` as a separate mod with loose file support, launch through FOSE and reload the rifle with rounds remaining or with an empty magazine. The game controls sound and ammo timing. This build has not been tested in-game.

The staged mod includes local copies of the rifle mesh and first-person skeleton with extra animation nodes. Check for conflicts with other replacements for those files or `ViewPose.dll`. Disable the staged mod to remove the example.

To use edited clips, add `--clips PATH` and supply both `Reload.vpc` and `ReloadEmpty.vpc` with their original durations and node layouts. Use a fresh output folder for each revision. Replacing `--stage out` with `--install` writes directly to the game and refuses to overwrite differing files.
