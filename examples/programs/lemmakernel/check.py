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
            raise AssertionError((executable, expected, actual))
    if through >= 5:
        guards(work, through)
    print(f"{engine} through {through} complete, {through} stages")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 7), required=True)
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as folder:
        check(args.engine, args.through, Path(folder))
