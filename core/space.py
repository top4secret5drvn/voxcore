"""Sparse global-coordinate mapping. Empty cells have no stored entry."""

from collections.abc import MutableMapping

SIZE = 16


def split(p):
    return tuple(v // SIZE for v in p), tuple(v % SIZE for v in p)


def global_cell(chunk, local):
    return tuple(c * SIZE + i for c, i in zip(chunk, local))


class Space(MutableMapping):
    def __init__(self):
        self.chunks = {}
        self.count = 0

    def __getitem__(self, p):
        chunk, local = split(p)
        return self.chunks[chunk][local]

    def __setitem__(self, p, value):
        if not value:
            self.pop(p, None)
            return
        chunk, local = split(p)
        cells = self.chunks.setdefault(chunk, {})
        if local not in cells:
            self.count += 1
        cells[local] = value

    def __delitem__(self, p):
        chunk, local = split(p)
        cells = self.chunks[chunk]
        del cells[local]
        self.count -= 1
        if not cells:
            del self.chunks[chunk]

    def __iter__(self):
        for chunk, cells in self.chunks.items():
            for local in cells:
                yield global_cell(chunk, local)

    def __len__(self):
        return self.count
