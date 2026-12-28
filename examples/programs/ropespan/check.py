"""Generate logs and compare each reply with independent Python and Rust answers."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
COMPILER = os.environ["VALVALIA_COMPILER"]
RUSTC = shutil.which("rustc") or str(Path.home() / ".cargo/bin/rustc")


def esc(text):
    return text.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r")


def show(text):
    return f"ok {len(text.encode())} {len(text)} {text.count(chr(10))} |{esc(text)}"


class Cases:
    def __init__(self):
        self.commands = []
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
        if not error:
            self.text = raw[:a].decode() + val + raw[b:].decode()
        command = {"insert": f"insert {a} {esc(val)}",
                   "delete": f"delete {a} {b}",
                   "replace": f"replace {a} {b} {esc(val)}"}[op]
        self.add(command, error + show(self.text))


    def listing(self):
        rows = sorted((a, key, b) for key, (a, b) in self.marks.items())
        end = max((b for a, key, b in rows), default=0)
        return f"marks {end}" + "".join(f" {key}:{a}-{b}" for a, key, b in rows)

    def mark(self, key, a, b):
        bounds = {len(self.text[:i].encode()) for i in range(len(self.text)+1)}
        ok = key not in self.marks and a < b and {a, b} <= bounds
        if ok:
            self.marks[key] = (a, b)
        self.add(f"mark {key} {a} {b}", ("" if ok else "invalid ") + self.listing())

    def unmark(self, key):
        old = self.marks.pop(key, None)
        self.add(f"unmark {key}", ("" if old else "invalid ") + self.listing())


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


def main():
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=["interpreter", "native"])
    p.add_argument("--through", required=True, type=int, choices=range(1, 8))
    args = p.parse_args()
    c = fixtures(args.through)
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        witness = Path(tmp) / "oracle"
        run([RUSTC, "--edition=2021", HERE / "fixtures/oracle.rs", "-o", witness])
        verify(c, args.engine, witness)
    count = len(c.commands)
    print(f"{args.engine} through {args.through} complete {count}/{count} replies")


if __name__ == "__main__":
    main()
