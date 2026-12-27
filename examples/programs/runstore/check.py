"""Exercise the real command stream and independently check every saved byte."""

import argparse
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

HERE = Path("examples/programs/runstore")
TARGET = Path("target/runstore")
SHARED = TARGET / "interpreter.bin"
CAP = 128 * 1024
OLD = {b"k": b"old"}
MASK = {b"k": None, b"z": b"other"}
MIXED = [{b"a": b"\0", b"a\0": b"\x10", b"b": b""},
         {b"a": None, b"b": None, b"c": b"\x03\0", b"d": b"\x04"}]
FULL = [{b"a": b"", b"a\0": b"\x10", b"d": b"\x04", b"e": b"\0\xff"}]


def decode(data):
    """Require one exact cover of the image in directory and index order."""
    magic, version, n, length = struct.unpack_from("<4sHHI", data)
    assert magic == b"RSTR" and version == 1 and n <= 8
    assert length == len(data) <= CAP
    cursor = 12 + n * 8
    runs = []
    for slot in range(12, cursor, 8):
        start, count = struct.unpack_from("<II", data, slot)
        assert start == cursor and 0 < count <= (length - cursor) // 9
        offsets = struct.unpack_from(f"<{count}I", data, start)
        cursor += count * 4
        run = {}
        last = b""
        for offset in offsets:
            assert offset == cursor
            tag, k, v = struct.unpack_from("<BBH", data, offset)
            assert tag in (0, 1) and (not tag or v == 0)
            assert 1 <= k <= 32 and v <= 256
            cursor += 4 + k + v
            assert cursor <= length
            key = data[offset + 4:cursor - v]
            assert key.isascii() and last < key
            run[key] = None if tag else data[cursor - v:cursor]
            last = key
        runs.append(run)
    assert cursor == length
    return runs


def visible(runs):
    values = {}
    for run in runs:
        for key, value in run.items():
            if value is None:
                values.pop(key, None)
            else:
                values[key] = value
    return values


def oracle(script, initial, events):
    # Logical state has no runs, search, flushing or compaction.
    values = dict(initial)
    answers = []
    snapshot = None
    queries = 0
    for i, line in enumerate(script.splitlines()[1:], 1):
        op, *args = line.split()
        if i in events:
            answers.append(events[i])
            continue
        if op in ("get", "range"):
            queries += 1
            bounds = list(map(bytes.fromhex, args))
            for k, v in sorted(values.items()):
                if (k == bounds[0] if op == "get" else bounds[0] <= k < bounds[1]):
                    answers.append(f"{k.hex()} {v.hex() or '-'}")
            answers.append(".")
        elif op == "put":
            values[bytes.fromhex(args[0])] = bytes.fromhex(args[1].replace("-", ""))
        elif op == "delete":
            values.pop(bytes.fromhex(args[0]), None)
        elif op == "save":
            snapshot = dict(values)
        else:
            assert op in ("flush", "compact")
    return "".join(row + "\n" for row in answers).encode(), snapshot, queries


def fixture(name):
    return (HERE / "fixtures" / (name + ".txt")).read_text()


def at(data, pos, replacement):
    return data[:pos] + replacement + data[pos + len(replacement):]


def scratch(work, name, module, before, after):
    folder = work / name
    folder.mkdir()
    for file in HERE.glob("*.vva"):
        shutil.copy(file, folder)
    path = folder / (module + ".vva")
    text = path.read_text()
    assert text.count(before) == 1
    path.write_text(text.replace(before, after))
    return folder / "main.vva"


def full_image():
    # Exactly 128 KiB. A replacement fits after compaction only.
    rows = {f"{i:04}".encode(): bytes(range(256)) for i in range(489)}
    index = b"".join(struct.pack("<I", 20 + 4 * 489 + i * 264) for i in range(489))
    body = b"".join(struct.pack("<BBH", 0, 4, 256) + k + v for k, v in rows.items())
    data = struct.pack("<4sHHIII", b"RSTR", 1, 1, CAP, 20, 489) + index + body
    assert decode(data) == [rows]
    return data, rows


