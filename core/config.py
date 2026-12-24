import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMITS = ((-24, 24), (0, 24), (-24, 24))

DEMO = ROOT / "world.json"
DEFAULT_SAVE = ROOT / "saves" / "world.json"
QUEUE_SIZE = 256


def parse_args():
    ap = argparse.ArgumentParser(description="VoxCore 0.0.2 Foundation")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--world", type=Path, default=DEFAULT_SAVE)

    return ap.parse_args()


def valid_cell(p):
    return (
        isinstance(p, list)
        and len(p) == 3
        and all(type(v) is int and a <= v <= b for v, (a, b) in zip(p, LIMITS))
    )
