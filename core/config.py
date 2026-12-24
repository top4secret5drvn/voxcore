import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMITS = ((-256, 255),) * 3

DEMO = ROOT / "world.json"
LARGE = ROOT / "maps" / "space.json"
DEFAULT_SAVE = ROOT / "saves" / "world.json"
QUEUE_SIZE = 256


def parse_args():
    ap = argparse.ArgumentParser(description="VoxCore 0.0.3 Space")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--world", type=Path)

    ap.add_argument("--large", action="store_true")
    ap.add_argument(
        "--bounds",
        type=int,
        nargs=6,
        metavar=("XMIN", "XMAX", "YMIN", "YMAX", "ZMIN", "ZMAX"),
    )
    args = ap.parse_args()
    args.demo = LARGE if args.large else DEMO
    args.world = args.world or DEFAULT_SAVE.with_name(args.demo.name)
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
