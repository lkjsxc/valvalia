"""Instantiate borrowing probes against the program's own modules."""
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
PRELUDE = """mod alphabet;
mod capture;
mod dfa;
mod error;
mod find;
mod matcher;
mod nfa;
mod parser;
mod prefix;
mod simulation;
mod syntax;

fn program() -> nfa::Program {
    match error::compile(b"(cat)") {
        Ok(p) => p,
        Err(_) => panic!("fixture pattern"),
    }
}
"""


def invalid(source):
    result = []
    edits = 0
    for line in source.splitlines():
        indent = line[:len(line) - len(line.lstrip())]
        if "// reject: " in line:
            line = line.replace("// reject: ", "")
        elif "// instead: " in line:
            line = indent + line.split("// instead: ")[1]
        elif "// omit" in line:
            line = ""
        else:
            result.append(line)
            continue
        edits += 1
        result.append(line)
    if edits != 1:
        raise AssertionError("expected one changed statement")
    return "\n".join(result) + "\n"


def prepare(temp):
    for module in HERE.glob("*.vva"):
        if module.stem not in ("main", "bench"):
            shutil.copyfile(module, temp / module.name)
    for case in sorted((HERE / "fixtures/ownership").glob("*.vva")):
        src = PRELUDE + case.read_text()
        (temp / case.name).write_text(src)
        (temp / ("bad_" + case.name)).write_text(invalid(src))


EXPECTED = {
    "alias": "29:18: E_BORROW a conflicts with exclusive borrow",
    "groups": "19:1: E_BORROW text conflicts with shared borrow",
    "iterator": "23:10: E_BORROW p conflicts with shared borrow held by hits.program",
    "span": "23:10: E_BORROW text conflicts with shared borrow held by span.bytes",
    "state": "24:5: E_BORROW cache conflicts with shared borrow held by set",
    "tree": "22:5: E_TYPE match is not exhaustive; missing enum variants: syntax::Node::Repeat",
}


def checks(cc, engine, temp):
    prepare(temp)
    if {f.stem for f in (HERE / "fixtures/ownership").glob("*.vva")} != EXPECTED.keys():
        raise AssertionError("ownership fixture inventory changed")
    for name, message in EXPECTED.items():
        bad = temp / f"bad_{name}.vva"
        rejected = subprocess.run([cc, "check", bad], stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, timeout=60, text=True)
        if rejected.returncode <= 0 or f"{bad.name}:{message}" not in rejected.stdout:
            raise AssertionError((name, rejected.returncode, rejected.stdout))
        grants = ["--grant", "out"]
        if name == "alias":
            grants.extend(["--grant", "threads=2"])
        cmd = [cc, "run", temp / f"{name}.vva", "--engine", engine, *grants]
        answer = subprocess.check_output(cmd, timeout=60)
        if answer != b"cat":
            raise AssertionError((name, answer))
        print(f"{engine} {name} rejected at {message}, twin wrote cat", flush=True)
    return 2 * len(EXPECTED)
