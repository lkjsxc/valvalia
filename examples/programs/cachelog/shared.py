"""Use the same library against two independently framed sources."""
import json
import shutil
import subprocess
from check import HERE, OK, TIMEOUT, frame, request, run, same
from receipts import once_frame

ROUTES = "3b27145fa6e2cdf5f88cdc4d235726071d56b156"
PROGRAM = "examples/programs/runroutes"


def shared(suite):
    ir = suite.emit(HERE / "reconcile.vva", "reconcile")
    cmd = [*suite.command(ir), "--grant", "input", "--grant", "out", "--grant", "status"]
    a = frame(5, 1, b"k", b"v")
    b = once_frame(6, request(b"ONCE", b"id", b"1", b"SET", b"k", b"\0"), OK)
    same(run(*cmd, data=a + b + a + b), a + b)
    conflict = subprocess.run(cmd, input=a+b+frame(5, 1, b"k", b"x"),
                              capture_output=True, timeout=TIMEOUT)
    same((conflict.returncode, conflict.stdout, conflict.stderr),
         (1, b"REFUSED conflict %d 0\n" % len(a+b), b""))
    suite.passed("31.batches", "unchanged two-frame replay and same-position conflict")

    base = suite.fresh()
    archive = base / "routes.tar"
    run("git", "archive", "-o", archive, ROUTES, PROGRAM, "LICENSE", "NOTICE")
    run("tar", "-xf", archive, "-C", base)
    source = base / PROGRAM
    shared_file = HERE / "receipt_set.vva"
    copy = source / shared_file.name
    shutil.copy(shared_file, copy)
    same(shared_file.read_bytes(), copy.read_bytes())
    modules = [line for line in (source / "main.vva").read_text().splitlines()
               if line.startswith("mod ")]
    entry = source / "reconcile_pages.vva"
    entry.write_text("\n".join(modules) + "\n" + (HERE / "routes_adapter.vva").read_text())
    root = suite.fresh()
    (root / "g3").mkdir()
    (root / "CURRENT").write_bytes(b"3\n")
    (root / "g3/generation").write_bytes(b"3\n")
    (root / "g3/catalog.tsv").write_bytes(b"r1\tcore\t7\tsuccess\n")
    (root / "HISTORY").write_bytes(b"1 2\n2 3\n3 1\n")
    rows = [dict(id="r1", project="core", sequence=7, result="success", artifacts=[])]
    def page(n, count, records):
        body = dict(events=[dict(generation=n, runs=count, records=records)], cursor=n)
        return json.dumps(body, separators=(",", ":")).encode()
    ir = suite.emit(entry, "routes")
    same(run(*suite.command(ir), "--grant", f"root={root}", "--grant", "out"),
         page(2, 3, None) + page(3, 1, rows))
    suite.passed("31.pages", "real HTTP history pages, evicted view, replay and conflicting body")
