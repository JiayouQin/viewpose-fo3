"""Select one Fallout 3 weapon mesh and one first-person animation."""
import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
PROFILE = {}


def resolve(path):
    return Path(path).expanduser().resolve()


def choose(args):
    """Text fields and file pickers are deliberately interchangeable."""
    import tkinter as tk
    from tkinter import filedialog, messagebox
    root = tk.Tk()
    root.title('ViewPose   /   Fallout 3')
    bg, panel, fg, accent = '#11181e', '#1c2b36', '#e6edf1', '#75ecd0'
    root.configure(bg=bg, padx=24, pady=20)
    root.columnconfigure(0, weight=1)
    root.resizable(True, False)
    result = []

    def label(text, row, title=False):
        tk.Label(root, text=text, bg=bg, fg=accent if title else fg,
                 font=('TkDefaultFont', 16 if title else 10, 'bold')).grid(
                     row=row, columnspan=2, sticky='w', pady=(0 if title else 14, 5))

    def button(parent, text, command, primary=False):
        return tk.Button(parent, text=text, command=command, relief='flat',
                         bg=accent if primary else '#30414e', fg=bg if primary else fg,
                         padx=12, pady=6, cursor='hand2', activebackground=accent)

    def field(text, row, initial, types=None):
        label(text, row)
        var = tk.StringVar(value=str(initial or ''))
        entry = tk.Entry(root, textvariable=var, width=63, relief='flat', bg=panel,
                         fg=fg, insertbackground=accent, font=('TkFixedFont', 10))
        entry.grid(row=row+1, column=0, sticky='ew', ipady=7)
        entry.xview_moveto(1)

        def browse():
            if types:
                path = filedialog.askopenfilename(parent=root, title=text, filetypes=types)
            else:
                path = filedialog.askdirectory(parent=root, title=text)
            if path:
                var.set(path)
                entry.xview_moveto(1)
        button(root, 'Browse…', browse).grid(row=row+1, column=1, padx=(9,0))
        return var

    label('Open animation', 0, True)
    game = field('Fallout 3 folder', 1, args.game)
    mesh = field('Weapon mesh  ·  .nif', 3, args.mesh, [('NetImmerse mesh', '*.nif *.NIF')])
    animation = field('Animation  ·  .kf or .vpc', 5, args.animation,
                      [('First-person animation', '*.kf *.KF *.vpc *.VPC')])

    def open_files(sample=False, empty=False):
        args.game = game.get().strip()
        args.animation = animation.get().strip()
        args.mesh = mesh.get().strip()
        args.sample, args.sample_empty = sample, empty
        root.configure(cursor='watch')
        root.update_idletasks()
        try:
            result.append(prepare(args))
        except Exception as exc:
            root.configure(cursor='')
            messagebox.showerror('Cannot open animation', str(exc) or type(exc).__name__, parent=root)
        else:
            root.destroy()

    buttons = tk.Frame(root, bg=bg)
    buttons.grid(row=7, columnspan=2, sticky='ew', pady=(18,0))
    button(buttons, 'Open files', open_files, True).pack(side='right')
    label('Samples', 8)
    samples = tk.Frame(root, bg=bg)
    samples.grid(row=9, columnspan=2, sticky='w')
    button(samples, 'Magazine swap', lambda: open_files(sample=True)).pack(side='left', padx=(0,9))
    button(samples, 'Empty reload', lambda: open_files(empty=True)).pack(side='left')
    root.bind('<Return>', lambda event: open_files())
    root.bind('<Escape>', lambda event: root.destroy())
    root.mainloop()
    if not result:
        raise SystemExit(0)
    return result[0]


