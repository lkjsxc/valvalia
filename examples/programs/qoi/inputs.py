"""Fetch the two upstream inputs outside Git, or verify a local copy."""
from hashlib import sha256
from pathlib import Path
import sys
from urllib.request import urlopen


PINS = {
    "qoi.h": (
        "https://raw.githubusercontent.com/phoboslab/qoi/ffb2d2cb74a1de60819b21b939f7209aa53e91c1/qoi.h",
        18326, "7de6fca1a285b1c20d38f2723dec8b774eb9f144edb9710800a95feeea09375a",
    ),
    "qoi_test_images.zip": (
        "https://qoiformat.org/qoi_test_images.zip",
        5654501, "bd557fb208222478d9eefcae59fb473d10e047fd7a8885fcff48861f86599165",
    ),
}


def pinned(directory, name, fetch=False):
    url, size, digest = PINS[name]
    path = directory / name
    download = fetch and not path.exists()
    if download:
        with urlopen(url, timeout=60) as response:
            data = response.read(size + 1)
    else:
        with path.open("rb") as source:
            data = source.read(size + 1)
    if len(data) != size or sha256(data).hexdigest() != digest:
        raise ValueError(f"wrong SHA-256 for {path}")
    if download:
        with path.open("xb") as output:
            output.write(data)
    return data


if __name__ == "__main__":
    dest = Path(sys.argv[1]).resolve()
    if dest.is_relative_to(Path(__file__).resolve().parents[3]):
        raise SystemExit("Choose a directory outside the repository")
    dest.mkdir(parents=True, exist_ok=True)
    for name in PINS:
        print(name, sha256(pinned(dest, name, fetch=True)).hexdigest())
