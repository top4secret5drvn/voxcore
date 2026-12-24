"""Compare default budget with a single unbounded pass over a pressure checkerboard."""

from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from core.gases import Mixture
from core.world import World


def run(side, width):
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "empty.json"
        path.write_text('{"blocks":[]}')
        w = World(path)
        a = w.air
        a.config["bounds"] = [[0, side - 1], [0, width - 1], [0, 9]]
        for p in product(range(side), range(width), range(10)):
            a.cells[p] = Mixture({"N2": 20 + 20 * (sum(p) % 2)})
            a.wake(p)
        a.initial = a.totals()
        print(len(a.cells), "cells", flush=True)
        for budget in (512, len(a.cells)):
            a.config["budget"] = budget
            start = perf_counter()
            a.step()
            print(
                budget,
                "budget",
                a.stats["links"],
                "links",
                round((perf_counter() - start) * 1000, 2),
                "ms",
                flush=True,
            )
            assert not a.diagnostics()["warning"]


if __name__ == "__main__":
    for dims in [(10, 10), (40, 25), (100, 100)]:
        run(*dims)
