# ViewPose for Fallout 3

Edit first-person animations against a weapon mesh. Scrub the timeline, pose the hands and moving parts, then play the result from the player's perspective.

## Start ViewPose

Use Python 3.11 or 3.12 with Tk and an OpenGL 3.3 driver. Run these commands from the project folder in a Python virtual environment.

```sh
python -m pip install -r requirements.txt
python editor/studio.py
```

## Open an animation

Type paths into the three fields or use **Browse**.

| Field | Select |
| --- | --- |
| Fallout 3 folder | The installation containing `Data/Fallout - Meshes.bsa` and `Data/Fallout - Textures.bsa` |
| Weapon mesh | A `.nif` with a NiNode root |
| Animation | A first-person `.kf` or a `.vpc` whose bones and weapon parts match the rig |

Select **Open files**. You can also pass all three paths on the command line.

```sh
python editor/studio.py --game "/path/to/Fallout 3" --mesh "/path/to/weapon.nif" --animation "/path/to/animation.kf"
```

Set `FALLOUT3_DIR` to omit `--game`. For loose textures, keep the original `Meshes/` and `Textures/` folders side by side.

## Edit a pose

1. Drag the timeline or step one frame at a time. Use **Orbit** to inspect contact from another angle and **First person** to check the player's view.
2. Select a hand, finger or weapon part. Use **Raw XYZ** to move it or **Rotate** to change its orientation. Enable **Hand IK** to let the arm follow the hand.
3. Select **+ Add key** to key the selection or **Key all** to capture the whole pose. Drag a timeline key to change its timing.
4. Use **Play loop** to check the transition. Choose a **Slowdown** value for a closer look.

| Shortcut | Action |
| --- | --- |
| Ctrl+C / Ctrl+V | Copy and paste a pose |
| Ctrl+Z | Undo |
| Ctrl+S | Save editable project changes |

## Save and export

**Save edits** stores a working copy under `~/Documents/ViewPose/Projects`. Open the same input pair to resume. Use `--work-dir PATH` to choose another location outside the game folder.

Choose **Export KF…** to write a native Fallout 3 animation. A `.kf` input supplies the animation group and event keys. If you opened a standalone `.vpc`, select a matching first-person `.kf` when prompted.

Export outside the game folder. To install a first-person replacement, keep the target filename and place the exported `.kf` in your mod's `Data/Meshes/Characters/_1stperson/` folder. If ViewPose creates a `Data` folder, keep its layout together. Weapons sharing the same animation slot will use the same replacement.
