"""Find a shortest resend sequence by trying every subset on small stalls."""
from itertools import combinations

from oracle import Model, archive, command


def peels(unknown):
    while unknown:
        leaves = set()
        for block in unknown:
            if any(sum(p[i] == block[i] for p in unknown) == 1 for i in (0, 1)):
                leaves.add(block)
        if not leaves:
            return False
        unknown = unknown - leaves
    return True


def minimum(blocks):
    for count in range(1, len(blocks) + 1):
        for group in combinations(sorted(blocks), count):
            if peels(blocks.difference(group)):
                return group
    raise AssertionError(blocks)


def replay(data, cols, width, lost):
    frame = archive(data, cols, width, lost)
    model = Model(frame)
    source = command(frame, "ask 4 rotate")
    while True:
        model.restore(False)
        if model.log[-1].startswith("file "):
            assert model.log[-1] == "file " + data.hex()
            return source, model.text()
        assert model.log[-1].startswith("missing ")
        unknown = {p for p, block in model.cells.items() if block is None}
        needed = minimum(unknown)
        model.log.append("ask" + "".join(f" {r} {c}" for r, c in needed))
        r, c = needed[0]
        start = (r * cols + c) * width
        block = data[start:start+width].ljust(width, b"\x00")
        model.cells[r, c] = block
        source += f"U {r} {c} {block.hex()}\n"


def plans():
    for mask in range(64):
        yield replay(b"ABCDEF", 3, 1, [i for i in range(6) if mask & (1 << i)])
    yield replay(b"ABC", 2, 1, range(4))
    yield replay(bytes(range(97)), 3, 16, range(9))
    yield replay(bytes(range(16)), 4, 1, [0, 1, 4, 5, 10, 11, 14, 15])
    yield replay(bytes(range(16)), 4, 1, [0, 1, 4, 5, 6, 10, 11, 14, 15])
