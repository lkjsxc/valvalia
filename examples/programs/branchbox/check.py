"""Run from the worktree root. Each case starts a fresh valvalia process."""
import argparse
from collections import defaultdict, deque
from copy import deepcopy
from io import BytesIO
from itertools import product
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

HERE = Path("examples/programs/branchbox")
MISSING = object()
ROOTS = ("base", "left", "right")


def line(text):
    return (text + "\n").encode("ascii")


def changes(side, base, other):
    # Remove the intersection first, then consume a FIFO per whole body.
    free = defaultdict(deque)
    added = other.keys() - base.keys()
    for name in sorted(added):
        free[other[name]].append(name)
    report = bytearray()
    for name in sorted(base):
        old = base[name]
        if name in other:
            if old != other[name]:
                report += line(f"{side} modify {name.hex()}")
        elif free[old]:
            dest = free[old].popleft()
            added.remove(dest)
            report += line(f"{side} rename {name.hex()} {dest.hex()}")
        else:
            report += line(f"{side} remove {name.hex()}")
    for name in sorted(added):
        report += line(f"{side} add {name.hex()}")
    return report


def initial(base, left, right):
    files, pending = {}, set()
    for name in base.keys() | left.keys() | right.keys():
        before, a, b = (side.get(name, MISSING) for side in (base, left, right))
        edits = {a, b} - {before}
        if len(edits) == 2:
            pending.add(name)
        else:
            value = edits.pop() if edits else before
            if value is not MISSING:
                files[name] = value
    return files, pending


def archive(files):
    raw = bytes([len(files)])
    for name, body in sorted(files.items()):
        raw += bytes([len(name)]) + name + struct.pack(">H", len(body)) + body
    return raw


def unpack(raw):
    stream = BytesIO(raw)

    def take(n):
        data = stream.read(n)
        assert len(data) == n, "truncated archive"
        return data

    entries = []
    for _ in range(take(1)[0]):
        name = take(take(1)[0])
        entries.append((name, take(int.from_bytes(take(2), "big"))))
    assert not stream.read(), "trailing archive bytes"
    return entries


def verify(actual, trees, commands, mutant=False):
    base, left, right = trees
    stream = BytesIO(actual)
    blocks = {body[i:i + 64].ljust(64, b"\0") for tree in trees
              for body in tree.values() for i in range(0, len(body), 64)}
    prefix = changes("L", base, left) + changes("R", base, right)
    prefix += line(f"blocks {len(blocks)}")
    received = stream.read(len(prefix))
    assert received == prefix, (received, prefix)
    files, pending = initial(*trees)
    if mutant:
        # The mutant accepts left's deletion immediately on the k trace.
        assert pending == {b"k"} and files == {}
        pending.clear()
    past = []
    exports = 0
    for index, command in enumerate(commands):
        def expect(data):
            got = stream.read(len(data))
            assert got == data, (index, command, got[:120], data[:120])

        if index >= 64:
            expect(b"reject limit\n")
            break
        if command == "list":
            expect(line(f"pending {len(pending)}"))
            for name in sorted(pending):
                expect(line(name.hex()))
        elif command == "undo":
            if past:
                files, pending = past.pop()
                expect(b"ok\n")
            else:
                expect(b"unchanged\n")
        elif command == "export":
            if pending:
                expect(line(f"unresolved {len(pending)}"))
            else:
                raw = archive(files)
                expect(line(f"archive {len(raw)}"))
                got = stream.read(len(raw))
                assert unpack(got) == sorted(files.items()), command
                assert got == raw, "noncanonical archive"
                exports += 1
        else:
            verb, side, path = command.split()
            name = bytes.fromhex(path)
            tree = dict(B=base, L=left, R=right, M=files)[side]
            if verb == "choose":
                if name not in pending:
                    expect(b"unchanged\n")
                    continue
                past.append(deepcopy((files, pending)))
                pending.remove(name)
                if name in tree:
                    files[name] = tree[name]
                expect(b"ok\n")
            elif side == "M" and name in pending:
                expect(b"conflict\n")
            elif name not in tree:
                expect(b"missing\n")
            else:
                body = tree[name]
                expect(line(f"bytes {len(body)}") + body)
    assert not stream.read(), "unexpected output"
    return exports


def matrix():
    trees = ({}, {}, {})
    for i, triple in enumerate(product((MISSING, b"", b"A"), repeat=3)):
        for tree, value in zip(trees, triple):
            if value is not MISSING:
                tree[f"k{i:02}".encode()] = value
    conflicts = sorted(initial(*trees)[1])
    assert len(conflicts) == 6
    commands = ["list", "export", "undo"]
    for path in conflicts:
        commands.extend(f"preview {side} {path.hex()}" for side in "BLR")
    for side in "RL":
        if side == "L":
            for _ in conflicts:
                commands.extend(["undo", "list"])
            commands.append("export")
        for path in conflicts:
            commands.extend([f"choose {side} {path.hex()}", "list"])
        commands.extend(["export", f"preview M {conflicts[0].hex()}"])
    commands.extend(["export", "export"])
    assert len(commands) == 64
    return trees, commands


