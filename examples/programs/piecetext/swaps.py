"""Track names and bytes independently, including when replaying the JSON."""
import json
from pathlib import Path
import shutil
import tempfile

from check import HERE, emit
from family import Family
from restart import script
from review import decode_generation

OLD = {1: b"A\n", 2: b"B\n", 3: b"!"}
NEW = {1: "α\n".encode(), 2: "β\n".encode(), 3: b"!"}
NAMES = {"a": 1, "b": 2, ".pt-move-0": 3}
SWAP = ("b", "a")
KEYS = " 1 2 1 2 2 1"


def args(targets):
    return "review.json " + " ".join(targets) + KEYS


def names_after(targets):
    return {targets[0]: 1, targets[1]: 2, ".pt-move-0": 3}


def check_wire(path, targets, old, new):
    names, content = NAMES.copy(), old.copy()
    rows = json.loads(path.read_bytes())["documentChanges"]
    moves, edits = rows[:-2], rows[-2:]
    assert len(moves) == (3 if targets == SWAP else 2)
    if targets == SWAP:
        assert moves[0]["newUri"] == "file:///.pt-move-1"
    for move in moves:
        src, dst = [move[key].removeprefix("file:///") for key in ("oldUri", "newUri")]
        assert move == dict(kind="rename", oldUri="file:///"+src, newUri="file:///"+dst)
        assert dst not in names
        names[dst] = names.pop(src)
    assert names == names_after(targets)
    for target, row in zip(targets, edits):
        i = names[target]
        assert row["textDocument"] == dict(uri="file:///"+target, version=2)
        expected = []
        lines = content[i].splitlines(keepends=True)
        for n, line in enumerate(new[i].splitlines(keepends=True)):
            if lines[n] != line:
                expected.append(dict(range=dict(start=dict(line=n, character=0),
                                                end=dict(line=n+1, character=0)),
                                     newText=line.decode()))
        assert expected == row["edits"]
        for edit in reversed(row["edits"]):
            span = edit["range"]
            lines[span["start"]["line"]:span["end"]["line"]] = [edit["newText"].encode()]
        content[i] = b"".join(lines)
    assert content == new


def observe(f, names):
    for name, i in names.items():
        f.check("open " + name, f"open duplicate {i}", True)


def setup(tree, src, old=OLD, new=NEW, budget=None):
    files = {name: old[i].decode() for name, i in NAMES.items()}
    f = Family(tree, files)
    if budget:
        f.check(f"budget 128 {budget}", f"128 {budget}")
    for name, i in NAMES.items():
        (src / name).write_bytes(old[i])
        f.open(name)
        if i < 3:
            f.docs[i].batch([(0, len(old[i]), new[i].decode())])
            f.update(i)
            f.docs[i].travel()
            f.update(i)
    return f


def accepted(f, targets, new=NEW):
    for i in (1, 2):
        doc = f.docs[i]
        doc.batch([(0, len(doc.text.encode()), new[i].decode())])
        f.version[i] += 1
    f.check("accept2 " + args(targets), sum(map(len, new.values())))
    observe(f, names_after(targets))


def exercise(suite, tree, targets, ir, budget=7, count=None):
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        src, dest = Path(folder)/"src", Path(folder)/"dest"
        src.mkdir()
        dest.mkdir()
        old, new = OLD.copy(), NEW.copy()
        if count:
            for i, n in [(1, 32), (2, count)]:
                old[i], new[i] = (b"A\n-\n"*n, b"Y\n-\n"*n)
        f = setup(tree, src, old, new, None if count else budget)
        if targets == SWAP and not count:
            for pair, why in [("c .pt-move-0", "occupied 3"), ("c c", "duplicate 3"),
                              ("c ../x", "name 3"), ("a d", "occupied 1")]:
                for cmd in ("moveoffer2", "accept2"):
                    f.check(f"{cmd} fail {pair}" + KEYS, f"{cmd} {why}", True)
            observe(f, NAMES)
        if count == 33:
            for cmd in ("moveoffer2", "accept2"):
                f.check(cmd+" "+args(targets), cmd+" ranges 65", True)
            observe(f, NAMES)
        else:
            f.check("moveoffer2 " + args(targets), 2)
            if budget == 6:
                f.check("accept2 " + args(targets), "accept2 aggregate 7", True)
                observe(f, NAMES)
            else:
                accepted(f, targets, new)
        suite.run(src, dest, script(f.commands), f.expected, ir)
        assert not (dest/"fail").exists()
        if count == 33:
            assert not list(dest.iterdir())
        else:
            check_wire(dest/"review.json", targets, old, new)


