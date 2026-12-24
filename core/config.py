import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMITS = ((-256, 255),) * 3

DEMO = ROOT / "world.json"
LARGE = ROOT / "maps" / "space.json"
ATMOS = ROOT / "maps" / "atmos.json"
LAB = ROOT / "maps" / "matter.json"
DEFAULT_SAVE = ROOT / "saves" / "world.json"
QUEUE_SIZE = 256


def parse_args():
    ap = argparse.ArgumentParser(description="VoxCore 0.0.5 Atmos")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--world", type=Path)

    group = ap.add_mutually_exclusive_group()
    group.add_argument("--atmos", action="store_true")
    ap.add_argument("--air-budget", type=int, choices=range(1, 100001), metavar="CELLS")
    ap.add_argument("--air-hz", type=int, choices=range(1, 6))
    ap.add_argument("--boundary", choices=("closed", "vacuum", "ambient"))
    ap.add_argument("--no-wind", action="store_true")
    ap.add_argument("--no-stress", action="store_true")
    group.add_argument("--scenario", choices=("breach", "thermal", "pump"))
    group.add_argument("--lab", action="store_true")
    ap.add_argument("--hz", type=int, choices=range(5, 121), metavar="TPS")
    ap.add_argument("--network", type=int, choices=range(1, 61), metavar="RATE")
    ap.add_argument("--gravity", nargs=3, type=float)
    group.add_argument("--open-lab", action="store_true")
    ap.add_argument("--players", action="store_true")
    group.add_argument("--large", action="store_true")
    ap.add_argument(
        "--bounds",
        type=int,
        nargs=6,
        metavar=("XMIN", "XMAX", "YMIN", "YMAX", "ZMIN", "ZMAX"),
    )
    args = ap.parse_args()
    if args.open_lab and args.world:
        ap.error("--open-lab запускает временный мир без --world")
    if args.open_lab and args.players:
        ap.error("--open-lab требует разрешения редактора")
    args.demo = (
        ATMOS
        if args.atmos or args.scenario
        else LAB
        if args.lab
        else LARGE
        if args.large
        else DEMO
    )
    name = args.scenario + ".json" if args.scenario else args.demo.name
    args.world = args.world or DEFAULT_SAVE.with_name(name)
    b = args.bounds
    args.limits = tuple(zip(b[::2], b[1::2])) if b else LIMITS
    if any(a > b for a, b in args.limits):
        ap.error("Минимальная координата превышает максимальную")
    return args


def valid_cell(p, limits=LIMITS):
    return (
        isinstance(p, list)
        and len(p) == 3
        and all(type(v) is int and a <= v <= b for v, (a, b) in zip(p, limits))
    )
