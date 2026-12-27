"""Compare the translated filter and backtrace with a pinned build of fzy."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PIN = "34b88869d022e861da4846c4463aea3ddfb3ff30"
WIDTHS = (1, 4)
# The middle pair crosses both a 512-entry C batch and the valvalia split.
CASES = [
    ("a", [b"x"] * 511 + [b"az", b"ab"] + [b"x"] * 511),
    ("", [b"", b"z", b"aa", b"AA", b"", b"aa"]),
    ("a", [b"a", b"A", b"", b"ab", b"az", b"a" + b"x"*1023, b"a" + b"x"*1024,
           b"/a", b".a", b"aA", b"bA", b"_a", b"-a", b" a", b"za", b"az"]),
    ("A", [b"a", b"A", b"a_A", b"abc", b"AZ", b"A.a"]),
    ("abc", [b"abc", b"a/a/b/c/c", b"a_bc", b"abc.def", b"ab_bc", b"no"]),
    ("amor", [b"app/models/order", b"app/mOdels/zRder", b"amor", b"a m o r"]),
    ("aa", [b"*a*aa", b"a/aa", b"baAa", b"aa", b"a", b"aAa", b"*a.a"]),
    ("zz", [b"az", b"za", b"no match"]),
]
FILTERS = [(flags + ["-e", query], sep.join(rows))
           for query, rows in CASES
           for sep, mode in [(b"\n", []), (b"\0", ["-0"])]
           for flags in (mode, mode + ["-s"])]
FILTERS += [
    (["-0sea"], b"az\0a\nb\0ab\0"),
    (["--show-matches=a", "--show-scores", "--read-null"], b"a\0b\0"),
    (["--show-matches", "a"], b"ab\0az\n"),
    (["-e", ""], b""),
]
TRACES = [(query, b"\0".join(rows)) for query, rows in CASES]
TRACES += [("amo", b"app/models/foo"), ("as", b"tags\0examples.txt"), ("foo", b"foo")]
TIE = (["-e", "a"], b"az\nab\n")
EXPECTED = 2 * len(WIDTHS) * (2 * len(FILTERS) + len(TRACES) + 1) + 2


def upstream(repo, work):
    # Always use the pinned tree, including the original Makefile and config.
    git = ["git", "--no-replace-objects", "-C", repo]
    source = work / "c"
    (source / "src").mkdir(parents=True)
    for path in subprocess.check_output(
            git + ["ls-tree", "-r", "--name-only", PIN, "src", "Makefile", "LICENSE"],
            text=True).splitlines():
        (source / path).write_bytes(subprocess.check_output(git + ["show", f"{PIN}:{path}"]))
    if (source / "LICENSE").read_bytes() != (HERE / "LICENSE").read_bytes():
        raise ValueError("fzy license changed")
    subprocess.run(["make", "-s", "-j1", "fzy"], cwd=source, check=True)
    subprocess.run(["cc", "-std=c99", "-Isrc", HERE / "positions.c", "src/match.o",
                    "-o", "positions"], cwd=source, check=True)
    return source


def replace(path, before, after):
    text = path.read_text()
    if text.count(before) != 1:
        raise ValueError(f"expected one {before!r} in {path}")
    path.write_text(text.replace(before, after))


def run(cmd, case):
    args, data = case
    result = subprocess.run([*cmd, *args], input=data, stdout=subprocess.PIPE, timeout=60)
    if result.returncode:
        raise ValueError(f"{cmd} {args}: status {result.returncode}, expected 0")
    return result.stdout


def engines(compiler, work, root):
    ir = work / (root + ".vvair")
    subprocess.run([compiler, "ir", work / (root + ".vva"), "-o", ir], check=True)
    if not any(line.startswith("@") and line.endswith(" par") for line in ir.read_text().splitlines()):
        raise ValueError("missing parallel call")
    for width in WIDTHS:
        grants = ["--grant", "args", "--grant", "input", "--grant", "out",
                  "--grant", f"threads={width}"]
        if root == "main":
            grants += ["--grant", "status"]
        exe = work / f"{root}-{width}"
        subprocess.run([compiler, "build", ir, *grants, "-o", exe], check=True)
        yield f"native/{width}", [exe]
        yield f"interpreter/{width}", [compiler, "run", ir, "--engine", "interpreter", *grants, "--"]


def refusal(compiler, work, root, code, reason, bad, good):
    path = work / (root + ".vva")
    result = subprocess.run([compiler, "check", path], text=True, capture_output=True)
    error = result.stdout + result.stderr
    if result.returncode != 1 or not any(code in line and reason in line for line in error.splitlines()):
        raise ValueError(f"expected {code} {reason}, got {error}")
    replace(path, bad, good)
    subprocess.run([compiler, "check", path], check=True)


def verify(compiler, repo, work):
    c = upstream(repo, work)
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, work / path.name)
    filters = [(case, run([c / "fzy"], case)) for case in FILTERS]
    traces = [(([q], data), run([c / "positions"], ([q], data))) for q, data in TRACES]
    if run([c / "fzy"], TIE) != b"az\nab\n":
        raise ValueError("unexpected C tie order")
    for label, root, cases in [("positions and indices", "positions", traces),
                               ("chunk 512", "main", filters), ("chunk 1", "main", filters)]:
        if label == "chunk 1":
            replace(work / "main.vva", "BATCH_SIZE: usize = 512", "BATCH_SIZE: usize = 1")
        for engine, cmd in engines(compiler, work, root):
            for case, expected in cases:
                actual = run(cmd, case)
                if actual != expected:
                    raise ValueError(f"{label} {engine} {case[0]}: {expected!r} != {actual!r}")
                yield 1
            print(f"{label} {engine}: {len(cases)} matched", flush=True)
    replace(work / "choices.vva", "a.ordinal.cmp(&b.ordinal)", "a.text.cmp(&b.text)")
    for engine, cmd in engines(compiler, work, "main"):
        if run(cmd, TIE) != b"ab\naz\n":
            raise ValueError(f"{engine}: lexical control did not reverse the C result")
        yield 1
    refusal(compiler, work, "live", "E_BORROW", "hits[..].text", "input[0] = b'z';", "")
    yield 1
    refusal(compiler, work, "output", "E_AUTHORITY", "par cannot transfer",
            'par { worker(&mut out, b"ab"), scoring::has_match(b"a", b"az") };',
            'worker(&mut out, b"ab");')
    yield 1


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: check.py COMPILER FZY_GIT_CHECKOUT")
    os.environ["LC_ALL"] = "C"
    completed = 0
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for count in verify(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp)):
                completed += count
        if completed != EXPECTED:
            raise ValueError("incomplete coverage")
    except Exception as exc:
        print(f"failed {completed}/{EXPECTED}: {exc}", file=sys.stderr)
        raise
    print(f"complete {completed}/{EXPECTED} including four lexical reversals and two refusals")
