from history_check import RUNS, saved
from season_check import compare, decode, levels, trace


def show(runs, i):
    key, a, b = runs[i-1]
    return [f"attempt {i} {key}"] + trace(levels()[key][2], decode(a, b))[1]


def edits(run, root):
    runs = RUNS + [(11, "5026", "0000"), (11, "5226", "0010"),
                   (11, "5026", "0010"), (11, "5226", "0010"), (11, "5226", "4200")]
    commands = ["patch 10 1 0 2 0", "patch 11 1 1 3 1", "splice 12 10 11",
                "branch 13 12 1 226 010", "patch 14 1 1 1 42"]
    compare(run(root, commands), sum((show(runs, i) for i in range(10, 15)), []))
    file = root / "campaign"
    original = saved(runs)[0]
    assert file.read_text() == original
    compare(run(root, ["patch 15 1 0 4 22", "splice 15 1 4", "splice 15 1 3",
                       "branch 15 1 4 0 0", "patch 15 1 1 1 c"]),
            ["E patch 4 span", "E branch 2 level", "E splice 3 sync",
             "E branch 2 past-end", "E patch 5 order"])
    assert file.read_text() == original
    for left, right, prefix, best in [(1, 10, 1, 1), (12, 13, 1, 2), (1, 11, 2, 0), (11, 13, 4, 0),
                                         (14, 1, 0, 2), (10, 3, 0, 1)]:
        key, x, y = runs[left-1]
        common = trace(levels()[key][2], decode(x, y)[:prefix])[0].record()
        expected = [f"compare {best} {prefix} {common}"] + show(runs, left) + show(runs, right)
        compare(run(root, [f"compare {left} {right}"]), expected)
    print("editor 5 branches, 5 refused edits, 6 comparisons")
