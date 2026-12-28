"""Time the codec on binary input. Check both the wire and the decoded bytes."""
from pathlib import Path
import random
import sys
import tempfile
import zlib


def workloads():
    yield "rows", (b"\0" + b"redgreenblue"*8)*32
    rng = random.Random(1978)
    yield "mixed", b"".join(rng.randbytes(48) + b"abracadabra"*3 for _ in range(24))
    yield "wrap", bytes(range(256))*132


def measure(engine, root, model, run, compiler):
    ir = root / "speed.vvair"
    run([compiler, "ir", Path(__file__).with_name("speed.vva"), "-o", ir], b"")
    cmd = [compiler, "run", ir, "--engine", engine, "--grant", "input",
           "--grant", "out", "--grant", "clock"]
    for name, data in workloads():
        reply = run(cmd, data)
        header, body = reply.split(b"\n", 1)
        encode, decode, size, plain = map(int, header.split())
        member = body[:size]
        assert body[size:] == data and plain == len(data)
        assert zlib.decompress(member) == data
        request = f"unzip {member.hex()} {plain} 31\n".encode()
        assert run([model], request).strip() == data.hex().encode()
        print(f"TIME {engine} {name} {plain} bytes -> {size} -> {plain} "
              f"encode_ns={encode} decode_ns={decode}", flush=True)


if __name__ == "__main__":
    from check import COMPILER, HERE, run
    with tempfile.TemporaryDirectory(dir="target") as td:
        model = Path(td) / "model"
        run(["rustc", "--edition=2021", HERE / "model.rs", "-o", model], b"")
        measure(sys.argv[1], Path(td), model, run, COMPILER)
