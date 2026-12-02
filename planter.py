"""Cellular automaton planter generator: a black perforated sleeve and a plain white liner.

The sleeve is a tube with a floor. Every cell of a 1D cellular automaton is mapped onto
its surface (one generation per row, wrapping around the circumference). Cells in the
"hole" state are cut through the wall, so the white liner that sits inside shows through.

Each hole is inset from its cell boundary by half the web width, so the remaining
material is always a connected lattice: no corner-only contacts and no floating islands,
whatever rule or initial state is used.

Usage:
    python planter.py --rule 30 --seed 0
    python planter.py --help
"""

from __future__ import annotations

import argparse
import math
import struct
import time
from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np
from manifold3d import Manifold, OpType


@dataclass
class Params:
    # Cellular automaton
    rule: int = 30  # 0-255
    seed: int = 0  # RNG seed for the random initial row
    init: str = "random"  # random | single | alternating
    hole_state: int = 0  # cells in this state become holes (0 -> classic black-on-white look)

    # Overall size of the sleeve (outside dimensions)
    diameter: float = 120.0
    height: float = 100.0

    # Pattern
    cell_size: float = 4.0  # target cell size; adjusted so a whole number of cells wraps the circumference
    web: float = 1.0  # minimum width of material between holes (aim for >= 2 extrusion widths)
    groove: float = 1.0  # width of the V-groove marking cell boundaries (0 = none); matching web keeps tiles and holes the same size
    groove_edges: str = "all"  # all = groove every cell edge; solid = only edges between two solid cells
    groove_depth: float = 0.5  # depth of that groove (width/2 gives 45 degree sides, which print cleanly)

    # Sleeve (black)
    wall: float = 2.0  # sleeve wall thickness
    floor: float = 2.0  # sleeve floor thickness (0 for an open tube)
    floor_hole: float = 30.0  # drain hole diameter in the sleeve floor (0 for none)
    band_bottom: float = 4.0  # solid band at the bottom (measured above the floor)
    band_top: float = 3.0  # minimum solid band at the top rim

    # Liner (white)
    clearance: float = 0.4  # radial gap between liner and sleeve
    liner_wall: float = 1.6
    liner_base: float = 2.0
    liner_drain: float = 20.0  # drain hole in the liner base (0 for none)
    liner_proud: float = 0.0  # how far the liner rim sits above the sleeve rim

    out_dir: str = "out"