class Suite:
    def __init__(self, engine, work):
        self.engine = engine
        self.work = work
        self.compiler = os.environ["VALVALIA_COMPILER"]
        self.files = work / "files"
        self.files.mkdir()
        self.cases = []
        self.done = self.queries = self.images = 0

    def invoke(self, script, status=0, entry=HERE / "main.vva"):
        cmd = [self.compiler, "run", entry, "--engine", self.engine,
               "--grant", f"files={self.files}", "--grant", "input",
               "--grant", "out", "--grant", "err", "--grant", "status"]
        p = subprocess.run(cmd, input=script.encode(), capture_output=True, timeout=90)
        assert p.returncode == status, (p.returncode, p.stderr[:1000])
        return p.stdout, p.stderr

    def positive(self, name, script, runs, events=None):
        def case():
            initial = {}
            if script.startswith("open "):
                image = (self.files / script.splitlines()[0].split()[1]).read_bytes()
                initial = visible(decode(image))
            answers, saved, queries = oracle(script, initial, events or {})
            data, results = self.invoke(script)
            assert results == answers, (answers[:500], results[:500])
            if saved is None:
                assert not data and runs is None
            else:
                decoded = decode(data)
                assert decoded == runs and visible(decoded) == saved
                (self.files / (name + ".bin")).write_bytes(data)
                self.images += 1
            self.queries += queries
        self.cases.append((name, case))

    def negative(self, name, script, reason, damage=None):
        def case():
            if damage:
                good = (self.files / "partial.bin").read_bytes()
                (self.files / "bad.bin").write_bytes(damage(good))
            data, results = self.invoke(script, 2)
            assert not data and results == (reason + "\n").encode(), (data[:32], results[:500])
        self.cases.append((name, case))

    def obligation(self):
        entry = scratch(self.work, "hole", "image",
                        "size.fill(&mut draft, Le(end as u32));", "return None;")
        p = subprocess.run([self.compiler, "check", entry], capture_output=True, timeout=90)
        diagnostic = p.stderr + p.stdout
        assert p.returncode == 1 and b"E_OBLIGATION cannot drop size" in diagnostic, diagnostic
        assert b"image.vva:" in diagnostic

    def mutant(self):
        entry = scratch(self.work, "wrong", "compact",
                        "if !row.deleted || lo != 0 {", "if !row.deleted {")
        wrong = b"6b 6f6c64\n.\n6b 6f6c64\n7a 6f74686572\n.\n"
        data, results = self.invoke(fixture("partial"), entry=entry)
        assert results == wrong and decode(data) == [OLD, {b"z": b"other"}]
        (self.files / "wrong.bin").write_bytes(data)
        # Even the correct program must now observe the resurrected value.
        again, results = self.invoke(fixture("reopen").replace("partial.bin", "wrong.bin"))
        assert results == wrong and again == data
        assert decode(again) == [OLD, {b"z": b"other"}]
        self.images += 2
        self.queries += 4

    def plan(self):
        self.positive("partial", fixture("partial"), [OLD, MASK])
        self.positive("reopen", fixture("reopen"), [OLD, MASK])
        if self.engine == "native":
            shutil.copy(SHARED, self.files / "cross.bin")
            self.positive("cross_read", fixture("reopen").replace("partial.bin", "cross.bin"),
                          [OLD, MASK])
        self.positive("mixed", fixture("mixed"), MIXED)
        self.positive("full", fixture("full"), FULL)
        self.positive("full_read", "open full.bin\nrange 00 7f\nget 63\nsave\n", FULL)
        self.positive("empty", "new\ndelete 61\ncompact 0 1\nflush\nget 61\nsave\n", [])
        key = b"\x7f" * 32
        value = bytes(range(256))
        script = (f"open empty.bin\nput {key.hex()} {value.hex()}\nput 00 -\n"
                  f"get {key.hex()}\nrange 00 {key.hex()}\nrange 00 00\nsave\n")
        self.positive("limits", script, [{key: value, b"\0": b""}])
        script = "new\n" + "put 61 ff\n" * 254 + "get 61\nsave\n"
        self.positive("commands", script, [{b"a": b"\xff"}])
        script = "new\n" + "put 61 ff\nflush\n" * 8
        script += "flush\nput 62 -\nflush\nget 62\ncompact 0 8\nrange 00 7f\nsave\nget 62\n"
        self.positive("capacity", script, None, {19: "capacity", 21: "capacity", 23: "capacity"})
        data, rows = full_image()
        (self.files / "cap.bin").write_bytes(data)
        script = ("open cap.bin\nput 30303030 -\nsave\nget 30303030\n"
                  "compact 0 2\nsave\nget 30303031\n")
        self.positive("cleanup", script, [{**rows, b"0000": b""}], {2: "capacity"})
        self.positive("cleanup_read", "open cleanup.bin\nget 30303030\nget 30303031\n", None)
        self.positive("interval", "new\nput 61 -\ncompact 1 2\nsave\ndelete 61\nget 61\n",
                      [{b"a": b""}], {2: "interval"})
        self.cases.extend([("wrong-version", self.mutant), ("unsettled", self.obligation)])
        for name, pos, change, reason in [
            ("magic", 0, b"X", "0 Magic"), ("version", 4, b"\2", "4 Version"),
            ("count", 6, b"\x09", "6 Count"), ("length", 8, b"\0", "8 Length"),
            ("offset", 20, b"\xff" * 4, "20 Offset"),
            ("index", 44, b"\x30", "44 Offset"), ("tag", 48, b"\2", "48 Tag"),
            ("order", 57, b"k", "57 Order"), ("ascii", 57, b"\x80", "57 Key"),
            ("tombstone", 50, b"\1", "50 Value"),
            ("huge_count", 24, b"\xff" * 4, "24 Count"),
        ]:
            self.negative(name, "open bad.bin\nget 6b\nsave\n", "image " + reason,
                          lambda d, p=pos, c=change: at(d, p, c))
        self.negative("truncated", "open bad.bin\nget 6b\n", "image 62 Short",
                      lambda d: at(d[:-1], 8, struct.pack("<I", len(d)-1)))
        self.negative("trailing", "open bad.bin\nget 6b\n", "image 63 Trailing",
                      lambda d: at(d + b"x", 8, struct.pack("<I", len(d)+1)))
        self.negative("too_large", "open bad.bin\nget 6b\n", f"read {CAP}",
                      lambda _: data + b"x")
        self.negative("overflow", "new\n" + "flush\n" * 257, "limit")
        self.negative("bad_key", "new\nget 80\n", "command 1")
        self.negative("bad_value", "new\nput 61 " + "ab" * 257 + "\n", "command 1")

    def run(self):
        outcome = "failed"
        current = "plan"
        try:
            self.plan()
            for current, case in self.cases:
                case()
                self.done += 1
                print(self.engine, current, "ok", flush=True)
            if self.engine == "interpreter":
                shutil.copy(self.files / "partial.bin", SHARED)
            outcome = "complete"
        finally:
            reason = "all comparisons passed" if outcome == "complete" else current
            print(f"{self.engine} expected={len(self.cases)} completed={self.done} "
                  f"queries={self.queries} images={self.images} {outcome} {reason}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    args = parser.parse_args()
    if not __debug__:
        parser.error("assertions must be enabled")
    TARGET.mkdir(parents=True, exist_ok=True)
    if args.engine == "interpreter":
        SHARED.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=TARGET) as tmp:
        Suite(args.engine, Path(tmp)).run()