def mixed():
    prefix = b"z" * 63
    # 'c' is a modified common path with the desired bytes for a rename.
    base = {b"c": b"old", b"a": b"x", b"b": b"x", b"d": b"x",
            b"p": prefix, b"q": prefix + b"\0", b"r": prefix + b"\0\0",
            b"one": b"1", b"two": b"2"}
    left, right = base.copy(), base.copy()
    for name in (b"a", b"b", b"d"):
        del left[name]
    left.update({b"y": b"x", b"c": b"x", b"w": b"x", b"one": b"L"})
    right.update({b"two": b"R", b"p": prefix + b"\0", b"q": prefix + b"\0\0"})
    # Two different blocks in the same bucket and a partial zero tail.
    name = b"\n \x01\x7f" + b"n" * 44
    left[name] = b"\0" * 62 + b"\x01\x00" + b"\0" * 3
    right[b"collision"] = b"\0" * 63 + b"\x1f"
    commands = [f"preview M {name.hex()}", "preview M 71", "list", "export"]
    return (base, left, right), commands


def snapshot(root):
    return {os.fsencode(p.name): p.read_bytes() if p.is_file() else None
            for p in root.iterdir()}


def invoke(engine, entry, data, roots=()):
    args = [os.environ["VALVALIA_COMPILER"], "run", entry, "--engine", engine]
    for label, path in zip(ROOTS, roots):
        args.extend(["--grant", f"{label}={path}"])
    args.extend(["--grant", "input", "--grant", "out"])
    return subprocess.run(args, input=data, capture_output=True, timeout=120)


def exercise(engine, folder, trees, commands, source=HERE, reject=None, mutant=False):
    roots = [folder / label for label in ROOTS]
    for root, tree in zip(roots, trees):
        root.mkdir(parents=True)
        for name, body in reversed(list(tree.items())):
            path = root / os.fsdecode(name)
            if body is None:
                path.mkdir()
            else:
                path.write_bytes(body)
    data = b"".join(map(line, commands))
    try:
        result = invoke(engine, source / "main.vva", data, roots)
    finally:
        for root, tree in zip(roots, trees):
            assert snapshot(root) == tree, f"changed input {root}"
    assert result.returncode == 0 and not result.stderr, result.stderr
    if reject:
        assert result.stdout == line(reject), result.stdout[:100]
        return 0
    return verify(result.stdout, trees, commands, mutant)


def cases(work):
    demo = HERE / "demo"
    trace = (demo / "commands").read_text().splitlines()
    yield "demo", tuple(snapshot(demo / label) for label in ROOTS), trace, {}
    focus = ({b"k": b"A"}, {}, {b"k": b""})
    yield "missing-empty", focus, trace, {}
    copy = work / "mutant"
    copy.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copy(path, copy)
    block = copy / "blocks.vva"
    source = block.read_text()
    clause = "(Some(file), None) | (None, Some(file)) => false,"
    assert source.count(clause) == 1
    block.write_text(source.replace(clause, clause.replace("false", "file.length == 0")))
    yield "mutant-accepts-unresolved-export", focus, trace, dict(source=copy, mutant=True)
    yield "27-triples", *matrix(), {}
    yield "renames-prefixes", *mixed(), {}

    full = {bytes([65 + i]): bytes(range(256)) * 16 if i < 8 else b"" for i in range(32)}
    yield "limits", ({}, full, {}), ["preview L 41", "export"] + ["undo"] * 63, {}
    yield "base-choice", ({b"k": b"A"}, {b"k": b"B"}, {b"k": b"C"}), [
        "choose B 6b", "choose R 6b", "preview M 6b", "export", "undo", "export"], {}
    for label, bad in [
        ("33-files", {**full, b"extra": b""}),
        ("4097-bytes", {b"k": b"A" * 4097}),
        ("32769-bytes", {**full, b"Z": b"!"}),
        ("49-name", {b"a" * 49: b""}),
        ("nonascii", {b"\xff": b""}),
        ("directory", {b"child": None}),
    ]:
        yield label, ({}, {}, bad), ["export"], dict(reject="reject right")


def main(engine):
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target", prefix="branchbox-") as temp:
        work = Path(temp)
        tests = list(cases(work))
        completed = exports = 0
        expected = len(tests) + 2
        try:
            for label, trees, commands, options in tests:
                count = exercise(engine, work / label, trees, commands, **options)
                completed += 1
                exports += count
                print(f"{engine} {label} passed, {count} archives", flush=True)
            helper = HERE / "guard.vva"
            good = invoke(engine, helper, bytes(range(64)))
            assert good.returncode == 0 and good.stdout == bytes(range(64)) and not good.stderr, good
            completed += 1
            bad = invoke(engine, helper, bytes(range(65)))
            lines = (HERE / "blocks.vva").read_text().splitlines()
            site = lines.index("#[requires(chunk.len() <= 64usize)]") + 1
            diagnostic = line(f"{HERE}/blocks.vva:{site}: R0009 precondition failed")
            assert bad.returncode == 1 and not bad.stdout and bad.stderr == diagnostic, bad
            completed += 1
            print(f"{engine} guard 64 accepted, 65 rejected at {diagnostic.decode().strip()}")
        except Exception:
            print(f"{engine} failed during {label if completed < len(tests) else 'guard'}, "
                  f"{completed}/{expected} passed, {exports} archives", flush=True)
            raise
        print(f"{engine} complete, {completed}/{expected} passed, {exports} archives")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    main(parser.parse_args().engine)
