"""Run each passing twin, then make exactly one ownership or authority mistake."""
from pathlib import Path
import subprocess

CASES = {
    "project": ("row.package", "row.project", "project.vva:2:1: E_BORROW text", "E0515"),
    "catalogue": ("book[0]", "local[0]", "catalogue.vva:1:1: E_BORROW local", "E0515"),
    "path": ('other.push("io")', 'path.push("io")', "path.vva:6:5: E_BORROW path", "E0502"),
    "request": ("accepted, number", "accepted, message.number", "request.vva:7:5: E_MOVE message.number", "E0382"),
    "stacks": ("&mut left, &mut right", "&mut left, &mut left", "stacks.vva:9:21: E_BORROW left", "E0499"),
    "input": ("par { other(),", "par { read(&mut input),", "input.vva:8:22: E_AUTHORITY par cannot transfer capabilities", None),
}


def check_case(argv, code=None):
    result = subprocess.run(argv, input=b"x", capture_output=True, timeout=25)
    if code is None:
        assert result.returncode == 0, result.stderr.decode()
    else:
        error = result.stderr.decode().splitlines()[0]
        print(error, flush=True)
        assert result.returncode > 0 and code in error and not result.stdout, error
        assert "R000" not in error


def run(compiler, engine, work):
    def command(source):
        return [compiler, "run", source, "--no-store", "--library-dir",
                compiler.parent / "library", "--engine", engine]

    # Amortize the library parse by running all good modules in one image.
    # Keep refusals in separate programs to pin their first diagnostic.
    sources = {}
    driver = []
    calls = []
    for case in CASES:
        text = (Path(__file__).parent / "mistakes" / (case + ".vva")).read_text()
        sources[case] = text
        driver.append(f"mod case_{case} {{\n" + text.replace("fn main(", "pub fn run(") + "}")
        argument = "input" if case == "input" else ""
        calls.append(f"case_{case}::run({argument});")
    driver.append("fn main(input: Stdin) { " + " ".join(calls) + " }")
    good = work / "controls.vva"
    good.write_text("\n".join(driver))
    check_case([*command(good), "--grant", "input"])
    for case, (old, new, vva, rust) in CASES.items():
        original = sources[case]
        assert original.count(old) == 1
        source = work / (case + ".vva")
        if rust:
            source.write_text(original)
            exe = work / case
            build = ["rustc", "--edition=2021", "-Awarnings", source, "-o", exe]
            check_case(build)
            check_case([exe])
        source.write_text(original.replace(old, new))
        grant = ["--grant", "input"] if case == "input" else []
        check_case([*command(source), *grant], vva)
        if rust:
            check_case(build, rust)
    print(f"complete {engine} passing/refused pairs={len(CASES)} Rust shared pairs=5")
