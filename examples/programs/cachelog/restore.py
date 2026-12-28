"""Exercise private staging and publication with a disposable checked image."""
import subprocess

from check import HERE, STREAM, TIMEOUT, same, snapshot
from mill import index, reference


def restore(suite):
    entry = suite.emit(HERE / "restore.vva", "restore")
    expected = reference(b"left", b"right")
    marker = index(1, expected)
    keys = {b"build/" + k: v for k, v in expected.items()}
    root = suite.fresh()

    def export(ir, rows=keys, tag=marker, failure=None):
        data = snapshot({**rows, b"@build": tag}, 4, STREAM)
        cmd = [*suite.command(ir), "--grant", "args", "--grant", "input",
               "--grant", f"root={root}", "--grant", "out", "--grant", "status",
               "--", str(STREAM), "build"]
        result = subprocess.run(cmd, input=data, capture_output=True, timeout=TIMEOUT)
        same(result.stderr, b"")
        same(result.returncode, int(failure is not None))
        if failure:
            same(result.stdout.split()[:2], [b"REFUSED", failure])
        else:
            same(result.stdout, tag)

    export(entry, {**keys, b"build/packed": b"wrong"}, failure=b"artifact")
    export(entry, {k: v for k, v in keys.items() if v}, failure=b"missing")
    export(entry, tag=marker[:-1], failure=b"truncated")
    export(entry, tag=marker + b"!", failure=b"trailing")
    export(entry, tag=index(2, {b"..": b""}), failure=b"name")
    same(list(root.iterdir()), [])
    suite.passed("13.refused", "invalid CLM, absent empty output and wrong bytes refused before staging")
    cut = suite.variant("cut-export", "restore.vva",
                        'io(dst.sync(), "file-sync", 0)?;',
                        'io(dst.sync(), "file-sync", 0)?;\n'
                        '        if file.name.as_slice() == b"empty" { return Err(invalid("cut", 0)); }',
                        "restore.vva")
    export(cut, failure=b"cut")
    same((root / "ready").exists(), False)
    same((root / ".partial/empty").read_bytes(), b"")
    (root / ".partial/stale").write_bytes(b"old")
    export(entry)
    export(entry, {b"build/q": b""}, index(2, {b"q": b""}), b"publish")
    same({p.name.encode(): p.read_bytes() for p in (root / "ready").iterdir()}, expected)
    suite.passed("13.recover", "retry after interrupted staging publishes complete files once, no replacement")
