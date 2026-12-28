"""Generate logs and compare each reply with independent Python and Rust answers."""
import argparse
import signal
import os
import random
from pathlib import Path
import shutil
import subprocess
import tempfile

import reduce

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
COMPILER = os.environ["VALVALIA_COMPILER"]
RUSTC = shutil.which("rustc") or str(Path.home() / ".cargo/bin/rustc")


def esc(text):
    return text.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r")


def show(text):
    return f"ok {len(text.encode())} {len(text)} {text.count(chr(10))} |{esc(text)}"


def listing(marks):
    rows = sorted((a, key, b) for key, (a, b) in marks.items())
    end = max((b for a, key, b in rows), default=0)
    return f"marks {end}" + "".join(f" {key}:{a}-{b}" for a, key, b in rows)


class Cases:
    def __init__(self):
        self.commands = []
        self.saved = {}
        self.answers = []

    def add(self, command, answer):
        self.commands.append(command)
        self.answers.append(answer)

    def reset(self, s):
        self.text = s
        self.marks = {}
        self.add("set " + esc(s), show(s))

    def edit(self, a, b, val, op="replace"):
        raw = self.text.encode()
        error = ""
        if a > b:
            error = "reversed "
        else:
            for at in (a, b):
                if at > len(raw):
                    error = "outside "
                    break
                if at < len(raw) and raw[at] & 192 == 128:
                    error = "continuation "
                    break
        annotated = bool(self.marks)
        if not error:
            # Follow individual surviving bytes, then take their hull.
            for key, (x, y) in list(self.marks.items()):
                delta = len(val.encode()) - (b-a)
                kept = [i if i < a else i + delta for i in range(x, y)
                        if i < a or i >= b]
                if kept:
                    self.marks[key] = (min(kept), max(kept)+1)
                else:
                    del self.marks[key]
            self.text = raw[:a].decode() + val + raw[b:].decode()
        command = {"insert": f"insert {a} {esc(val)}",
                   "delete": f"delete {a} {b}",
                   "replace": f"replace {a} {b} {esc(val)}"}[op]
        prefix = self.listing() + " " if annotated else ""
        self.add(command, error + prefix + show(self.text))

    def listing(self):
        return listing(self.marks)

    def mark(self, key, a, b):
        bounds = {len(self.text[:i].encode()) for i in range(len(self.text)+1)}
        ok = key not in self.marks and a < b and {a, b} <= bounds
        if ok:
            self.marks[key] = (a, b)
        self.add(f"mark {key} {a} {b}", ("" if ok else "invalid ") + self.listing())

    def unmark(self, key):
        old = self.marks.pop(key, None)
        self.add(f"unmark {key}", ("" if old else "invalid ") + self.listing())

    def query(self, x, y=None, band=None):
        keys = []
        for key, (a, b) in self.marks.items():
            if band and key not in range(*band):
                continue
            if (a <= x < b if y is None else x < y and a < y and b > x):
                keys.append(key)
        command = f"point {x}" if y is None else f"range {x} {y}"
        if band:
            command = f"band {band[0]} {band[1]} {x} {y}"
        self.add(command, "hits" + "".join(f" {key}" for key in sorted(keys)))

    def version(self, op, key):
        command = f"{op} {key}"
        if op == "save":
            if key in self.saved:
                self.add(command, "duplicate")
                return
            self.saved[key] = (self.text, self.marks.copy())
        if key not in self.saved:
            self.add(command, "missing")
            return
        if op == "shared":
            self.add(command, "shared")
            return
        old = self.text, self.marks
        if op in ("load", "view"):
            self.text, marks = self.saved[key]
            self.marks = marks.copy()
        if op == "forget":
            del self.saved[key]
        self.add(command, self.listing() + " " + show(self.text))
        if op == "view":
            self.text, self.marks = old


