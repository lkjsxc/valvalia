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
        self.add("set " + esc(s), show(s))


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
    p.add_argument("--through", required=True, type=int, choices=range(1, 4))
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
