"""Each edit has one unchanged passing twin in twins.vva."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
# Good text, bad text, located checker reason, Nix phase, Nix diagnostic.
CASES = {
    "output": ("one.out", "one.dev", "18:24: E_TYPE unknown field",
               "eval", "attribute 'dev' missing"),
    "path": ("&file", '"plain text"', "7:13: E_TYPE type mismatch: expected path::StorePath",
             "eval", "doesn't represent an absolute path"),
    "dependency": ("script.use_output", "script.push",
                   "18:5: E_TYPE type mismatch: expected str, found forge::Output",
                   "build", "No such file or directory"),
    "system": ("forge::System::Linux64", '"linuz"', "13:5: E_TYPE type mismatch: expected forge::System",
               "build", "a 'linuz' with features"),
    "algorithm": ("[0u8; 32]", "[0u8; 64]", "9:15: E_TYPE constructor field type differs",
                  "eval", "wrong length for hash algorithm 'sha256'"),
    "duplicate": ("dev: two.dev", "out: two.dev", "19:13: E_TYPE duplicate field out",
                  "eval", "duplicate derivation output 'out'"),
}


def dependency_error(reason):
    # The IR checker prints a specialized method name and numeric type IDs.
    match = re.fullmatch(
        r"18:5: E_TYPE call forge::push\$origin_\S+"
        r" argument 2 expects &t(\d+), found &t(\d+)", reason)
    return match is not None and match[1] != match[2]


def check(nix):
    reasons = {}
    with tempfile.TemporaryDirectory(dir=HERE.parents[2] / "target") as folder:
        for source in HERE.glob("*.vva"):
            shutil.copy(source, folder)
        path = Path(folder) / "twins.vva"
        good = path.read_text()
        cmd = [os.environ["VALVALIA_COMPILER"], "check", path]
        subprocess.run(cmd, check=True, timeout=30)
        for key, (before, after, reason, _, _) in CASES.items():
            if good.count(before) != 1:
                raise AssertionError(before)
            path.write_text(good.replace(before, after))
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            actual = proc.stderr.partition("\n")[0].removeprefix(f"{path}:")
            if proc.returncode != 1:
                raise AssertionError((reason, proc.stderr, proc.stdout))
            if f"twins.vva:{reason}" in proc.stderr + proc.stdout:
                reasons[key] = reason
            elif key == "dependency" and dependency_error(actual):
                reasons[key] = actual
            else:
                raise AssertionError((reason, proc.stderr, proc.stdout))
    results = nix(r"""
        source=$1
        shift
        for key do
            expr="($source) \"$key\""
            nix-instantiate --parse -E "$expr" >/dev/null
            if drv=$(nix-instantiate -E "$expr" 2>/tmp/err); then
                echo build
                if nix-store --realise "$drv" 2>/tmp/err; then exit 1; fi
            else
                echo eval
            fi
            cat /tmp/err
            printf '\000'
        done
    """, (HERE / "mistakes.nix").read_text(), *CASES)
    for (key, case), record in zip(CASES.items(), results.decode().split("\0")[:-1], strict=True):
        _, _, _, phase, error = case
        if not record.startswith(phase + "\n") or error not in record:
            raise AssertionError((key, record))
        print(f"{key} refused at {reasons[key]}, Nix {phase} failure ({error})")
    return len(CASES)