def run_ca(rule: int, cells: int, rows: int, init: str, seed: int) -> np.ndarray:
    """Return a (rows, cells) uint8 grid; row 0 is the initial state, wrapping horizontally."""
    lookup = np.array([(rule >> i) & 1 for i in range(8)], dtype=np.uint8)
    grid = np.zeros((rows, cells), dtype=np.uint8)
    if init == "random":
        grid[0] = np.random.default_rng(seed).integers(0, 2, cells, dtype=np.uint8)
    elif init == "single":
        grid[0, cells // 2] = 1
    elif init == "alternating":
        grid[0] = np.arange(cells) % 2
    else:
        raise ValueError(f"unknown init: {init}")
    for t in range(1, rows):
        prev = grid[t - 1]
        idx = (np.roll(prev, 1) << 2) | (prev << 1) | np.roll(prev, -1)
        grid[t] = lookup[idx]
    return grid


def tube(r_out: float, r_in: float, h: float, segments: int) -> Manifold:
    outer = Manifold.cylinder(h, r_out, r_out, circular_segments=segments)
    if r_in <= 0:
        return outer
    inner = Manifold.cylinder(h + 2, r_in, r_in, circular_segments=segments).translate((0, 0, -1))
    return outer - inner


def wedge(r0: float, r1: float, a0: float, a1: float, z0: float, z1: float) -> Manifold:
    """Convex radial wedge between radii r0..r1, angles a0..a1 (radians), heights z0..z1."""
    pts = [
        (r * math.cos(a), r * math.sin(a), z)
        for r in (r0, r1)
        for a in (a0, a1)
        for z in (z0, z1)
    ]
    return Manifold.hull_points(pts)


def v_groove_vertical(r: float, a: float, half: float, depth: float, z0: float, z1: float) -> Manifold:
    """V-groove cut into the outer surface at radius r along angle a, from z0 to z1."""
    eps = 0.5
    ha = half / r
    hb = (half + eps * half / depth) / r  # widen the V past the surface so it cuts cleanly
    pts = [(rr * math.cos(aa), rr * math.sin(aa), z)
           for rr, aa in ((r - depth, a), (r + eps, a - hb), (r + eps, a + hb))
           for z in (z0, z1)]
    return Manifold.hull_points(pts)


def v_groove_horizontal(r: float, z: float, half: float, depth: float, a0: float, a1: float) -> Manifold:
    """V-groove cut into the outer surface at height z, from angle a0 to a1."""
    eps = 0.5
    hb = half + eps * half / depth
    pts = [(rr * math.cos(aa), rr * math.sin(aa), zz)
           for rr, zz in ((r - depth, z), (r + eps, z - hb), (r + eps, z + hb))
           for aa in (a0, a1)]
    return Manifold.hull_points(pts)


def groove_segments(solid: np.ndarray, edges: str = "all"):
    """Cell boundaries to groove: every edge ("all"), or only where both sides are solid ("solid").

    Returns (vertical, horizontal): vertical as (row, col) for the boundary on the left of
    cell (row, col); horizontal as (row, col) for the boundary below cell (row, col), where
    row == rows means the top edge. Outside the pattern (the solid bands) counts as solid.
    """
    rows, cells = solid.shape
    if edges == "all":
        return np.argwhere(np.ones((rows, cells), bool)), np.argwhere(np.ones((rows + 1, cells), bool))
    if edges != "solid":
        raise ValueError(f"unknown groove_edges: {edges}")
    vertical = np.argwhere(solid & np.roll(solid, 1, axis=1))
    padded = np.vstack([np.ones((1, cells), bool), solid, np.ones((1, cells), bool)])
    horizontal = np.argwhere(padded[1:] & padded[:-1])
    return vertical, horizontal


def layout(p: Params):
    """Work out the cell grid so cells are square at the outer surface."""
    r_out = p.diameter / 2
    cells = max(3, round(2 * math.pi * r_out / p.cell_size))
    cell_w = 2 * math.pi * r_out / cells
    cell_h = cell_w
    pattern_z0 = p.floor + p.band_bottom
    rows = int((p.height - pattern_z0 - p.band_top) // cell_h)
    if rows < 1:
        raise ValueError("height too small for one row of cells")
    return cells, rows, cell_w, cell_h, pattern_z0


def build_sleeve(p: Params, grid: np.ndarray, cell_h: float, pattern_z0: float) -> Manifold:
    rows, cells = grid.shape
    r_out = p.diameter / 2
    r_in = r_out - p.wall
    segments = cells * 4  # facet boundaries line up with the cell grid

    body = tube(r_out, r_in, p.height, segments)
    if p.floor > 0:
        floor = Manifold.cylinder(p.floor, r_out, r_out, circular_segments=segments)
        if p.floor_hole > 0:
            floor -= Manifold.cylinder(p.floor + 2, p.floor_hole / 2, p.floor_hole / 2, circular_segments=128).translate((0, 0, -1))
        body += floor

    # Angular inset chosen at the inner radius, where webs between holes are narrowest.
    dtheta = 2 * math.pi / cells
    inset_a = (p.web / 2) / r_in
    inset_z = p.web / 2
    if inset_a * 2 >= dtheta or p.web >= cell_h:
        raise ValueError("web is too wide for the cell size")

    eps = 0.5
    holes = []
    for row, col in zip(*np.nonzero(grid == p.hole_state)):
        a0 = col * dtheta + inset_a
        a1 = (col + 1) * dtheta - inset_a
        z0 = pattern_z0 + row * cell_h + inset_z
        z1 = pattern_z0 + (row + 1) * cell_h - inset_z
        holes.append(wedge(r_in - eps, r_out + eps, a0, a1, z0, z1))
    cutters = [Manifold.compose(holes)] if holes else []  # holes never touch, so compose is safe

    if p.groove > 0:
        if p.groove_depth >= p.wall:
            raise ValueError("groove is deeper than the wall")
        half = p.groove / 2
        vertical, horizontal = groove_segments(grid != p.hole_state, p.groove_edges)
        for row, col in vertical:
            z0 = pattern_z0 + row * cell_h
            cutters.append(v_groove_vertical(r_out, col * dtheta, half, p.groove_depth, z0, z0 + cell_h))
        for row, col in horizontal:
            z = pattern_z0 + row * cell_h
            cutters.append(v_groove_horizontal(r_out, z, half, p.groove_depth, col * dtheta, (col + 1) * dtheta))

    if cutters:
        # grooves overlap each other where they cross, so let manifold resolve them in one batch
        body = Manifold.batch_boolean([body, *cutters], OpType.Subtract)
    return body


def build_liner(p: Params) -> Manifold:
    r_out = p.diameter / 2 - p.wall - p.clearance
    h = p.height - p.floor + p.liner_proud
    liner = Manifold.cylinder(h, r_out, r_out, circular_segments=256)
    cavity = Manifold.cylinder(h, r_out - p.liner_wall, r_out - p.liner_wall, circular_segments=256)
    liner -= cavity.translate((0, 0, p.liner_base))
    if p.liner_drain > 0:
        d = p.liner_drain / 2
        liner -= Manifold.cylinder(p.liner_base + 2, d, d, circular_segments=128).translate((0, 0, -1))
    return liner


def write_stl(m: Manifold, path: Path) -> None:
    mesh = m.to_mesh()
    v = np.asarray(mesh.vert_properties, dtype=np.float32)[:, :3]
    t = np.asarray(mesh.tri_verts, dtype=np.int64)
    tri = v[t]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    rec = np.zeros(len(t), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = n, tri
    with open(path, "wb") as f:
        f.write(b"cellular automaton planter".ljust(80, b"\0"))
        f.write(struct.pack("<I", len(t)))
        f.write(rec.tobytes())


def save_preview(grid: np.ndarray, p: Params, path: Path) -> None:
    """Unrolled pattern as the sleeve will look: black material, white where holes are."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed; skipping preview")
        return
    px = 12  # pixels per cell
    rows, cells = grid.shape
    solid = grid != p.hole_state
    hole = np.kron(~solid, np.ones((px, px), bool))
    img = np.where(hole, 1.0, 0.0)
    # draw the hole insets and grooves roughly to scale
    w = max(1, round(px * p.web / 2 / (p.diameter * math.pi / cells)))
    cell_mask = np.zeros((px, px), bool)
    cell_mask[:w, :] = cell_mask[-w:, :] = cell_mask[:, :w] = cell_mask[:, -w:] = True
    img[hole & np.tile(cell_mask, (rows, cells))] = 0.0
    if p.groove > 0:
        vertical, horizontal = groove_segments(solid, p.groove_edges)
        for row, col in vertical:
            img[row * px:(row + 1) * px, col * px] = 0.6
        for row, col in horizontal:
            r = min(row * px, rows * px - 1)
            img[r, col * px:(col + 1) * px] = 0.6
    img = img[::-1]  # bottom row at the bottom
    fig, ax = plt.subplots(figsize=(12, 12 * img.shape[0] / img.shape[1] + 0.6))
    ax.imshow(img, cmap="gray", vmin=0, vmax=1, interpolation="nearest")
    ax.set_title(f"Rule {p.rule}, seed {p.seed}, {grid.shape[1]} x {grid.shape[0]} cells (unrolled sleeve)")
    ax.axis("off")
    fig.savefig(path, dpi=120, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    defaults = Params()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for f in fields(Params):
        val = getattr(defaults, f.name)
        ap.add_argument(f"--{f.name.replace('_', '-')}", type=type(val), default=val)
    p = Params(**vars(ap.parse_args()))

    start = time.time()
    cells, rows, cell_w, cell_h, pattern_z0 = layout(p)
    grid = run_ca(p.rule, cells, rows, p.init, p.seed)
    n_holes = int((grid == p.hole_state).sum())
    print(f"{cells} cells around x {rows} generations, cell {cell_w:.2f} mm, {n_holes} holes")

    sleeve = build_sleeve(p, grid, cell_h, pattern_z0)
    liner = build_liner(p)

    out = Path(p.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"D{p.diameter:g}H{p.height:g}-C{cells}-R{p.rule}-S{p.seed}"
    write_stl(sleeve, out / f"sleeve-{stem}.stl")
    write_stl(liner, out / f"liner-{stem}.stl")
    save_preview(grid, p, out / f"pattern-{stem}.png")
    for name, m in (("sleeve", sleeve), ("liner", liner)):
        print(f"{name}: {m.num_tri()} triangles, status {m.status().name}, genus {m.genus()}")
    print(f"wrote {out}/*-{stem}.* in {time.time() - start:.1f}s")


if __name__ == "__main__":
    main()
