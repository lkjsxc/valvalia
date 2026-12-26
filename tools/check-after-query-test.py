"""Compare checks after a live query with the ordinary source path."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def run(binary, env, *args):
    result = subprocess.run([binary, *args, "--stats"], env=env, capture_output=True)
    lines = result.stderr.splitlines(keepends=True)
    prefix = b"VALVALIA_STATS "
    stats = [json.loads(x[len(prefix):]) for x in lines if x.startswith(prefix)]
    io = b"VALVALIA_STORE_IO "
    counters = [json.loads(x[len(io):]) for x in lines if x.startswith(io)]
    assert bool(counters) == ("--store" in args and "--no-store" not in args), args
    errors = b"".join(x for x in lines if not x.startswith((prefix, io)))
    assert len(stats) == 1, (args, errors[:500])
    return (result.returncode, result.stdout, errors), stats[0]


def snapshot(root):
    # The test never opens the private key. Detect replacement as well as writes.
    rows = []
    for path in sorted(root.rglob("*")):
        state = path.stat()
        rows.append((path, state.st_ino, state.st_mode, state.st_size, state.st_mtime_ns))
    return rows


def suite(binary, root):
    tree, lib, cache = (root / name for name in ("tree", "lib", "cache"))
    tree.mkdir()
    lib.mkdir()
    env = dict(os.environ, HOME=str(root), XDG_CACHE_HOME=str(cache))
    entry, side, note = tree / "main.vva", tree / "side.vva", tree / "note"
    entry.write_bytes(b"mod side; pub fn main() -> i64 { side::get() + std::token() }\n")
    side.write_bytes(b'pub fn get() -> i64 { 1 }\npub fn text() -> usize { include_str!("note").len() }\n')
    note.write_bytes(b"alpha")
    library = lib / "lib.vva"
    library.write_bytes(b"pub fn token() -> i64 { 7 }\n")
    project = ("main.vva", "--source-dir", tree, "--library-dir", lib)
    cases = []

    def compare(name, hit, probed, status=0, flags=(), compiler=binary):
        before = snapshot(cache)
        answer, stats = run(compiler, env, "check", *project, *flags)
        fresh, _ = run(compiler, env, "check", *project, *flags, "--no-store")
        assert snapshot(cache) == before, (name, "wrote to live cache")
        assert answer == fresh and answer[0] == status, (name, answer, fresh)
        assert stats.get("live_check_reused", 0) == hit, (name, stats)
        assert stats.get("live_check_probed", 0) == probed, (name, stats)
        if hit:
            assert stats["check_attempts"] == 1 and stats["checked_rechecked"] > 0
            assert stats["checked_reused"] == stats["checked_local_reused"] == 0
            assert stats.get("parse_files_parsed", 0) == 0
        else:
            assert stats["parse_files_parsed"] > 0, (name, stats)
        cases.append(name)
        print("ok", name, flush=True)

    def query(expected):
        answer, _ = run(binary, env, "query", *project, "--kind", "problems")
        assert answer[0] == 0 and expected in answer[1] and not answer[2], answer

    compare("empty", 0, 0)
    assert not cache.exists()
    query(b"current-check=passed")
    compare("hit", 1, 1)
    compare("no-store", 0, 0, flags=("--no-store",))
    compare("zero", 0, 0, flags=("--store-bytes", "0"))
    compare("tiny", 0, 0, flags=("--store-bytes", "1"))
    compare("configuration", 0, 0, flags=("--debug-assertions", "off"))
    compare("items", 0, 0, flags=("--items",))
    compare("blockers", 0, 0, flags=("--blocker-sets",))
    store, key = root / "store", root / "store.key"
    store.mkdir()
    key.write_bytes(os.urandom(32))
    compare("explicit", 0, 0, flags=("--store", store, "--store-key", key))
    for name, path, old, new, status in (
        ("entry", entry, b"get()", b"bad()", 1),
        ("module", side, b"get()", b"bad()", 1),
        ("include", note, b"alpha", b"bravo", 0),
        ("library", library, b"token", b"other", 1),
    ):
        original, st = path.read_bytes(), path.stat()
        edited = original.replace(old, new, 1)
        assert original != edited and len(original) == len(edited)
        path.write_bytes(edited)
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        compare(name, 0, 0, status)
        path.write_bytes(original)
    (tree / "side").mkdir()
    alternate = tree / "side/mod.vva"
    alternate.write_bytes(side.read_bytes())
    compare("alternative", 0, 0, 1)
    alternate.unlink()
    # The source grant refuses a symlink even when it leads to the original
    # contents. The probe must preserve the ordinary open error.
    original = side.read_bytes()
    other_side = tree / "other.vva"
    side.rename(other_side)
    side.symlink_to(other_side.name)
    compare("symlink", 0, 0, 1)
    side.unlink()
    other_side.rename(side)
    side.write_bytes(b"")
    compare("truncated", 0, 0, 1)
    side.write_bytes(original)
    compare("restored", 1, 1)
    variant = root / "variant"
    shutil.copy(binary, variant)
    variant.chmod(0o700)
    with variant.open("ab") as output:
        output.write(b"variant\n")
    compare("producer", 0, 1, compiler=variant)
    batch = root / "rows"
    batch.write_text("check\t\tmain.vva\n")
    before = snapshot(cache)
    answer, stats = run(binary, env, "batch", batch, *project[1:])
    assert answer[0] == 0 and "live_check_reused" not in stats, (answer, stats)
    assert before == snapshot(cache)
    cases.append("batch")
    print("ok batch", flush=True)
    data = cache / "valvalia/live-query"
    plan, = data.glob("live-catalog-*")
    # A candidate with a plausible request name must still authenticate
    # the container, including its exact extent, before opening inputs.
    container, = data.glob("semantic-container-v3-*")
    size = container.stat().st_size
    with container.open("ab") as output:
        output.write(b"x")
    compare("container-eof", 0, 0)
    os.truncate(container, size)
    compare("container-restored", 1, 1)
    foreign = root / "foreign"
    run(binary, dict(env, XDG_CACHE_HOME=str(foreign)), "query", *project, "--kind", "problems")
    other, = (foreign / "valvalia/live-query").glob("live-catalog-*")
    shutil.copyfile(other, plan)
    compare("foreign", 0, 0)
    query(b"current-check=passed")
    with plan.open("r+b") as output:
        output.seek(-1, os.SEEK_END)
        byte = output.read(1)
        output.seek(-1, os.SEEK_END)
        output.write(bytes([byte[0] ^ 1]))
    compare("damaged", 0, 0)
    entry.write_bytes(entry.read_bytes().replace(b"get()", b"bad()"))
    query(b"current-check=refused")
    compare("refusal", 0, 0, 1)
    entry.write_bytes(b"mod nowhere; pub fn main() {}\n")
    query(b"indexed=library-only")
    compare("library-only", 0, 0, 1)
    assert len(cases) == 25, cases
    print("ok check-after-query expected=25 complete=25")


if __name__ == "__main__":
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir=Path("target").resolve()) as directory:
        suite(Path(sys.argv[1]).resolve(), Path(directory))
