"""Check one engine against independent content groups, including a bad matcher."""
import argparse
from collections import defaultdict
import os
from pathlib import Path
import stat
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "main.vva"
COMPILER = os.environ.get("VALVALIA_COMPILER", "valvalia")


def groups(files, names):
    by_bytes = defaultdict(list)
    for name in sorted(names):
        by_bytes[files[name]].append(name)
    return by_bytes


def oracle(left, right):
    common = left.keys() & right.keys()
    records = {n: f"modify {n}" for n in common if left[n] != right[n]}
    old = groups(left, left.keys() - common)
    new = groups(right, right.keys() - common)
    additions = []
    for data in old.keys() | new.keys():
        before, after = old[data], new[data]
        for a, b in zip(before, after):
            records[a] = f"rename {a} {b}"
        for a in before[len(after):]:
            records[a] = f"remove {a}"
        additions.extend(after[len(before):])
    lines = [records[k] for k in sorted(records)]
    lines.extend(f"add {n}" for n in sorted(additions))
    return "".join(line + "\n" for line in lines).encode("ascii")


def snapshot(root):
    entries = {}
    for path in [root, *root.rglob("*")]:
        info = path.lstat()
        data = None
        if stat.S_ISREG(info.st_mode):
            data = path.read_bytes()
        elif stat.S_ISLNK(info.st_mode):
            data = os.readlink(path)
        entries[path] = (info.st_ino, info.st_mode, info.st_mtime_ns, info.st_ctime_ns, data)
    return entries


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def authority():
    report = subprocess.check_output([COMPILER, "authority", SOURCE], text=True)
    header, operations = report.split("reachable operations", 1)
    require(header.splitlines() == [
        "entry main", "declared authority:",
        "  left: ReadDirectory (--grant left=PATH)",
        "  right: ReadDirectory (--grant right=PATH)",
        "  out: Stdout (--grant out)",
    ], header)
    effects = {line.split()[0] for line in operations.split("reachable functions")[0].splitlines()
               if line.startswith("    ")}
    require({"directory_read", "read_directory_open", "file_read", "stdout_write"} <= effects
            <= {"directory_read", "read_directory_open", "file_read", "stdout_write",
                "read_directory_open_directory", "directory_close", "file_close"}, effects)


def run(engine, root, source=SOURCE, omit=None):
    command = [COMPILER, "run", source, "--engine", engine, "--grant", "out"]
    for side in ("left", "right"):
        if side != omit:
            command.extend(["--grant", f"{side}={root / side}"])
    before = snapshot(root)
    try:
        result = subprocess.run(command, capture_output=True, timeout=60)
    finally:
        require(snapshot(root) == before, f"input changed under {root}")
    if omit:
        require(result.returncode != 0 and not result.stdout and
                f"E_ENTRY missing --grant {omit}\n".encode() == result.stderr, result)
    else:
        require(result.returncode == 0 and not result.stderr, result)
    return result.stdout


def cases():
    yield "empty", {}, {}
    yield "demo", *({p.name: p.read_bytes() for p in (HERE / side).iterdir()}
                    for side in ("left", "right"))
    yield "two-to-one", {"a": b"x", "b": b"x"}, {"c": b"x"}
    old = {"d": b"x", "a": b"x", "_": b"", "b": b"1", "C": b"1"}
    new = {"e": b"x", "D": b"x", "A": b"x", "-": b"", "z": b"1"}
    yield "groups", old, new
    yield "reversed", dict(reversed(old.items())), dict(reversed(new.items()))
    yield "reserved", {"a": b"2", "b": b"3", "y": b"3", "z": b"1"}, {
        "z": b"2", "y": b"3", "new": b"1"}
    block = b"\0\xff" * 8192
    yield "limits", {".bin": block, "z": block}, {
        ".bin": block[:-1] + b"\0", "X" * 64: block}
    yield "64 each", {f"L{i}": bytes([i]) for i in range(64)}, {
        f"R{i}": bytes([63 - i]) for i in range(64)}


def refusals():
    yield "left", lambda d: (d / "dir").mkdir()
    yield "right", lambda d: (d / "link").symlink_to("ok")
    yield "left", lambda d: os.mkfifo(d / "fifo")
    yield "right", lambda d: (d / "bad name").touch()
    yield "left", lambda d: (d / os.fsdecode(b"\xff")).touch()
    yield "right", lambda d: (d / ("a" * 65)).touch()
    yield "left", lambda d: [(d / str(i)).touch() for i in range(64)]  # plus ok
    yield "right", lambda d: (d / "large").write_bytes(b"z" * 16385)


def populate(root, left, right):
    for side, files in (("left", left), ("right", right)):
        folder = root / side
        folder.mkdir(parents=True)
        for name, data in files.items():
            (folder / name).write_bytes(data)


def check(engine):
    valid, invalid = list(cases()), list(refusals())
    expected = len(valid) + len(invalid) + 4  # authority, two omissions, mutant
    done = 0
    try:
        authority()
        done += 1
        with tempfile.TemporaryDirectory() as tmp:
            for label, left, right in valid:
                root = Path(tmp) / label
                populate(root, left, right)
                want = oracle(left, right)
                got = run(engine, root)
                require(got == want, (label, want, got))
                done += 1
                if label == "two-to-one":
                    for side in ("left", "right"):
                        run(engine, root, omit=side)
                        done += 1
                    # Allow reuse while still marking destinations as matched.
                    scratch = Path(tmp) / "reuse.vva"
                    text = SOURCE.read_text()
                    claim = "!taken[j] && "
                    require(text.count(claim) == 1, "update the mutant site")
                    scratch.write_text(text.replace(claim, ""))
                    wrong = run(engine, root, scratch)
                    require(wrong != want and wrong == b"rename a c\nrename b c\n", wrong)
                    done += 1
            for i, (side, spoil) in enumerate(invalid):
                root = Path(tmp) / f"invalid-{i}"
                populate(root, {"ok": b"old"}, {"ok": b"new"})
                spoil(root / side)
                got = run(engine, root)
                require(got == f"reject {side}\n".encode(), (i, side, got))
                done += 1
    except Exception as exc:
        print(f"{engine} {done}/{expected} failed: {exc}")
        raise
    print(f"{engine} {done}/{expected} complete ({len(valid)} plans, {len(invalid)} rejections,"
          " authority, two missing grants, destination reuse caught)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["interpreter", "native"])
    check(parser.parse_args().engine)