def fixtures(n):
    c = Cases()
    for text in ["", "é🌱字", "a\nb\r\n\\", "a" * 63 + "🍎", "βα"*1025]:
        c.reset(text)
    if n >= 2:
        for side in ["left", "right"]:
            c.reset("")
            for i in range(100):
                part = "éx🍏"[i % 3]
                s = part + c.text if side == "left" else c.text + part
                c.add(side + " " + part, show(s))
                c.text = s
    if n >= 3:
        for s in ["", "ø", "x水y", "🌱aé", "A\n字\r\n", "β"*31 + "🌱"*2 + "z"]:
            c.reset(s)
            b = s.encode()
            for at in range(len(b) + 2):
                try:
                    l, r = b[:at].decode(), b[at:].decode()
                    result = (f"parts {at} {len(b)-at} |{esc(l)}|{esc(r)}"
                              if at <= len(b) else "outside")
                except UnicodeDecodeError:
                    result = "continuation"
                c.add(f"split {at}", result + " " + show(s))
    if n >= 4:
        c.reset("aé水" + "x" * 130)
        c.edit(2, 2, "!", "insert")
        c.edit(1, 4, "", "delete")
        c.edit(6, 3, "")
        c.edit(0, 137, "past")
        c.edit(1, 1, "🍏 ", "insert")
        c.edit(6, 128, "new\nline")
        c.edit(0, 5, "", "delete")
        c.edit(0, len(c.text.encode()), "")
        c.edit(0, 0, "🐟", "insert")
    if n >= 5:
        for s in ["", "\n\n", "α\r\n🐣\n", "x"*63 + "🐟β\nZ"]:
            c.reset(s)
            at = row = col = 0
            for ch in s + " ":
                c.add(f"locate {at}", f"pos {row} {col}")
                c.add(f"byte {row} {col}", f"byte {at}")
                if ch == "\n":
                    row, col = row + 1, 0
                else:
                    col += 1
                at += len(ch.encode())
            c.add(f"byte {row} {col}", "outside")
            c.add(f"byte {row+1} 0", "outside")
        c.add("locate 64", "continuation")
    if n >= 6:
        for s in ["", "🐟", "X"*63 + "α"*65, "字\n"*80, "☆"*73]:
            c.reset(s)
            parts = []
            for char in s:
                if not parts or len((parts[-1] + char).encode()) > 64:
                    parts.append("")
                parts[-1] += char
            order = "chunks"
            side = 0
            while parts:
                order += f" {side}:{esc(parts.pop(-side))}"
                side ^= 1
            c.add("chunks -", order + " |" + esc(s))
    if n >= 7:
        c.reset("0123456789é")
        for key, a in enumerate([0, 3, 4, 1, 2, 5, 5, 4, 3, 8, 7, 6, 5]):
            c.mark(key, a, 12 if key == 4 else a + 2)
        for args in [(7, 0, 1), (50, 1, 1), (51, 11, 12), (52, 8, 18)]:
            c.mark(*args)
        for key in [4, 1, 7, 7, 2, 5, 9, 3, 8, 10, 11, 0, 6, 12]:
            c.unmark(key)
    if n >= 8:
        c.reset("abcd")
        c.mark(7, 2, 4)
        c.query(0, 2)
        c.mark(9, 0, 2)
        c.mark(1, 1, 3)
        for i in range(6):
            c.query(i)
            for j in range(6):
                c.query(i, j)
        c.query(0, 4, (2, 9))
    if n >= 9:
        for a, b, value in [(i, i, "é") for i in range(7)] + [
                (0, 2, ""), (1, 4, "蚕"), (2, 4, "X"), (0, 6, "new"),
                (3, 5, ""), (4, 6, "x"), (4, 4, ""), (2, 9, "invalid")]:
            c.reset("abcdef")
            for key, x, y in [(1, 0, 2), (2, 2, 4), (3, 4, 6), (4, 1, 5)]:
                c.mark(key, x, y)
            c.edit(a, b, value)
            c.query(0, 10)
    if n >= 10:
        c.reset("a"*128 + "🍎" + "b"*63)
        c.mark(42, 0, 64)
        c.version("save", 0)
        c.edit(0, 1, "A")
        c.version("shared", 0)
        c.version("save", 1)
        c.version("load", 0)
        c.edit(128, 132, "pear")
        c.version("shared", 1)
        c.version("save", 2)
        c.version("forget", 0)
        c.version("view", 0)
        for key in (1, 2):
            c.version("load", key)
            c.edit(7, 40, "🍎")
            c.version("save", key+2)
        for key in range(1, 5):
            c.version("view", key)
        c.version("save", 2)
    if n >= 11:
        c.reset("éab\n")
        c.mark(1, 0, 5)
        c.mark(2, 2, 4)
        c.edit(2, 4, "α")
        c.edit(0, 2, "aa")
        c.edit(4, 5, "b")
        c.edit(3, 4, "x")
        c.edit(4, 5, "\n")
    return c


def run(cmd, data=b"", limit=55):
    return subprocess.run(cmd, cwd=ROOT, input=data, stdout=subprocess.PIPE,
                          check=True, timeout=limit).stdout


def compare(c, actual, who):
    expected = "".join(a + "\n" for a in c.answers).encode()
    if actual != expected:
        lines = actual.decode().split("\n")
        for i, want in enumerate(c.answers):
            got = lines[i] if i < len(lines) else None
            if got != want:
                raise AssertionError((who, i, c.commands[i], want, got))
        raise AssertionError((who, "extra or missing bytes", len(actual), len(expected)))


