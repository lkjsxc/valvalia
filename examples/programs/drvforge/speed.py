"""Independent store and output directory for each engine's comparison."""
import io
from pathlib import Path
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent


def run(engine, program, nix, count=10_000):
    expression = f'({(HERE / "benchmark.nix").read_text()}) {count}'
    stream = nix(r"""
        start=$(date +%s%N)
        nice -n 19 nix-instantiate -E "$1" > /tmp/paths
        finish=$(date +%s%N)
        echo "$((finish-start))"
        tar -cf - -T /tmp/paths
    """, expression, timeout=600)
    first, archive = stream.split(b"\n", 1)
    reference = int(first)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
        expected = {Path(item.name).name: tar.extractfile(item).read() for item in tar}
    if len(expected) != count:
        raise AssertionError(f"{len(expected)} distinct files, expected {count}")
    print(f"Nix {count} derivations in {reference/1e9:.6f}s", flush=True)
    with tempfile.TemporaryDirectory(dir=HERE.parents[2] / "target") as folder:
        times = program(engine, str(count), entry="bench",
                        grants=[f"files={folder}", "clock", "out"], timeout=10800)
        elapsed, hashing, checksum, writing = map(int, times.split())
        root = Path(folder)
        for i in range(128):
            probe = root / f"probe-{i}"
            if probe.read_bytes() != bytes([127]) + bytes(268):
                raise AssertionError(probe)
            probe.unlink()
        names = {p.name for p in root.iterdir()}
        if names != expected.keys():
            raise AssertionError(f"store paths differ, e.g. {next(iter(names ^ expected.keys()))}")
        for name, body in expected.items():
            if (root / name).read_bytes() != body:
                raise AssertionError(f"raw ATerm differs at {name}")
    print(f"{engine} {count} files in {elapsed/1e9:.6f}s, {elapsed/reference:.4f}x Nix time, "
          f"{count} matching paths and bodies")
    print(f"ns/item: full {elapsed/count:.1f}, four SHA-256 calls {hashing/128:.1f} "
          f"(sum {checksum}), create/write/close {writing/128:.1f}")
    return count
