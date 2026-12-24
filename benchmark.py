"""Run 60 fixed ticks without clients, rendering or disk writes."""

from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

from core.physics import box
from core.world import World


def run(count):
    with TemporaryDirectory() as folder:
        path = Path(folder) / "bench.json"
        path.write_text('{"blocks":[]}')
        w = World(path)
        for i in range(count):
            x, z = 3 * (i % 32), 3 * (i // 32)
            w.blocks[x, 0, z] = 1
            e = box((x + 0.5, 4, z + 0.5))
            w.entities[e["id"]] = e
        samples = []
        for _ in range(60):
            w.sim.step()
            samples.append(w.stats["ms"])
        print(
            count,
            "mean %.3f ms, p95 %.3f ms, max %.3f ms"
            % (mean(samples), sorted(samples)[56], max(samples)),
        )


if __name__ == "__main__":
    for n in (10, 100, 1000):
        run(n)