def verify(c, engine, witness):
    data = "".join(line + "\n" for line in c.commands).encode()
    compare(c, run([witness], data), "rust")
    cmd = [COMPILER, "run", HERE / "main.vva", "--engine", engine,
           "--grant", "input", "--grant", "out"]
    compare(c, run(cmd, data), engine)


def touching(tmp, witness, engine):
    data = (HERE / "fixtures/touch.log").read_bytes()
    correct = run([witness], data)
    assert correct == b"ok 4 4 0 |abcd\nmarks 4 7:2-4\nhits\n"
    scratch = Path(tmp) / "wrong"
    scratch.mkdir()
    for f in HERE.glob("*.vva"):
        shutil.copy(f, scratch)
    path = scratch / "overlap.vva"
    source = path.read_text()
    test = "s.start < q.end && s.end > q.start"
    assert source.count(test) == 1
    path.write_text(source.replace(test, test.replace("<", "<=")))
    for root in [HERE, scratch]:
        got = run([COMPILER, "run", root / "main.vva", "--engine", engine,
                   "--grant", "input", "--grant", "out"], data)
        if root == HERE:
            assert got == correct
        else:
            assert got != correct and got == correct[:-1] + b" 7\n"
    print(f"{engine} touching comparator correct=hits mutant=hits 7", flush=True)
    return scratch


