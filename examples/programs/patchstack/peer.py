"""Use an exact Git archive, never a neighboring checkout."""
import subprocess

REVISION = "c921a50ed2a5cf4074b6a55307d778f8628639a5"
PEER = "examples/programs/treeimage"


def extract(root):
    root.mkdir()
    data = subprocess.run(["git", "archive", REVISION, PEER, "LICENSE", "NOTICE"],
                          stdout=subprocess.PIPE, check=True, timeout=20).stdout
    subprocess.run(["tar", "-xf", "-", "-C", root], input=data, check=True, timeout=20)
    return root / PEER


def roundtrip(test, compiler, ir, source, files):
    dest = test.root / "image"
    out = test.root / "get"
    comparison = test.root / "compared"
    for directory in (dest, out, comparison):
        directory.mkdir()

    def run(command, origin=dest, target=out):
        return subprocess.run([compiler, "run", ir, "--engine", test.engine,
                               "--grant", f"source={origin}", "--grant", f"dest={target}",
                               "--grant", "input", "--grant", "out"],
                              input=command.encode() + b"\n", timeout=100, check=True,
                              stdout=subprocess.PIPE).stdout

    assert run("pack", source, dest) == b"ok 1\n"
    assert run("check") == b"ok 1\n"
    test.count += 2
    directories = set()
    for name in files:
        parts = name.split("/")
        for depth in range(1, len(parts)):
            directories.add("/".join(parts[:depth]))
    expected = []
    inode = 0
    for name in sorted(directories.union(files), key=lambda name: name.split("/")):
        if name in directories:
            expected.append(f"d {name}\n")
        else:
            inode += 1
            expected.append(f"f {name} {inode} {len(files[name])} 1\n")
    listing = run("list")
    assert listing == "".join(expected).encode(), listing
    test.count += 1
    for row in listing.decode().splitlines():
        if row.startswith("d "):
            continue
        _, name, _, length, _ = row.split()
        payload = run(f"get {name}")
        assert len(payload) == int(length)
        assert files[name] == payload
        target = comparison / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        test.count += 1
    assert not list(out.iterdir())
    return comparison


def restore(test, compiler, ir, source, files):
    root = test.root / "saved"
    root.mkdir()
    packed, edited, restored, out, comparison = [root / name for name in ("a", "b", "c", "out", "copy")]
    for directory in (packed, edited, restored, out, comparison):
        directory.mkdir()

    def expect(origin, target, command, expected):
        payload = subprocess.run([compiler, "run", ir, "--engine", test.engine,
                                  "--grant", f"source={origin}", "--grant", f"dest={target}",
                                  "--grant", "input", "--grant", "out"],
                                 input=command.encode() + b"\n", timeout=100, check=True,
                                 stdout=subprocess.PIPE).stdout
        assert payload == expected, (command, payload, expected)
        test.count += 1
        return payload

    expect(source, packed, "pack", b"ok 1\n")
    expect(packed, edited, "edit\nsnapshot before\nwrite a 0 ff", b"ok 2\n")
    expect(edited, out, "get a", b"\xff" + files["a"][1:])
    expect(edited, out, "at before get a", files["a"])
    expect(edited, restored, "edit\nrestore before", b"ok 3\n")
    expect(restored, out, "check", b"ok 3\n")
    expect(restored, out, "list", b"f a 1 3 1\nd d\nf d/b 2 2 1\nf empty 3 0 1\n")
    for name, body in files.items():
        data = expect(restored, out, "get " + name, body)
        path = comparison / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    assert not list(out.iterdir())
    return comparison