def prepare(args):
    if not args.game:
        raise ValueError('Choose the Fallout 3 folder containing Data.')
    game = resolve(args.game)
    if game.name.lower() == 'data':
        game = game.parent
    for name in ('Fallout - Meshes.bsa', 'Fallout - Textures.bsa'):
        if not (game / 'Data' / name).is_file():
            raise ValueError(f'Missing {game / "Data" / name}')
    workspace = resolve(args.work_dir)
    if workspace.is_relative_to(game):
        raise ValueError('Choose a work folder outside the game directory.')
    sample = args.sample or args.sample_empty
    if sample:
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from sample.chinese import prepare_sample, kf_template
        animation, mesh = prepare_sample(game, workspace, empty=args.sample_empty)
    else:
        if not args.animation or not args.mesh:
            raise ValueError('Choose both an animation and a weapon mesh.')
        animation, mesh = resolve(args.animation), resolve(args.mesh)
    if animation.suffix.lower() not in ('.kf', '.vpc') or not animation.is_file():
        raise ValueError(f'Expected a .kf or .vpc animation at {animation}')
    if mesh.suffix.lower() != '.nif' or not mesh.is_file():
        raise ValueError(f'Expected a .nif mesh at {mesh}')

    from assets import read_nif, N
    from clip_preview import Clip, import_kf, stage
    with mesh.open('rb') as f:
        weapon = read_nif(f)
    if not weapon.roots or not isinstance(weapon.roots[0], N.NiNode):
        raise ValueError('The weapon NIF needs a NiNode root.')
    nodes, parents = {}, {}
    used = {b'Weapon', b'Camera1st', b'Bip01 Looking'}
    labels = {b'##Magazine':'Magazine', b'##Bolt':'Bolt', b'##Trigger':'Trigger',
              b'##MagRelease':'Magazine release'}

    def visit(node, parent=None):
        # Give anonymous groups and duplicate names unique editor identities.
        name = node.name
        if not name or name in used:
            name = f'Group {len(used)}'.encode()
            while name in used:
                name += b'_'
            node.name = name
        used.add(name)
        text = name.decode('utf-8', errors='replace')
        if parent is not None:
            parents[text] = parent
            label = labels.get(name, text)
            if label in nodes or label in ('Full rig', 'Model'):
                label = f'{label} ({len(nodes)+1})'
            nodes[label] = text
        for child in node.children:
            if isinstance(child, N.NiNode):
                visit(child, text)
    visit(weapon.roots[0])
    root = next((p.parent for p in mesh.parents if p.name.lower() == 'meshes'), mesh.parent)
    PROFILE.clear()
    PROFILE.update(game=game, archive_only=sample, animation_path=animation, mesh_path=mesh,
                   sample=sample, texture_root=root, weapon=weapon, mesh='__input__.nif',
                   label='Chinese Assault Rifle' if sample else mesh.stem[:23],
                   model_nodes={'Full rig':'', 'Model':'Weapon'}, extra_nodes=nodes,
                   visibility_parents=parents, visibility_nodes=list(nodes),
                   visibility_node='Magazine' if 'Magazine' in nodes else next(iter(nodes), None),
                   independent_model=True,
                   quick_nodes=['Left hand', 'Right hand', 'Model'] +
                               [n for n in ('Magazine', 'Bolt') if n in nodes])
    if sample:
        PROFILE['kf_template'] = kf_template(game)
    elif animation.suffix.lower() == '.kf':
        PROFILE['kf_template'] = animation
    # A failed import in the path dialog must not bind the next attempt to
    # the previous NIF, skeleton cache or list of editable nodes.
    for name in ('parts', 'viewport', 'freeze'):
        sys.modules.pop(name, None)
    if animation.suffix.lower() == '.kf':
        with animation.open('rb') as f:
            raw = import_kf(read_nif(f))
    else:
        raw = animation.read_bytes()
    clip = Clip(raw)
    from viewport import layout
    unknown = set(clip.names) - layout().keys()
    if unknown:
        raise ValueError('Missing animation nodes in this mesh or skeleton: ' +
                         ', '.join(n.decode(errors='replace') for n in sorted(unknown)))
    folder = stage(workspace, mesh, raw, clip, args.at_ms, PROFILE)
    return game / 'Data', folder, args


def configure():
    parser = argparse.ArgumentParser(description='ViewPose for Fallout 3', allow_abbrev=False)
    parser.add_argument('--game', default=os.environ.get('FALLOUT3_DIR'),
                        help='Folder containing Data, or set FALLOUT3_DIR')
    parser.add_argument('--animation', help='First-person Fallout 3 .kf or ViewPose .vpc')
    parser.add_argument('--mesh', help='Weapon .nif')
    samples = parser.add_mutually_exclusive_group()
    samples.add_argument('--sample', action='store_true', help='Chinese Assault Rifle magazine swap')
    samples.add_argument('--sample-empty', action='store_true', help='Chinese Assault Rifle empty reload')
    parser.add_argument('--work-dir', default=Path.home()/'Documents'/'ViewPose'/'Projects',
                        help='Folder for editable working copies')
    parser.add_argument('--at-ms', type=float, help='Initial playhead time in milliseconds')
    parser.add_argument('--stage-only', action='store_true', help='Prepare a working copy without a window')
    args = parser.parse_args()
    if args.sample or args.sample_empty:
        if args.mesh or args.animation:
            parser.error('Choose either a sample or an animation and mesh.')
    elif not args.animation and not args.mesh and not args.stage_only:
        return choose(args)
    try:
        result = prepare(args)
    except (OSError, ValueError, KeyError, IndexError, ImportError) as exc:
        parser.error(str(exc))
    if args.stage_only:
        print(result[1])
        raise SystemExit(0)
    return result
