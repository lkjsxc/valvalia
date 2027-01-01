"""Run one compiler action. Reject stale proof, source or artifact on replay."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
BUILD = HERE.parents[2] / "target/fatwalk"
CARDS = BUILD / "input"
V = Path(os.environ["VALVALIA_COMPILER"]).resolve(strict=True)
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", f"cards={CARDS}", "--grant", "out", "--grant", "errors",
          "--grant", "status", "--grant", "args"]
ARTIFACT = {"rust": "reference", "check": None, "ir": "main.vvair", "native": "native"}


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def identity(action):
    rust = action == "rust"
    tool = V
    if rust:
        name = os.environ.get("RUSTC", "rustc")
        executable = shutil.which(name)
        if executable is None:
            raise RuntimeError(f"missing Rust compiler {name}")
        tool = Path(executable).resolve()
        if tool.name == "rustup":
            selected = subprocess.check_output([tool, "which", "rustc"], text=True)
            tool = Path(selected.strip()).resolve(strict=True)
    sources = sorted(HERE.glob("*.rs" if rust else "*.vva"))
    files = {p.name: digest(p) for p in sources}
    if not rust:
        library = V.parent / "library"
        libs = {str(p.relative_to(library)): digest(p) for p in sorted(library.rglob("*"))
                if p.is_file()}
        if not libs:
            raise RuntimeError("missing library")
        files["library"] = hashlib.sha256(json.dumps(libs).encode()).hexdigest()
    if rust:
        args = [tool, "--edition=2021", "-O", HERE / "reference.rs"]
    else:
        args = [tool, "build" if action == "native" else action, HERE / "main.vva", *FLAGS]
        if action == "native":
            args.extend(GRANTS)
    if ARTIFACT[action]:
        args.extend(["-o", BUILD / ARTIFACT[action]])
    return dict(compiler=digest(tool), argv=list(map(str, args)), inputs=files)


def receipt(action):
    return BUILD / f"{action}.json"


def verify():
    for action, name in ARTIFACT.items():
        proof = json.loads(receipt(action).read_bytes())
        if proof["identity"] != identity(action) or (name and digest(BUILD / name) != proof["sha256"]):
            raise RuntimeError(f"rebuild {action}")
        print(action, proof["sha256"] or "accepted", flush=True)


def build(action):
    CARDS.mkdir(parents=True, exist_ok=True)
    receipt(action).unlink(missing_ok=True)
    before = identity(action)
    start = time.perf_counter_ns()
    run = subprocess.run(before["argv"], capture_output=True)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    if run.returncode or run.stderr or run.stdout:
        sys.stdout.buffer.write(run.stdout)
        sys.stderr.buffer.write(run.stderr)
        raise RuntimeError(f"{action} exited {run.returncode} or emitted diagnostics")
    if before != identity(action):
        raise RuntimeError("inputs changed")
    name = ARTIFACT[action]
    proof = dict(identity=before, sha256=digest(BUILD / name) if name else None,
                 host=platform.node(), elapsed_ms=elapsed)
    receipt(action).write_text(json.dumps(proof, sort_keys=True, indent=2) + "\n")
    print(f"{action} host={proof['host']} elapsed_ms={elapsed:.3f} sha256={proof['sha256']}")
    print("complete expected=1 completed=1 results=1")


if __name__ == "__main__":
    try:
        build(sys.argv[1])
    except Exception as error:
        print(f"failed expected=1 completed=0 results=0 reason={error}", file=sys.stderr)
        sys.exit(1)