def plan(suite, tree):
    for targets in [SWAP, ("c", "d"), ("b", "c"), ("c", "a")]:
        exercise(suite, tree, targets, suite.ir)
    exercise(suite, tree, SWAP, suite.ir, budget=6)
    for count in (32, 33):
        exercise(suite, tree, SWAP, suite.ir, count=count)
    scratch = suite.root / "overwrite"
    scratch.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copy(path, scratch)
    offer = scratch / "offer.vva"
    src = offer.read_text()
    key = "let review = &entry.review;"
    assert src.count(key) == 1
    # Look up source two after installing the first proposal at its destination.
    offer.write_text(src.replace(key, """let review = if entry.slot != slots[0].slot
            && space.docs[entry.slot].name.as_str() == w[2] {
            &slots[0].review
        } else { &entry.review };"""))
    wrong = emit(scratch)
    exercise(suite, tree, ("c", "d"), wrong)
    try:
        exercise(suite, tree, SWAP, wrong)
    except AssertionError as exc:
        _, cmd, want, got = exc.args[0]
        assert cmd == b"family" and want.count("ceb20a") == 1
        assert got == want.replace("ceb20a", "ceb10a") and got.count("ceb10a") == 2, exc
        print(suite.engine, "disjoint passed, swap duplicated alpha", got)
    else:
        raise AssertionError("sequential overwrite escaped")


def image(f, names, raw, serial):
    docs = {}
    for name, i in names.items():
        doc = f.docs[i]
        rows = [(0, OLD[i], [])]
        if i != 3:
            rows.append((0, NEW[i], []))
            if serial >= 2:
                rows.append((0, NEW[i], []))
        docs[name.encode()] = (i, f.version[i], doc.current, rows, [])
    assert decode_generation(raw) == (serial, docs)


def resume(f, serial, names):
    f.commands = ["workspace/1"]
    f.expected = []
    f.check("recover", serial)
    observe(f, names)


def recover(suite, tree):
    from continuation import barriers, interrupt
    from review import loss_states
    import copy
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        src, dest = root/"src", root/"base"
        src.mkdir()
        dest.mkdir()
        old = setup(tree, src)
        old.check("moveoffer2 " + args(SWAP), 2)
        old.check("checkpoint", 1)
        suite.run(src, dest, script(old.commands), old.expected)
        check_wire(dest/"review.json", SWAP, OLD, NEW)
        first = (dest/".pt-odd").read_bytes()
        image(old, NAMES, first, 1)
        new = copy.deepcopy(old)
        accepted(new, SWAP)
        names = names_after(SWAP)
        command = "accept2 " + args(SWAP)
        ir = barriers(root)
        for cut in ("before", "after"):
            out = root/cut
            shutil.copytree(dest, out)
            interrupt(suite, ir, src, out, cut, command)
            after = cut == "after"
            assert (out/".pt-odd").read_bytes() == first
            assert (out/".pt-even").exists() == after
            second = (out/(".pt-even" if after else ".pt-staging")).read_bytes()
            image(new, names, second, 2)
            assert loss_states("rename" if after else "file", first, second) == (
                {1, 2} if after else {1})
            f = copy.deepcopy(new if after else old)
            resume(f, 2 if after else 1, names if after else NAMES)
            if not after:
                accepted(f, SWAP)
                f.check("checkpoint", 2)
            f.check(command, "accept2 version 2", True)
            observe(f, names)
            suite.run(src, out, script(f.commands), f.expected, retired=(".pt-staging",))
            assert not (out/".pt-staging").exists()
            image(f, names, (out/".pt-even").read_bytes(), 2)
            resume(f, 2, names)
            f.check(command, "accept2 version 2", True)
            observe(f, names)
            for i in (1, 2):
                f.docs[i].travel()
                f.update(i)
                observe(f, names)
            f.check("checkpoint", 3)
            suite.run(src, out, script(f.commands), f.expected, retired=(".pt-odd",))
            image(f, names, (out/".pt-odd").read_bytes(), 3)
            resume(f, 3, names)
            suite.run(src, out, script(f.commands), f.expected)
        print(suite.engine, "both SIGKILL cuts, replay once, stale retry and persistent undo")
