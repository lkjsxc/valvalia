"""Run one engine, the shared Rust model and the written fixtures."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()


def run(cmd, data=b""):
    result = subprocess.run(cmd, cwd=ROOT, input=data, stdout=subprocess.PIPE,
                            timeout=50, check=True)
    return result.stdout


def rust_model(work):
    for module in HERE.glob("*.vva"):
        source = module.read_text()
        if module.name == "main.vva":
            source = source.split("pub fn main(")[0] + """
fn main() {
    use std::io::Read;
    let mut input = String::new();
    std::io::stdin().read_to_string(&mut input).unwrap();
    print!("{}", run(&input));
}
"""
        (work / module.with_suffix(".rs").name).write_text(source)
    binary = work / "model"
    run(["rustc", "--edition=2021", "-Awarnings", work / "main.rs", "-o", binary])
    return binary


def guards(work, through):
    cases = {"literal": ("E_PRIVACY", "E0451"), "alter": ("E_PRIVACY", "E0616"),
             "clear": ("E_PRIVACY", "E0616")}
    for module in HERE.glob("*.vva"):
        (work / module.name).write_bytes(module.read_bytes())
    for name, codes in cases.items():
        for kind in ("bad", "good"):
            extra = (HERE / "tests" / f"{name}.{kind}").read_text()
            for language, code in zip(("vva", "rs"), codes):
                path = work / f"probe.{language}"
                path.write_text((work / f"main.{language}").read_text() + extra)
                cmd = ([V, "check", path, "--no-store"] if language == "vva" else
                       ["rustc", "--edition=2021", "-Awarnings", "--emit=metadata",
                        path, "-o", work / "probe.rmeta"])
                p = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=25)
                msg = (p.stdout + p.stderr).decode()
                if kind == "bad":
                    if p.returncode <= 0 or code not in msg:
                        raise AssertionError((name, language, msg))
                elif p.returncode:
                    raise AssertionError((name, language, msg))
    print(f"{len(cases)} refusal pairs complete on valvalia and Rust")


def freshness(command, work):
    data = (HERE / "fixtures/fresh.in").read_bytes()
    expected = (HERE / "fixtures/fresh.out").read_bytes()
    if run(command, data) != expected:
        raise AssertionError("correct kernel failed freshness oracle")
    source = work / "kernel.vva"
    text = source.read_text()
    condition = "if !fresh(&ctx, &x.name) {"
    if text.count(condition) != 1:
        raise AssertionError("universal introduction guard changed")
    source.write_text(text.replace(condition, "if false {"))
    mutant = command.copy()
    mutant[2] = work / "main.vva"
    actual = run(mutant, data)
    wrong = b"p P(x) |- P(x)\nbad P(x) |- forall z0. P(z0)\n"
    if actual == expected or actual != wrong:
        raise AssertionError(("unexpected mutant behavior", actual))
    print("freshness oracle passed, mutant failed exactly", actual.decode().splitlines()[1])


def records(command, model):
    import re
    import oracle
    scripts = "".join((HERE / f"fixtures/{s}.in").read_text() for s in ("08", "09"))
    data = scripts.replace("proof ", "record ").encode()
    original = run([model], data)
    actual = run(command, data)
    if original != actual:
        raise AssertionError("record bytes differ from Rust")
    blocks = re.findall(r"^replay\n.*?^finish \d+\n", actual.decode(), re.M | re.S)
    if len(blocks) != 23:
        raise AssertionError(len(blocks))
    expected = "".join(oracle.verify(block) for block in blocks)
    base = (HERE / "fixtures/10.out").read_text().split("replay\n")[1].split("verified")[0]
    clean = "replay\n" + base
    oracle.verify(clean)
    bad = []
    for old, new, index in [
        ("0 assume", "1 assume", 0),
        ("1 impi", "1 trust", 1),
        ("impi 0", "impi 2", 1),
        ("P(x)\tP", "P(y)\tP", 0),
        ("|- P(x) ->", "|- Q ->", 1),
        ("alli 1 : x\t|- forall z0. P(z0) -> P(z0)",
         "alli 0 : x\tP(x) |- forall z0. P(z0)", 2),
        ("finish 3", "finish 2", 3),
    ]:
        corrupt = clean.replace(old, new, 1)
        assert corrupt != clean
        try:
            oracle.verify(corrupt)
        except (AssertionError, KeyError):
            pass
        else:
            raise AssertionError(corrupt)
        bad.append(corrupt)
        expected += f"invalid record at {index}\n"
    replay = "".join(blocks + bad).encode()
    for exe in [[model], command]:
        result = run(exe, replay)
        if result != expected.encode():
            raise AssertionError((expected, result))
    print(f"{len(blocks)} proof records, {len(bad)} tampered records complete")


def check(engine, through, work):
    model = rust_model(work)
    command = [V, "run", HERE / "main.vva", "--no-store", "--engine", engine,
               "--grant", "input", "--grant", "out"]
    inputs = b"terms\n"
    expected = b"f(x,#0) x() shared=true count=4\n"
    if through >= 2:
        inputs += b"subst\n"
        expected += b"#1 #0 free=0\ny #0 free=1\ny #0 free=1\n"
    for stage in range(3, through + 1):
        path = HERE / "fixtures" / f"{stage:02}"
        if path.with_suffix(".in").exists():
            inputs += path.with_suffix(".in").read_bytes()
            expected += path.with_suffix(".out").read_bytes()
    for executable in [[model], command]:
        actual = run(executable, inputs)
        if actual != expected:
            import difflib
            raise AssertionError("".join(difflib.unified_diff(
                expected.decode().splitlines(True), actual.decode().splitlines(True))))
    if through >= 10:
        records(command, model)
    if through >= 5:
        guards(work, through)
    if through >= 8:
        freshness(command, work)
    print(f"{engine} through {through} complete, {through} stages")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 11), required=True)
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as folder:
        check(args.engine, args.through, Path(folder))
