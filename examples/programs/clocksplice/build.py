"""One build per invocation. Keep the receipt and the artifact together."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BUILD = ROOT / "target" / "clocksplice"
V = Path(os.environ["VALVALIA_COMPILER"]).resolve(strict=True)
LIB = V.parent / "library"
FLAGS = ["--no-store", "--library-dir", str(LIB)]
GRANTS = ["--grant", "input", "--grant", "out", "--grant", "status"]
OUTPUT = {"check": None, "rust": "reference", "ir": "clock.vvair", "native": "native"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    return sha(path.read_bytes())


def sources(root, pattern):
    return {str(p.relative_to(root)): digest(p) for p in sorted(root.rglob(pattern)) if p.is_file()}


def identity(obj):
    return sha(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode())


def atomic(path, obj):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        json.dump(obj, f, sort_keys=True, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def inputs():
    rust = Path(shutil.which("rustc")).absolute()
    library = sources(LIB, "*")
    if not library:
        raise ValueError("missing compiler library")
    vva = {"compiler": digest(V), "library": identity(library),
           "source": sources(HERE, "*.vva")}
    rs = {"rustc": digest(rust), "version": subprocess.check_output([rust, "-Vv"]).decode(),
          "source": sources(HERE, "*.rs")}
    return {"rust": rs, "check": vva, "ir": vva, "native": vva}


def command(kind):
    main = str((HERE / "main.vva").relative_to(ROOT))
    if kind == "rust":
        return ["rustc", "--edition=2021", "-O", "-C", "overflow-checks=yes",
                str((HERE / "reference.rs").relative_to(ROOT))]
    op = "build" if kind == "native" else kind
    return [str(V), op, main, *FLAGS, *(GRANTS if kind == "native" else [])]


def specification(kind, snapshot):
    return {"inputs": snapshot[kind], "argv": command(kind), "builder": digest(Path(__file__))}


def verify_artifact(path, expected):
    if path.is_symlink() or not path.is_file() or digest(path) != expected:
        raise ValueError(f"stale artifact {path.name}")


def receipts():
    result = {}
    snapshot = inputs()
    for kind, name in OUTPUT.items():
        proof = json.loads((BUILD / f"{kind}.json").read_text())
        if proof["spec"] != specification(kind, snapshot):
            raise ValueError(f"stale build inputs for {kind}")
        if name:
            verify_artifact(BUILD / name, proof["artifact"])
        result[kind] = proof
    return result


def build(kind):
    BUILD.mkdir(parents=True, exist_ok=True)
    receipt = BUILD / f"{kind}.json"
    receipt.unlink(missing_ok=True)
    spec = specification(kind, inputs())
    name = OUTPUT[kind]
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        dest = Path(work) / (name or "unused")
        argv = spec["argv"] + (["-o", str(dest)] if name else [])
        start = time.perf_counter()
        p = subprocess.run(argv, cwd=ROOT, capture_output=True)
        elapsed = time.perf_counter() - start
        if p.returncode or p.stdout or p.stderr:
            raise RuntimeError(f"{kind} exit {p.returncode}\n{p.stdout.decode()}{p.stderr.decode()}")
        if spec != specification(kind, inputs()):
            raise ValueError("inputs changed during build")
        artifact = None
        if name:
            if kind == "ir" and not dest.read_bytes().startswith(b"valvalia-ir 1\n"):
                raise ValueError("unexpected IR header")
            artifact = digest(dest)
            os.replace(dest, BUILD / name)
        if list(Path(work).iterdir()):
            raise ValueError("unexpected build output")
        atomic(receipt, {"spec": spec, "artifact": artifact})
        print(f"complete expected=1 completed=1 kind={kind} seconds={elapsed:.6f} "
              f"host={platform.node()} spec={identity(spec)} artifact={artifact}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=OUTPUT)
    step = parser.parse_args().kind
    try:
        build(step)
    except Exception as exc:
        print(f"failed expected=1 completed=0 kind={step} reason={exc}")
        raise
