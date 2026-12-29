"""Enumerate all binary originals compatible with each observed 2 x 3 grid."""
from itertools import product

from oracle import Model, archive, command


def signature(data):
    return tuple(sum(group) % 2 for group in
                 [data[:3], data[3:], data[0::3], data[1::3], data[2::3]])


def population(start=0, stop=64):
    universe = [bytes(bits) for bits in product((0, 1), repeat=6)]
    checks = {grid: signature(grid) for grid in universe}
    unique = several = 0
    frames, answers = [], []
    for data in universe[start:stop]:
        for mask in range(64):
            lost = {i for i in range(6) if mask & (1 << i)}
            surviving = set(range(6)) - lost
            options = [a for a in universe if checks[a] == checks[data] and
                       all(a[i] == data[i] for i in surviving)]
            assert data in options
            frame = archive(data, 3, 1, lost)
            model = Model(frame)
            # Check every intermediate value against every possible original.
            expected = model.restore(options=options, audit=True)
            if len(options) == 1:
                unique += 1
                assert expected.endswith("file " + data.hex() + "\n")
            else:
                several += 1
                assert model.log[-1].startswith("missing ") and "file " not in expected
            frames.append(command(frame, "audit 4 rotate"))
            answers.append(expected)
    assert unique == (stop - start) * 54 and several == (stop - start) * 10
    return "".join(frames), "".join(answers), unique, several
