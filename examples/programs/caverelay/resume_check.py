from itertools import product

from season_check import SOURCE, compare, levels, trace, decode
from plan_check import exhaustive


def snapshot(args, head):
    key, a, b, depth, _, _, x, y = args.split()
    initial = trace(levels()[int(key)][2], decode(a, b))[0]
    lines = [str(head), f"frontier1 {len(SOURCE)}", SOURCE, "request " + args, "root " + initial.record()]
    queue, seen = [initial], {initial.record()}
    for index in range(head):
        state = queue[index]
        i = state.time - initial.time
        for l, r in sorted(product(state.actions(0), state.actions(1))):
            if x[i] not in ('?', format(l, 'x')) or y[i] not in ('?', format(r, 'x')):
                continue
            child = state.advance((l, r))[0]
            assert child.status != 1
            if i + 1 < int(depth) and not child.status and child.record() not in seen:
                lines.append(f"via {index} {l} {r} {child.record()}")
                queue.append(child)
                seen.add(child.record())
    lines.append(f"end {len(queue)}")
    return "\n".join(lines) + "\n", f"paused {head} {len(queue)}"


def interruptions(run, root):
    args = "11 5 0 3 64 100 ?26 ?00"
    win = exhaustive("plan " + args)[0]
    assert win.startswith("win 226 000 ")
    file = root / "frontier"
    for width in [1, 2]:
        compare(run(root, ["plan " + args], width), [win])
        for head in (0, 1, 3):
            expected, reply = snapshot(args, head)
            compare(run(root, [f"pause {args} {head}"], width), [reply])
            assert file.read_text() == expected
            compare(run(root, ["resume " + args], 3 - width), [win])
    mismatch = ["E resume 0 mismatch"]
    for before, after in [("5 0", "0 0"), ("?00", "000")]:
        compare(run(root, ["resume " + args.replace(before, after)]), mismatch)
    file.write_text(expected.replace("via 0 ", "via 9 ", 1))
    compare(run(root, ["resume " + args]), mismatch)
    file.write_text(expected)
    pack = root / "pack"
    pack.write_text(SOURCE.replace("0020 1000", "3020 1000", 1))
    compare(run(root, ["resume " + args]), mismatch)
    pack.write_text(SOURCE)
    compare(run(root, ["pause " + args.replace("64 100", "64 1") + " 3"]), ["cut 1"])
    assert file.read_text() == expected
    print("resume 6 checkpoints across widths, 4 refusals, cut preserved")
