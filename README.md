# Cellular Automaton Planter

This planter or vase is a 1D cellular automaton, fully parametric and intended for 3D printing. 

## The Cellular automaton and 256 rules

Each ring on the vase represents a generation of the automaton. 
Each cell can be active or inactive, and the state at the next generation is determine by the states of a given cell and its
two neighbours and the transition rule that you decide. These 3 cells can therefore be in one of 8 ($2^3$) states.

Representing inactive as 0, and active as 1, the states are: `000, 001, 010, 011, 100, 101, 110` and `111`.

For each state of 3 cells, you can decide on a rule to apply to determine the subsequent state of the given cell - e.g. state 110 produces state 0 or 1.

For example, consider the following transition behaviours:

```
input state -> output state
111 -> 0
110 -> 0
101 -> 0
100 -> 1
011 -> 1
010 -> 1
001 -> 1 
000 -> 0
```

This means you can encode the rules for each state as a binary string of length 8, e.g. `00011110`, which is 30 in base 10, so we consider this Rule 30.

Given there are 8 states, and 2 possible transition rules for each cell, there are 256 ($2^8$) different rules. You can explore these further at my demo [here](https://jsinkers.github.io/conway/rule.html).

You can think of the cellular automaton like a toy world with a law of physics which acts simply and locally, but produces complex behaviours at a large scale as the system evolves over time. Note that the rule applies globally, i.e. the same law of physics applies throughout the world. 

In different rules we can find:
- chaotic behaviour, i.e. a small deviations in the initial state produces rapid divergence in later states
- aperiodic behaviour, i.e. the pattern observed never repeats
- oscillations
- steady states

## Design

The planter is printed as two single-colour parts, so no filament changes are needed:

- **Sleeve** (e.g. black): a tube with a floor. Each ring of cells is one generation of the automaton.
  Cells in the `hole_state` are cut through the wall.
- **Liner** (e.g. white): a plain cup that sits loosely inside the sleeve and shows through the holes.

Each hole is inset from its cell by half the `web` width. The material that is left is always one
connected lattice, whatever the rule: there are no corner-only joins and no loose islands.

## Generating a model

Requires Python 3 with `numpy` and `manifold3d` (`matplotlib` is optional, for the pattern preview):

```
pip install -r requirements.txt
python planter.py --rule 30 --seed 0
```

This writes `out/sleeve-*.stl`, `out/liner-*.stl` and `out/pattern-*.png` in a couple of seconds.
Run `python planter.py --help` to see all parameters (size, cell size, web width, clearance, etc.).

Tips:
- `--cell-size` trades detail for printability; smaller cells give more generations (more pattern
  development) but need a thinner `--web`. Keep `--web` at 2 or more extrusion widths.
- `--groove` / `--groove-depth` set the V-groove along every cell edge (`--groove 0` turns it off;
  `--groove-edges solid` grooves only edges between two solid cells).
- `--hole-state 1` inverts the pattern (white cells on black instead of black on white).
- Print the sleeve upright; the top edge of each hole is a short bridge.
- Suggested rules: 30, 45, 54, 60, 62, 73, 90, 94, 102, 105, 106, 110, 122, 126, 150, 158, 182.

## Legacy FreeCAD macro

`ca-planter.FCMacro` is the original single-part version (raised cells on a solid pot). It needs
FreeCAD with the Curves Workbench and takes ~1 hr to run.
