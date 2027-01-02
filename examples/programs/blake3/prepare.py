"""Stage the pinned BLAKE3 files and the local callers outside the checkout."""
import argparse
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
REVISION = "5598db50296ffeb363f7fe37e81c99fa5eb35121"
BASE = f"https://raw.githubusercontent.com/BLAKE3-team/BLAKE3/{REVISION}"
PINS = {
    "reference_impl/reference_impl.rs": "6e89a18be72e3c4d838644e1796e04d896cb4a16bd7bb803d4380d7a363fbfd2",
    "test_vectors/test_vectors.json": "dcb91ea8accc77e6d6e632af7cdc1a99a9f3ae78cf648da595c7d064db32f624",
    "LICENSE_CC0": "a2010f343487d3f7618affe54f789f5487602331c0a8d03f49e9a7c547cf0499",
}


def upstream(directory=None):
    files = {}
    for path, digest in PINS.items():
        name = Path(path).name
        if directory is None:
            with urlopen(f"{BASE}/{path}", timeout=30) as response:
                data = response.read()
        else:
            data = (directory / name).read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"wrong SHA-256 for {name}")
        files[name] = data
    files["reference_impl.vva"] = files["reference_impl.rs"]
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory outside the checkout")
    parser.add_argument("--from-dir", type=Path, help="reuse three previously fetched files")
    args = parser.parse_args()
    target = args.directory.resolve()
    if target.is_relative_to(HERE.parents[2]):
        parser.error("choose an output directory outside the checkout")
    files = upstream(args.from_dir)
    for name in ("reference.rs", "main.vva"):
        files[name] = (HERE / name).read_bytes()
    target.mkdir(mode=0o700)
    for name, data in files.items():
        (target / name).write_bytes(data)
    print(f"complete {len(PINS)}/{len(PINS)} pins verified at {REVISION}, staged in {target}")


if __name__ == "__main__":
    main()
