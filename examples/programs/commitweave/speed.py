"""Same one-file history, three timed phases and independent byte checks."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

from oracle import Model, make_pack, unpack

HERE = Path(__file__).resolve().parent
PHASES = ["commits", "history", "repack"]


def workload(count):
    model = Model({})
    commands = []
    for i in range(1, count + 1):
        data = f"item number {i:04d}, common ending\n".encode()
        for line in [f"add f {data.hex()}", f"commit {i} - edit {i}"]:
            commands.append(line)
            model.command(line)
    script = ("\n".join(commands) + "\n").encode()
    log = model.command("log").encode()
    pack, _ = make_pack(model.store)
    assert unpack(pack) == model.store
    return script, model.store, log, pack


def measure(name, cmd, work, script, loose, log, pack):
    root = work / name
    root.mkdir()
    if name == "rust":
        cmd.append(root)
    else:
        cmd.extend(["--grant", f"files={root}"])
    print(f"running {name}, {len(loose)} objects", flush=True)
    result = subprocess.run(cmd, input=script, stdout=subprocess.PIPE, check=True,
                            timeout=3600).stdout
    times = []
    for phase in PHASES:
        row, result = result.split(b"\n", 1)
        label, ns = row.decode().split()
        assert label == phase, (label, phase)
        times.append(int(ns))
    assert result == log, (name, "history mismatch")
    assert (root / "objects.cwp").read_bytes() == pack, (name, "pack mismatch")
    assert len(list(root.glob("??/*"))) == len(loose)
    for key, raw in loose.items():
        assert (root / key[:2] / key[2:]).read_bytes() == raw, (name, key)
    summary = " ".join(f"{phase}={ns}" for phase, ns in zip(PHASES, times))
    print(f"verified {name} ns {summary} total={sum(times)}", flush=True)
    return times


def run(engine, work, count=2000):
    data = workload(count)
    (work / "expected-log").write_bytes(data[2])
    (work / "expected-pack").write_bytes(data[3])
    rustc = os.environ.get("RUSTC", str(Path.home() / ".cargo/bin/rustc"))
    exe = work / "speed-model"
    subprocess.run([rustc, "-O", "--edition=2021", HERE / "model.rs", "-o", exe],
                   check=True, timeout=90)
    reference = measure("rust", [exe], work, *data)
    cmd = [os.environ["VALVALIA_COMPILER"], "run", HERE / "main.vva",
           "--entry", "speed", "--engine", engine,
           "--grant", "clock", "--grant", "input", "--grant", "out"]
    actual = measure(engine, cmd, work, *data)
    slowest = PHASES[actual.index(max(actual))]
    print(f"{count} edits, {engine}/rust {sum(actual)/sum(reference):.3f}, "
          f"slowest {slowest}", flush=True)


def reduction(engine):
    cmd = [os.environ["VALVALIA_COMPILER"], "run", HERE / "fixtures/rotations.vva",
           "--engine", engine, "--grant", "clock", "--grant", "out"]
    tag, old, new, result = subprocess.check_output(cmd, timeout=55).split()
    assert tag == b"rotations"
    x = 0x67452301
    for i in range(16384):
        x ^= i
        x = ((x << 1) | (x >> 31)) & 0xffffffff
        x = (((x << 5) | (x >> 27)) + i) & 0xffffffff
        x = ((x << 30) | (x >> 2)) & 0xffffffff
    assert int(result) == x
    print(f"{engine} rotation ns before={int(old)} after={int(new)} value={x}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--count", type=int, default=2000)
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as tmp:
        run(args.engine, Path(tmp), args.count)
