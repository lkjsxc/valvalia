"""Run from the repository root. Each command compares one complete transcript."""
import argparse
import difflib
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from oracle import session, resolve

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
MAIN = HERE / "main.vva"


def cases(stage):
    yield "capture", (FIX / "capture.py").read_text(), (FIX / "inspect.cmd").read_text(), None
    yield "spacing", "# a\n\n  # x\na_2   = f(0, 87) + (z) #hi", "tokens\nexport", None
    yield "empty", "", "tokens\nexport\nwhat\n", None
    for name, src, error in [
        ("zero", "n = 00\n", "zero 1 5"),
        ("indent", "\n  a = 0", "indent 2 3"),
        ("tab", "#\t", "character 1 2"),
        ("cr", "x=2\r\n", "character 1 4"),
        ("upper", "X=0", "character 1 1"),
        ("keyword", "x=for", "keyword 1 3"),
        ("limit", "#" * 8193, "size"),
        ("depth", " " * 68 + "x=1", "depth 1 69"),
        ("tokens", "x=1\n" * 342, "tokens 342 2"),
    ]:
        yield name, src, "tokens", f"error {error}\n"
    yield "commands", "", "export\n" * 129, "error commands\n"
    yield "script", "", "a" * 16385, "error size\n"

    if stage >= 2:
        yield "calls", "def f(a,b):\n    # w\n    return a + g(f(),(b+1))\n", "tokens", None
        for name, text, error in [
            ("body", "def f():\n# empty", "body 1 8"),
            ("short", "def f():\na=0", "body 2 1"),
            ("badlevel", "a=2\n    a=3", "indent 2 5"),
            ("duplicate", "def f(a,a):\n    return 0", "duplicate 1 9"),
            ("return", "return x", "return 1 1"),
            ("arg", "a=g(1,)", "syntax 1 7"),
            ("expression", "a=2+", "syntax 1 5"),
            ("deep", "a="+"("*17+"0"+")"*17, "expression 1 20"),
            ("multiline", "x=(\n    1)", "syntax 1 4"),
            ("adjacent", "x=2g", "syntax 1 4"),
            ("trailing", "x=f()()", "syntax 1 6"),
        ]:
            yield name, text, "export", f"error {error}\n"

    if stage >= 3:
        yield "scopes", (FIX / "scopes.py").read_text(), "tokens\nnames", None
        yield "repeat", "a=b\ndef b():\n    return a\nb=a\n", "names", None

    if stage >= 4:
        text = (FIX / "scopes.py").read_text()
        yield "inspect", text, "".join(f"inspect {i}\n" for i in (
            0, 1, text.index("f("), text.index("z"), text.index("x ="),
            text.rindex("z"), text.index("missing")+3, len(text))), None

    if stage >= 5:
        src = "def fun(aa,b):  # aa\n    aa = aa + b\n    return aa + missing"
        i = src.rindex("aa") + 1
        yield "preview", src, (f"preview {i} longer_name\npreview 8 b\npreview 8 pass\n"
                               f"preview {i} aB\npreview 2 name\npreview 8 aa\n"
                               f"preview {src.index('missing')} v\nexport"), None

    if stage >= 6:
        capture = (FIX / "capture.py").read_text()
        yield "unchanged", capture, (FIX / "capture.cmd").read_text(), None
        child = "def f(x):\n    def g(y):\n        return x+y\n    return g(x)\n"
        yield "child", child, "preview 6 y\npreview 6 long_name\n", None
        yield "merge", "a=1\nb=2\na=3\n", "preview 0 b\npreview 4 a", None
        yield "miss", "def f(x):\n    return y+x", "preview 6 y", None

    if stage >= 7:
        import itertools
        yield "rotate", "a=1\nb=2\nc=a+b\n", (
            "preview 0 b\npreview 0 b 4 a\npreview 0 b 4 c 8 a\n"
            "preview 0 b 10 x\npreview 4 a 0 c 8 b\n"), None
        for n, (arg, local) in enumerate(itertools.product("abc", repeat=2)):
            text = (f"a=1\ndef b({arg}):\n    def c():\n        {local}=a+b\n"
                    f"        return a+b+c\n    return c()+{arg}\n")
            bindings = [a.token for a in resolve(text).values()
                        if a.identity == str(a.token.number)]
            singles = [f"preview {t.start} {w}\n" for t in bindings for w in "abc"]
            swaps = [f"preview {a.start} {b.word} {b.start} {a.word}\n"
                     for a, b in itertools.combinations(bindings, 2)]
            script = "".join(singles + swaps)
            if stage >= 13:
                script = script.replace("\n", "\nexplain\nreview\n")
            yield f"generated{n}", text, script, None

    if stage >= 8:
        yield "history", "a = 1 # a\nb = a + 1", (
            "undo\napply 1 0 1\npreview 0 b\npreview 0 longer\napply 1 0 1\n"
            "apply 1 0 2\nexport\nnames\nundo\nexport\napply 1 0 2\n"
            "preview 0 c\nreopen\napply 1 2 3\npreview 0 d\napply 1 0 4\n"
            "apply 2 0 4\nexport\nundo\nstate\nexport"), None
        yield "reject", "a=1\nb=a", (
            "preview 0 c\npreview 0 b\napply 1 0 1\npreview 0 b 4 a\n"
            "apply 1 0 3\nexport\nundo\nexport"), None

    if stage >= 9:
        text = ("g=0\ndef f(x):\n    return g + miss + x\n"
                "def h():\n    def sub():\n        return g\n    return sub()\n"
                "def t():\n    return miss\n")
        yield "index", text, (f"audit\npreview {text.index('x')} longer\n"
                              "apply 1 0 1\naudit\nnames\nundo\naudit\nnames\n"), None
        yield "noindex", "a=b", "audit", None

    if stage >= 10:
        text = ("a=1 # old\n# keep\ndef f(x):\n    return x\n"
                "def h(z):\n    def i():\n        return z + miss\n    return i()")
        yield "global", text, ("names\nreplace 1 miss=7\naudit\nnames\nexport\n"
                               "replace 2 def f(p,q):|    s=p+q|    return s\n"
                               "audit\nnames\nexport\nundo\naudit\nundo\naudit\nexport"), None
        yield "invalid", text, ("preview 0 b\nreplace 1 n=\nreplace 1 z=2|j=3\n"
                                "replace 4 j=1\nstate\napply 1 0 1\naudit\nexport"), None

    if stage >= 13:
        yield "tour", (FIX / "capture.py").read_text(), (FIX / "tour.cmd").read_text(), None
        yield "script-chars", "x=1", "state\r\n", "error script\n"
        yield "output", "#" * 8192, "export\n" * 128, "error output\n"
        yield "oversize", "x=x", "preview 0 " + "z"*4097, None
        yield "selectors", "a=0", (
            "inspect +0\ninspect 3\npreview +0 z\nreplace +1 z=2\n"
            "preview 0 name\nreplace 1 x=\nreview\napply 1 0 1\nreview\nexport"), None
        yield "boundary", "x=7#" + " "*8188, (
            "preview 0 z\naudit\nreview\napply 1 0 1\npreview 0 longer_name\n"
            "undo\nstate\nexport"), None
        yield "paths", "x=1\na=x\nb=x\n", (
            "preview 6 t 8 x\naudit\nreview\napply 1 0 1\nexport\nundo\n"
            "preview 0 z 4 x 8 a\nreview\napply 1 2 2\naudit\nexport\n"), None


