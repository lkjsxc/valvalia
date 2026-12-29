"""Negative controls. Require the precise missed crossing or audit rejection."""
import argparse
import shutil
from pathlib import Path
import subprocess
import tempfile

from check import HERE, TARGET, command, written
from oracle import BAY, example, streaming


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("version", choices=["good", "wrong"])
    parser.add_argument("--audit", action="store_true")
    args = parser.parse_args()
    row, = written("dwell")
    assert row == example("trace", BAY, [(0, -1, 1), (6, 3, 1)])
    wrong = "empty"
    if args.audit:
        row = streaming(BAY, [[(0, -1, 1)], [(6, 3, 1)]], "audit")
        wrong = "error 1 coverage"
    TARGET.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TARGET) as tmp:
        argv = command(args.engine, 2 if args.audit else None)
        if args.version == "wrong":
            for path in HERE.glob("*.vva"):
                shutil.copy(path, tmp)
            source = Path(tmp) / "clip.vva"
            before = source.read_text()
            anchor = "        let mut span = Span"
            assert before.count(anchor) == 1
            reject = """        let a = self.left < s.a.x && s.a.x < self.right
            && self.bottom < s.a.y && s.a.y < self.top;
        let b = self.left < s.b.x && s.b.x < self.right
            && self.bottom < s.b.y && s.b.y < self.top;
        if !a && !b { return None; }
"""
            source.write_text(before.replace(anchor, reject + anchor))
            argv[argv.index(str(HERE / "main.vva"))] = str(source.parent / "main.vva")
        output = subprocess.check_output(argv, input=row[0] + "\n", text=True, timeout=90)
        matched = output == row[1] + "\n"
        assert matched if args.version == "good" else not matched and output == wrong + "\n"
        print(args.engine, args.version, f"oracle={matched}", output.strip(),
              "expected=1 completed=1 missing=0 complete")


if __name__ == "__main__":
    main()
