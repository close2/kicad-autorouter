"""A search with a length bound loses no path within the bound, and stops sooner when there is none."""
import math
import os
import random
import sys
from array import array
from pathlib import Path

os.environ.setdefault("KICAD_AUTOROUTER_NO_REGISTER", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins"))

from autorouter.engine.native import astar  # noqa: E402
from autorouter.engine.native.grid import BLOCKED, Grid  # noqa: E402

SIZE = 40


def cells_long(grid, path):
    total = 0.0
    for a, b in zip(path, path[1:]):
        (_, x1, y1), (_, x2, y2) = grid.unpack(a), grid.unpack(b)
        total += math.sqrt(2) if x1 != x2 and y1 != y2 else 1.0
    return total


def search(grid, owners, sources, goals, bound):
    path = astar.route(grid, owners, bytearray(grid.plane), 1, sources, set(goals),
                       [grid.unpack(g)[1:] for g in goals], [True], 0, False, 1, 100_000, 0, max_length=bound)
    return path, astar.LAST["expansions"]


random.seed(7)
grid = Grid(0, 0, 100_000, SIZE, SIZE, 1)
found = refused = saved = 0
for _ in range(300):
    owners = array("i", [0]) * grid.size
    for cell in range(grid.size):
        if random.random() < 0.3:
            owners[cell] = BLOCKED
    pick = [grid.index(0, random.randrange(grid.w), random.randrange(grid.h)) for _ in range(4)]
    sources, goals = pick[:2], pick[2:]
    if set(sources) & set(goals):
        continue
    for cell in pick:
        owners[cell] = 0
    free, free_work = search(grid, owners, sources, goals, 0.0)
    if free is None:
        continue
    length = cells_long(grid, free)
    # a bound the free path just meets: the same cost is still found
    held, held_work = search(grid, owners, sources, goals, length)
    assert held is not None, "a path within the bound was lost"
    assert held_work <= free_work
    found += 1
    # a bound below the straight distance: nothing qualifies, nothing is wandered
    direct = min(max(abs(a[1] - b[1]), abs(a[2] - b[2])) for a in map(grid.unpack, sources) for b in map(grid.unpack, goals))
    if direct >= 2:
        none, none_work = search(grid, owners, sources, goals, 0.9 * direct)
        refused += none is None
        saved += free_work - none_work
assert found > 100 and refused > 20 and saved > 0
print(f"test_length_bound: {found} bounded searches kept their path, {refused} hopeless ones stopped early")
