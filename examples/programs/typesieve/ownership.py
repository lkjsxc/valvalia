"""Make one lifetime or move mistake in each shared-source passing file."""
from pathlib import Path
import subprocess

DIRECTORY = Path(__file__).resolve().parent / "ownership"
CHANGES = {
    "arena": ("saved +", "*tree.level +", "E0506"),
    "loans": ("b.root, 5", "a.root, 5", "E0499"),
    "free": ("let first = ", "drop(ty);\n    let first = ", "E0505"),
    "move_env": ("env.clone()", "env", "E0382"),
    "name": ("&source[..2]", "&local[..2]", "E0515"),
}


def sources(tmp):
    for name, (before, after, code) in CHANGES.items():
        good = DIRECTORY / (name + ".vva")
        text = good.read_text()
        assert text.count(before) == 1
        bad = tmp / ("bad_" + name + ".vva")
        bad.write_text(text.replace(before, after))
        yield name, good, bad, code


DIAGNOSTICS = {
    "arena": "8:5: E_BORROW arena conflicts with shared borrow held by tree.level",
    "loans": "7:13: E_BORROW arena conflicts with exclusive borrow held by a",
    "free": "10:10: E_BORROW ty conflicts with shared borrow held by ids",
    "move_env": "8:5: E_MOVE env.*.slot is uninitialized or moved",
    "name": "1:1: E_BORROW local conflicts with shared borrow",
}


def refuse(command, expected):
    result = subprocess.run(command, text=True, capture_output=True, timeout=30)
    messages = result.stderr + result.stdout
    if result.returncode != 1 or expected not in messages:
        raise AssertionError((command, result.returncode, expected, messages[:800]))


def verify(tmp, compiler, engine):
    count = 0
    for name, good, bad, code in sources(tmp):
        rust = ["rustc", "--edition=2021", "-Awarnings"]
        exe = tmp / name
        subprocess.run([*rust, good, "-o", exe], check=True, timeout=30)
        subprocess.run([exe], check=True, timeout=10)
        refuse([*rust, bad, "--emit=metadata", "-o", tmp / (name + ".rmeta")],
               f"error[{code}]")
        subprocess.run([compiler, "run", good, "--no-store", "--engine", engine],
                       check=True, timeout=30)
        refuse([compiler, "check", bad, "--no-store"], DIAGNOSTICS[name])
        print(f"{engine} {name} accepted twin and rejected {code}", flush=True)
        count += 1
    assert count == len(DIAGNOSTICS) == 5
    print(f"complete {engine} {count}/5 ownership pairs", flush=True)
