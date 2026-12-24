import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from .config import DEMO, valid_cell
from .materials import MATERIALS


def rows(blocks):
    return [[*p, v] for p, v in blocks.items()]


def load(path):
    if path.resolve() == DEMO.resolve():
        raise ValueError("Выберите файл сохранения, отличный от демонстрационной карты")
    source = path if path.exists() else DEMO
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("blocks"), list):
        raise ValueError("Invalid world file")
    blocks = {}
    for row in data["blocks"]:
        if isinstance(row, list) and len(row) == 4 and valid_cell(row[:3]):
            v = row[3]
            if type(v) is int and v and v in MATERIALS:
                blocks[tuple(row[:3])] = v
    return blocks, int(data.get("revision", 0))


def save(path, blocks, revision):
    path.parent.mkdir(parents=True, exist_ok=True)

    stream = NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    )
    tmp = Path(stream.name)
    try:
        with stream:
            json.dump(
                dict(revision=revision, blocks=rows(blocks)),
                stream,
                separators=(",", ":"),
            )
        tmp.replace(path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
