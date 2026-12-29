"""Time resolution over a pair of parsed revisions after checking all rows."""
import os
from pathlib import Path
import platform
import subprocess
from tempfile import TemporaryDirectory
from oracle import audit, session

HERE = Path(__file__).resolve().parent
ROUNDS = 4


def workloads():
    local = "x=1\n" + "".join(
        f"def f{i}(a):\n    b=a+x\n    return b+a+x+b+a\n" for i in range(5))
    yield "local", local, local.replace("a+x", "a+x+1", 1)
    # Only the functions that depend on the renamed binding need new summaries.
    mixed = "x=1\n" + "".join(
        f"def f{i}(a):\n    return a+{'x' if i%2 else 'a'}\n" for i in range(5))
    yield "module", mixed, mixed.replace("x", "renamed")
    missing = "x=1\n" + "".join(
        f"def f{i}():\n    return p+q+r+s+p+q+r+s\n" for i in range(5))
    yield "misses", missing, missing.replace("x=1", "x=123")


def counts(text, old):
    return list(map(int, audit(text, old).splitlines()[-1].split()[1:]))


def speed(engine):
    with TemporaryDirectory(dir="target") as tmp:
        root = Path(tmp).resolve()
        paths = []
        expected = []
        for label, before, after in workloads():
            for suffix, content in [("a", before), ("b", after)]:
                paths.append(label + suffix)
                (root / paths[-1]).write_text(content)
            # Compare all identities and paths in both directions before timing.
            for text in (after, before):
                expected += session(text, "names").splitlines()
            for mode in ("cold", "reuse"):
                left = counts(after, before if mode == "reuse" else None)
                right = counts(before, after if mode == "reuse" else None)
                totals = [(a+b)*(ROUNDS//2) for a,b in zip(left,right)]
                expected.append(" ".join([mode, *map(str, totals)]))
        (root / "expected").write_text("\n".join(expected) + "\n")
        if engine == "rust":
            cmd = [str(Path("target/rename-rust").resolve()), "--bench", str(ROUNDS),
                   *(str(root/p) for p in paths)]
        else:
            cc = Path(os.environ["VALVALIA_COMPILER"])
            cmd = [str(cc), "run", str(HERE / "speed.vva"), "--no-store",
                   "--library-dir", str(cc.parent / "library"), "--engine", engine,
                   "--grant", "args", "--grant", "out", "--grant", "clock",
                   "--grant", f"files={root}", "--", str(ROUNDS), *paths]
        actual = subprocess.check_output(cmd, timeout=50, text=True).splitlines()
        samples = []
        for i, line in enumerate(actual):
            if line.startswith(("cold ", "reuse ")):
                actual[i], ns = line.rsplit(" ", 1)
                assert int(ns) > 0
                samples.append(int(ns))
        assert len(samples) == 6
        for a,b in zip(actual, expected, strict=True):
            assert a == b, (a, b)
        print(f"{engine} host={platform.node()} revisions={ROUNDS} total nanoseconds")
        for (label, *_), cold, reuse in zip(workloads(), samples[::2], samples[1::2]):
            print(label, cold, reuse)
        print("expected=6 completed=6 missing=0 complete")
        return len(samples)
