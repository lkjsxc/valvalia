"""Reject exactly the loss of the file's own last CRLF."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from check import HERE, ROOT, V, FLAGS, GRANTS, frame, strip_cases

engine = sys.argv[1]
cases = list(strip_cases())
data = b"".join(frame(cmd, raw) for cmd, raw, _ in cases)
expected = [answer for _, _, answer in cases]
assert expected[1::2] == ["58\n", "580d0a\n"]
(ROOT / "target").mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(dir=ROOT / "target") as path:
    scratch = Path(path)
    for src in HERE.glob("*.vva"):
        shutil.copy(src, scratch)
    for wrong in (False, True):
        if wrong:
            src = scratch / "delimiter.vva"
            s = src.read_text()
            assert s.count("if end >= start + 2") == 1
            src.write_text(s.replace("if end >= start + 2", "while end >= start + 2"))
        cmd = [V, "run", scratch / "main.vva", *FLAGS, "--engine", engine,
               *GRANTS, "--", "batch"]
        result = subprocess.run(cmd, input=data, stdout=subprocess.PIPE,
                                check=True, timeout=35)
        rows = result.stdout.decode().split("\n.\n")
        assert len(rows) == 5 and rows[-1] == ""
        got = [line + "\n" for line in rows[:-1]]
        print(engine, "mutant" if wrong else "original", repr(got))
        different = [i for i in range(4) if expected[i] != got[i]]
        assert different == ([2, 3] if wrong else [])
        if wrong:
            assert got[2:] == expected[:2]
