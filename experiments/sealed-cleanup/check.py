"""Replay authenticated native builds and raw two-unit interpretation."""
from collections import Counter
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

from advice import header_only, review
from records import Unit, digest, need, payload

HERE = Path(__file__).resolve().parent
CLIENTS = {"app": "k d t a b c out", "unused": "k d t out"}
# One provider edit at a time. '|' marks the boundary before caller disposal.
OK = "accepted f3@26:33 field 1 from argument 1, residual drop f3@27:33, key minus "
CASES = {
    "base": (None, "1234|", "124|3", OK + "1"),
    "read": (("self.key.id - 1u8", "match &self.data { Slot::Full(p) => p.id - 1u8, "
              "Slot::Empty => self.key.id - 1u8 }"), "2234|", "124|3",
             'refused cleanup uses "data" at f1@11:27'),
    "order": (("data: Slot, tail: Slot", "tail: Slot, data: Slot"), "1243|", "124|3",
              "refused order (0, 2, 1) at f2@19:9, f3@26:33 field 2 from argument 1"),
    "tail": (("&mut self.data", "&mut self.tail"), "1234|", "123|4",
             'refused takes "tail" at f3@26:33 field 2 from argument 2'),
    "key": (("self.key.id - 1u8", "self.key.id - 0u8"), "2234|", "224|3", OK + "0"),
}
PROVIDER = ("--unit-provider", "owner.vvair", "--no-store")


def invoke(cwd, *args):
    p = subprocess.run(args, cwd=cwd, capture_output=True)
    if p.returncode or p.stderr:
        raise RuntimeError(f"{cwd} {args} exit={p.returncode} {p.stderr.decode()}")
    return p.stdout


def records(folder, fresh):
    # A warm store can still contain the original pair. Select by the exact
    # record names from this edit's empty-store build and compare the bytes.
    pair = sorted((fresh / "store").glob("valvalia-unit-interface-7-*"))
    need(len(pair) == 2, "fresh interface count")
    units = {}
    for reference in pair:
        path = folder / "store" / reference.name
        need(payload(path) == payload(reference), "warm interface")
        unit = Unit(path)
        need(unit.name in ("owner", "app") and unit.name not in units, "unit pair")
        units[unit.name] = unit
        print(unit.name, "link", unit.identity, "input", unit.input, "body", unit.body,
              "admission", unit.admission, "native", unit.native)
        for suffix, text in ((".vvair", unit.program.ir), (".header", unit.header.ir)):
            file = folder / (unit.name + suffix)
            file.write_text(text)
            print("file", folder.name + "/" + file.name, digest(file.read_bytes()))
    return units["owner"], units["app"]


def build(compiler, folder, client, source, grants, baseline, name):
    src = folder / "src"
    src.mkdir(parents=True)
    (src / "owner.vva").write_text(source)
    shutil.copyfile(HERE / (client + ".vva"), src / "app.vva")
    shutil.copyfile(HERE / "units.vva", src / "units.vva")
    store = folder / "store"
    if baseline:
        shutil.copytree(baseline / "store", store)
        checked = int(name != "base")
    else:
        store.mkdir()
        checked = 2
    stats = invoke(folder, compiler, "build-units", "units.vva", "--source-dir", "src", "--no-library",
                   "--store", "store", "--store-key", folder.parent / "scratch", *grants, "-o", "image")
    need(stats == (f"VALVALIA_UNITS checked={checked} reused={2-checked} "
                   f"emitted={checked} total=2\n").encode(), f"{folder} reuse {stats!r}")
    native = invoke(folder, "./image")
    print(folder.name, stats.decode().strip(), "source", digest(source.encode()),
          "image", digest((folder / "image").read_bytes()), "native", native)
    return native


def stale(compiler, folder, old, args, native, reordered):
    check = [compiler, "check", old, *PROVIDER]
    run = [compiler, "run", old, *PROVIDER, *args]
    if reordered:
        error = f"{old}:1:1: E_UNIT imported type differs from its authenticated definition\n".encode()
        for cmd in (check, run):
            p = subprocess.run(cmd, cwd=folder, capture_output=True)
            need((p.returncode, p.stdout, p.stderr) == (1, b"", error), f"stale refusal {p}")
        print("stale refused", error.decode().strip())
        return "refused"
    need(invoke(folder, *check) == b"" and invoke(folder, *run) == native, "stale check or trace")
    print("stale accepted", native)
    return "accepted"