def compare(got, want, label):
    if got != want:
        diff = difflib.unified_diff(want.splitlines(True), got.splitlines(True),
                                    "expected", label, n=1)
        raise AssertionError("".join(diff)[:2000])


def invoke(engine, root, paths, main=MAIN, width=1):
    if engine == "rust":
        command = [str(Path("target/rename-rust").resolve()), *[str(root / p) for p in paths]]
    else:
        cc = Path(os.environ["VALVALIA_COMPILER"])
        command = [str(cc), "run", str(main), "--no-store", "--library-dir",
                   str(cc.parent / "library"), "--engine", engine, "--grant", "args",
                   "--grant", f"files={root}", "--grant", "out", "--grant", f"threads={width}", "--", *paths]
    return subprocess.run(command, stdout=subprocess.PIPE, check=True, timeout=300).stdout.decode()


def check(engine, items, width=1):
    with TemporaryDirectory(dir="target") as tmp:
        root = Path(tmp).resolve()
        paths = []
        expected = ""
        for name, text, script, want in items:
            src, cmd = name + ".py", name + ".cmd"
            (root / src).write_bytes(text.encode())
            (root / cmd).write_bytes(script.encode())
            paths.extend((src, cmd))
            expected += (session(text, script) if want is None else want) + "end\n"
        assert 0 < len(items) <= 64
        (root / "expected").write_text(expected)
        actual = invoke(engine, root, paths, width=width)
        compare(actual, (root / "expected").read_text(), engine)
        for i, (_, text, script, _) in enumerate(items):
            assert (root / paths[2*i]).read_bytes() == text.encode()
            assert (root / paths[2*i+1]).read_bytes() == script.encode()
        return len(expected)