def workload():
    rng = random.Random(422030)
    c = Cases()
    c.reset("α" * 36)
    for key in range(4):
        c.mark(key, 2*key, 72-2*key)
    for i in range(500):
        a = 2 * rng.randrange(4, 32)
        c.edit(a, a+2, rng.choice("βγδε"))
        x = rng.randrange(76)
        c.query(x, x + rng.randrange(9))
        if i % 10 == 0:
            c.version("save", i // 10)
    for i in range(50):
        c.version("view", i)
    return c


def speed(engine, witness):
    c = workload()
    data = "".join(line + "\n" for line in c.commands).encode()
    compare(c, run([witness], data), "rust speed")
    ans = run([COMPILER, "run", HERE / "speed.vva", "--engine", engine,
               "--grant", "input", "--grant", "out", "--grant", "timer"], data, 240)
    result, timing = ans.rsplit(b"ns ", 1)
    compare(c, result, engine)
    values = list(map(int, timing.split()))
    assert len(values) == 3 and min(values) > 0
    print(f"{engine} seed 422030 edits=500 ranges=500 saves=50 views=50 "
          f"complete {len(c.answers)} replies, edit/query/save ns {values}", flush=True)


def ownership(engine, tmp):
    expected = {
        "alias": ("6:31: E_BORROW child", "E0499"),
        "edit": ("5:18: E_BORROW leaf", "E0502"),
        "escape": ("6:10: E_BORROW text", "E0505"),
        "local": ("7:1: E_BORROW local", "E0515"),
        "moved": ("6:13: E_MOVE old.root", "E0382"),
    }
    folder = HERE / "fixtures/ownership"
    for case, (reason, rust) in expected.items():
        bad = folder / f"{case}.vva"
        twin = folder / f"{case}_ok.vva"
        rustc = [RUSTC, "--edition=2021", "-Awarnings", "-o", Path(tmp)/"twin"]
        for cmd, want in [([COMPILER, "check", bad], f"{bad.name}:{reason}"),
                          (rustc + [bad], f"error[{rust}]")]:
            verdict = subprocess.run(cmd, cwd=ROOT, timeout=30, capture_output=True)
            log = (verdict.stdout + verdict.stderr).decode()
            if verdict.returncode != 1 or want not in log:
                raise AssertionError((case, want, verdict.returncode, log))
        run(rustc + [twin])
        assert run([Path(tmp)/"twin"]) == b""
        assert run([COMPILER, "run", twin, "--engine", engine]) == b""
    print(f"{engine} ownership complete {len(expected)} refusals and twins")


def generated(seed):
    rng = random.Random(seed)
    c = Cases()
    c.add(f"seed {seed}", f"seed {seed}")
    for i in range(100):
        if i == 0:
            c.reset("aéβx")
        elif i == 1:
            c.mark(0, 0, 6)
        elif i == 2:
            c.version("save", 0)
        else:
            bounds = [len(c.text[:j].encode()) for j in range(len(c.text)+1)]
            a, b = sorted(rng.choices(bounds, k=2))
            op = rng.randrange(12)
            val = rng.choice(["x", "é", "🐢", "\n", "字", ""])
            if op == 0:
                c.edit(a, a, val, "insert")
            elif op == 1:
                c.edit(a, b, "", "delete")
            elif op < 5:
                c.edit(a, b, val)
            elif op == 5:
                c.mark(rng.randrange(5), a, b)
            elif op == 6:
                c.unmark(rng.randrange(5))
            elif op == 7:
                c.query(a)
            elif op == 8:
                c.query(a, b)
            elif op == 9:
                c.version("load", rng.randrange(2))
            elif op == 10:
                c.version("forget" if 1 in c.saved else "save", 1)
            else:
                c.edit(1, 2, val)
        summary = f"audit {c.listing()} {show(c.text)}"
        for key, (text, spans) in c.saved.items():
            summary += f" @{key} {listing(spans)} {show(text)}"
        probe = rng.randrange(len(c.text.encode())+1)
        c.add(f"audit {probe}", summary)
    assert len(c.commands) == 201
    return c


def parallel(cmd, data, limit):
    # Only inspect task counts under this child process. Sampling makes the
    # native width observable without granting host authority to either arm.
    import time
    with tempfile.TemporaryFile(dir=ROOT/"target") as src, tempfile.TemporaryFile(dir=ROOT/"target") as dst:
        src.write(data)
        src.seek(0)
        with subprocess.Popen(cmd, stdin=src, stdout=dst, cwd=ROOT, start_new_session=True) as proc:
            deadline = time.monotonic() + limit
            peak = 1
            try:
                while proc.poll() is None:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(cmd)
                    root = Path("/proc") / str(proc.pid) / "task"
                    try:
                        children = (root / str(proc.pid) / "children").read_text()
                        for child in children.split():
                            tasks = Path("/proc") / child / "task"
                            peak = max(peak, len(list(tasks.iterdir())))
                    except (ProcessLookupError, FileNotFoundError):
                        pass
                    time.sleep(.001)
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
            if proc.returncode:
                raise RuntimeError((cmd, proc.returncode))
        dst.seek(0)
        return dst.read(), peak


def properties(engine, witness, first, total):
    traces = [generated(seed) for seed in range(first, first + total)]
    raw = ["".join(row+"\n" for row in c.commands) for c in traces]
    data = "".join(raw).encode()
    expected = Cases()
    for c in traces:
        expected.commands.extend(c.commands)
        expected.answers.extend(c.answers)
    compare(expected, run([witness], data), "rust properties")
    raw.insert(total // 2, "---\n")
    cmd = [COMPILER, "run", HERE / "workers.vva", "--engine", engine,
           "--grant", "input", "--grant", "out", "--grant", "threads=2"]
    actual, peak = parallel(cmd, "".join(raw).encode(), 600)
    try:
        compare(expected, actual, engine)
    except AssertionError:
        lines = actual.split(b"\n")
        start = 0
        for trace in traces:
            end = start + len(trace.answers)
            if lines[start:end] != [s.encode() for s in trace.answers]:
                reduce.save_failure(trace.commands[1:], run, COMPILER, witness, engine, ROOT/"target")
                break
            start = end
        raise
    print(f"{engine} seeds {first}..{first+total-1} complete {total*100} steps "
          f"and audits, observed child threads {peak}", flush=True)
    return total*100


def main():
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=["interpreter", "native"])
    p.add_argument("--through", required=True, type=int, choices=range(1, 14))
    p.add_argument("--suite", choices=["all", "replay", "timing", "ownership", "properties", "shrink"], default="all")
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--seeds", type=int, default=32)
    args = p.parse_args()
    if not __debug__:
        p.error("verification requires Python assertions enabled")
    if args.suite in ("properties", "shrink") and args.through < 13:
        p.error("properties begin at stage 13")
    if args.first < 0 or args.seeds < 2 or args.seeds % 2:
        p.error("use nonnegative --first and positive even --seeds")
    if args.suite == "timing" and args.through < 11:
        p.error("timing begins at stage 11")
    if args.suite == "ownership" and args.through < 12:
        p.error("ownership begins at stage 12")
    c = fixtures(args.through)
    count = 0
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        if args.suite in ("all", "replay", "timing", "properties", "shrink"):
            witness = Path(tmp) / "oracle"
            run([RUSTC, "--edition=2021", HERE / "fixtures/oracle.rs", "-o", witness])
            if args.suite in ("all", "replay"):
                verify(c, args.engine, witness)
                count += len(c.commands)
            if args.through >= 8 and args.suite in ("all", "replay", "shrink"):
                scratch = touching(tmp, witness, args.engine)
                if args.through >= 13 and args.suite in ("all", "shrink"):
                    count += reduce.planted(run, COMPILER, scratch, witness, args.engine, target)
            if args.through >= 11 and args.suite in ("all", "timing"):
                speed(args.engine, witness)
                count += len(workload().commands)
            if args.through >= 13 and args.suite in ("all", "properties"):
                count += properties(args.engine, witness, args.first, args.seeds)
        if args.through >= 12 and args.suite in ("all", "ownership"):
            ownership(args.engine, tmp)
            count += 10
    print(f"{args.engine} through {args.through} complete {args.suite} {count}/{count} checks")


if __name__ == "__main__":
    main()