def compare(original, pair, reordered):
    first, client = original
    owner, app = pair
    need((first.identity, first.seals, first.layouts, first.effects)
         == (owner.identity, owner.seals, owner.layouts, owner.effects), "provider link facts")
    need((client.admission, client.native) == (app.admission, app.native), "client reuse keys")
    for before, now in ((first.header.ir, owner.header.ir), (client.input, app.input),
                        (client.body, app.body), (client.program.ir, app.program.ir)):
        need((before != now) == reordered, "exact binding change")
    if reordered:
        old = '"key" 18 "data" 20 "tail" 20'
        new = '"key" 18 "tail" 20 "data" 20'
        need(client.program.ir.replace(old, new) == app.program.ir, "other client changes")


def run(compiler, root, counts):
    print("compiler", compiler, digest(compiler.read_bytes()))
    for path in sorted(HERE.iterdir()):
        if path.suffix in (".py", ".vva", ".md"):
            print("input", path.name, digest(path.read_bytes()))
    providers = {}
    for client, names in CLIENTS.items():
        grants = [arg for cap in names.split() for arg in ("--grant", cap)]
        args = ["--entry", "app::main", "--engine", "interpreter", *grants]
        baseline = root / (client + "-base-fresh")
        for name, (edit, keep, take, expected) in CASES.items():
            source = (HERE / "owner.vva").read_text()
            if edit:
                need(source.count(edit[0]) == 1, "fixture drift")
                source = source.replace(*edit)
            fresh = root / f"{client}-{name}-fresh"
            for folder in (fresh, root / f"{client}-{name}-warm"):
                warm = folder != fresh
                native = build(compiler, folder, client, source, grants, baseline if warm else None, name)
                pair = records(folder, fresh)
                owner, app = pair
                if folder == baseline:
                    original = pair
                compare(original, pair, name == "order")
                evidence = (owner.body, owner.identity)
                need(providers.setdefault(name, evidence) == evidence, "provider drift")
                trace = invoke(folder, compiler, "run", "app.vvair", *PROVIDER, *args)
                output = keep + "\n" + (take + "\n" if client == "app" else "")
                need(trace == native == output.encode(), f"traces {trace!r} {native!r} vs {output!r}")
                print("interpreter", trace)
                if warm:
                    need((folder / "image").read_bytes() == (fresh / "image").read_bytes(), "warm ELF")
                    verdict = stale(compiler, folder, baseline / "app.vvair", args, native, name == "order")
                    counts["stale"][verdict] += 1
                header = header_only(owner.header)
                verdict = review(owner, app, client == "app")
                print("header", header, "body", verdict)
                need(header.split()[0] == ("refused" if name == "order" else "unknown"), header)
                need(verdict == expected, verdict)
                counts["header"][header.split()[0]] += 1
                counts["body"][verdict.split()[0]] += 1
    need(len(set(providers.values())) == len(CASES), "distinct provider bodies")
    need(counts == {"stale": {"accepted": 8, "refused": 2}, "header": {"unknown": 16, "refused": 4},
                    "body": {"accepted": 8, "refused": 12}}, "coverage")


if __name__ == "__main__":
    counts = {name: Counter() for name in ("body", "header", "stale")}
    status = "failed reason=interrupted"
    try:
        if len(sys.argv) != 2:
            raise ValueError("usage: check.py PATH_TO_VALVALIA")
        os.umask(0o077)
        Path("target").mkdir(exist_ok=True)
        root = Path(tempfile.mkdtemp(dir="target", prefix="sealed-cleanup-")).resolve()
        print("artifacts", root)
        scratch = root / "scratch"
        scratch.write_bytes(os.urandom(32))
        try:
            run(Path(sys.argv[1]).resolve(), root, counts)
        finally:
            scratch.unlink()
        status = "complete reason=all_checks_matched"
    except Exception as exc:
        status = f"failed reason={exc!r}"
        sys.exit(1)
    finally:
        print(f"expected=20 completed={sum(counts['body'].values())}",
              f"results={sum(sum(c.values()) for c in counts.values())}",
              {name: dict(c) for name, c in counts.items()}, "status=" + status)
