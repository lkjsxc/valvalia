"""Synthetic paired timing. All timed outputs are also compared byte for byte."""
import argparse
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import oracle

HERE = Path(__file__).resolve().parent


def workload(publications, batch_size, ranges=256):
    rows = ["run bench", "thread 0 main", "thread 1 io"]
    for v in range(publications):
        if v == 0:
            rows.append("map" + "".join(f" + {i} {i+1} f{i:03}" for i in range(ranges)))
        else:
            rows.append(f"map - 0 + 0 1 v{v:03}")
        for worker in range(2):
            rows.append(f"enqueue {worker} {batch_size}")
            for j in range(batch_size):
                leaf = 7 + (j + v * batch_size + worker) % (ranges - 7)
                rows.append(f"sample {worker} {j%7+1} 8 0 1 2 3 4 5 6 {leaf}")
        rows.append("drain 1 1")
    return "\n".join(rows) + "\n"


def run(engine, pubs, batch, policies, tmp):
    compiler = Path(os.environ["VALVALIA_COMPILER"])
    source = HERE / "timed.vva"
    command = [compiler, "run", source, "--no-store", "--library-dir", compiler.parent / "library",
               "--engine", engine, "--grant", "input", "--grant", "out", "--grant", "clock"]
    witness = tmp / "rust"
    subprocess.run(["rustc", "--edition=2024", "-O", HERE / "witness.rs", "-o", witness],
                   check=True, timeout=45)
    for mode in policies:
        text = mode + "\n" + workload(pubs, batch)
        expected = (oracle.replay(text) + "%%\n").encode()
        data = text.encode()
        rust = subprocess.run([witness], input=data, capture_output=True, check=True,
                              timeout=60, env={**os.environ, "TRACE_TIMING": "1"})
        if rust.stdout != expected:
            raise ValueError("Rust benchmark output differs")
        print("Rust ns", mode, rust.stderr.decode().strip(), flush=True)
        capture = tmp / f"{mode}.txt"
        with capture.open("wb") as output:
            subprocess.run(command, input=data, stdout=output, check=True, timeout=3600)
        *times, report = capture.read_bytes().split(b"\n", 3)
        if report != expected:
            raise ValueError(f"{mode} benchmark output differs")
        assert [line.split()[0] for line in times] == [b"parse", b"replay", b"report"]
        parse, replay, render = [int(line.split()[1]) for line in times]
        print(engine, pubs * batch * 2, mode, "ns parse replay report total",
              parse, replay, render, parse + replay + render, flush=True)
    print("complete", len(policies), "checked timings")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=("native", "interpreter"))
    p.add_argument("--publications", type=int, default=32)
    p.add_argument("--batch", type=int, default=64)
    p.add_argument("--policy", choices=("shared", "private"))
    args = p.parse_args()
    with TemporaryDirectory(dir="target") as directory:
        run(args.engine, args.publications, args.batch,
            [args.policy] if args.policy else ["shared", "private"], Path(directory))
