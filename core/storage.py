import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from .config import ATMOS, DEMO, LAB, LARGE, LIMITS, valid_cell
from .materials import MATERIALS
from .space import Space


def rows(blocks):
    return [[*p, v] for p, v in blocks.items()]


def load(path, limits=LIMITS, demo=DEMO):
    if path is not None and path.resolve() in (
        DEMO.resolve(),
        LARGE.resolve(),
        LAB.resolve(),
        ATMOS.resolve(),
    ):
        raise ValueError("Выберите файл сохранения, отличный от демонстрационной карты")
    source = path if path is not None and path.exists() else demo
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("blocks"), list):
        raise ValueError("Invalid world file")
    if data.get("format", 1) not in (1, 2, 3):
        raise ValueError("Неизвестная версия сохранения")
    blocks = Space()
    for row in data["blocks"]:
        if isinstance(row, list) and len(row) == 4:
            if not valid_cell(row[:3], limits):
                raise ValueError(f"Блок вне границ мира: {row[:3]}")
            v = row[3]
            if type(v) is int and v and v in MATERIALS:
                blocks[tuple(row[:3])] = v
    return blocks, int(data.get("revision", 0)), data


def save(path, blocks, revision, extra=None):
    path.parent.mkdir(parents=True, exist_ok=True)

    stream = NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    )
    tmp = Path(stream.name)
    try:
        with stream:
            json.dump(
                dict(revision=revision, blocks=rows(blocks), **(extra or {})),
                stream,
                separators=(",", ":"),
            )
        tmp.replace(path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