def run(args):
    # A transcript counts only once every byte matches. Count controls
    # individually and the six timing workloads after checking their rows.
    items = list(cases(args.through)) if args.part in ("all", "cases") else []
    if args.shard is not None:
        items = items[args.shard::4]
    widths = []
    if args.part in ("all", "threads") and args.through >= 13:
        import scenarios
        widths = [args.width] if args.width else ([1] if args.engine == "rust" else [1, 2, 4])
        parallel = list(scenarios.cases())
    expected = len(items)
    if widths:
        expected += len(parallel) * len(widths)
    ownership = args.part in ("all", "controls") and args.through >= 12
    bench = args.part in ("all", "speed") and args.through >= 11
    if ownership:
        from mistakes import CASES, check as controls
        expected += 2 if args.case else 2 * len(CASES)
    if bench:
        from speed import speed
        expected += 6
    completed = 0
    prefix = f"{args.engine} through={args.through} expected={expected}"
    try:
        assert expected > 0
        for width in widths:
            size = check(args.engine, parallel, width)
            mode = "scoped" if args.engine == "rust" else f"threads={width}"
            completed += len(parallel)
            print(f"{args.engine} {mode} slots=2 expected={len(parallel)} "
                  f"completed={len(parallel)} missing=0 bytes={size} complete")
        if ownership:
            completed += controls(args.engine, args.case)
        if bench:
            completed += speed(args.engine)
        if items:
            size = check(args.engine, items)
            completed += len(items)
            print(f"{args.engine} editing expected={len(items)} completed={len(items)} "
                  f"missing=0 bytes={size} complete")
        assert completed == expected
    except Exception as exc:
        print(f"{prefix} completed={completed} missing={expected-completed} "
              f"failed {type(exc).__name__}", file=sys.stderr)
        raise
    print(f"{prefix} completed={completed} missing=0 complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native", "rust"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    parser.add_argument("--part", choices=["all", "cases", "speed", "controls", "threads"], default="all")
    parser.add_argument("--case")
    parser.add_argument("--width", type=int, choices=[1, 2, 4])
    parser.add_argument("--shard", type=int, choices=range(4))
    args = parser.parse_args()
    if args.width and (args.engine == "rust" or args.part != "threads"):
        parser.error("--width selects a valvalia grant for --part threads")
    if args.case and args.part != "controls":
        parser.error("--case requires --part controls")
    if args.shard is not None and args.part != "cases":
        parser.error("--shard requires --part cases")
    run(args)
