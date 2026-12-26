"""Measure direct source checks and changed-input misses between live queries."""

import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
import time


def edit(path, old, new):
    state = path.stat()
    original = path.read_bytes()
    changed = original.replace(old, new, 1)
    if changed == original or len(changed) != len(original):
        raise ValueError(f"expected a same-size edit to {path}")
    path.write_bytes(changed)
    os.utime(path, ns=(state.st_atime_ns, state.st_mtime_ns))


def measure(binary, root):
    env = dict(os.environ, HOME=str(root), XDG_CACHE_HOME=str(root / "cache"))
    source = "examples/hello.vva"
    entry = root / source
    entry.parent.mkdir()
    original = Path(source).read_bytes()
    entry.write_bytes(original)
    times = {}
    peaks = {}

    def run(label, *flags, query=False, hit=False, status=0):
        command = "query" if query else "check"
        args = [binary, command, source, *flags, "--stats"]
        start = time.perf_counter_ns()
        result = subprocess.run(args, cwd=root, env=env, capture_output=True)
        wall = (time.perf_counter_ns() - start) / 1e9
        lines = result.stderr.splitlines(keepends=True)
        prefix = b"VALVALIA_STATS "
        stats, = [json.loads(line[len(prefix):]) for line in lines if line.startswith(prefix)]
        errors = b"".join(line for line in lines if not line.startswith(prefix))
        if result.returncode != status or (status == 0 and errors):
            raise ValueError((args, result.returncode, errors[:500]))
        key = "live_catalog_reused" if query else "live_check_reused"
        if stats.get(key, 0) != hit or stats.get("live_check_probed", 0) != (hit and not query):
            raise ValueError((label, stats))
        if hit and (stats["check_attempts"] != 1 or not stats["checked_rechecked"] or stats["checked_reused"]):
            raise ValueError((label, stats))
        times.setdefault(label, []).append(wall)
        peaks.setdefault(label, []).append(stats["peak_rss_bytes"])
        print(label, f"{wall:.6f}", stats, flush=True)
        return result.returncode, result.stdout, errors

    def pair(label, i=0, *flags, hit=False, status=0):
        order = [False, True] if i % 2 == 0 else [True, False]
        answers = []
        for disabled in order:
            args = (*flags, "--no-store") if disabled else flags
            name = f"{label}-off" if disabled else label
            answers.append(run(name, *args, hit=hit and not disabled, status=status))
        if answers[0] != answers[1]:
            raise ValueError(f"different answers for {label}")

    pair("empty")
    if (root / "cache").exists():
        raise ValueError("check created a cache")
    initial = run("query-cold", "--kind", "problems", query=True)
    for i in range(5):
        pair("hit", i, hit=True)
        if i % 2 == 0 and run("query-warm", "--kind", "problems", query=True, hit=True) != initial:
            raise ValueError("warm query changed its answer")
    edit(entry, b"out.write(", b"out.woops(")
    for i in range(3):
        pair("entry-edit", i, status=1)
    entry.write_bytes(original)
    pair("restored", hit=True)
    pair("configuration", 0, "--debug-assertions", "off")
    entry.write_bytes(b"mod extra;\n" + original)
    extra = entry.parent / "extra.vva"
    extra.write_bytes(b"pub fn token() -> i64 { 7 }\n")
    run("module-cold", "--kind", "problems", query=True)
    run("module-hit", hit=True)
    edit(extra, b"{ 7 }", b"{ x }")
    for i in range(3):
        pair("module-edit", i, status=1)
    for label, samples in times.items():
        print(f"{label} n={len(samples)} median_s={median(samples):.6f} median_peak_rss_bytes={median(peaks[label])}")
    count = sum(map(len, times.values()))
    if count != 34:
        raise ValueError(f"expected 34 invocations, got {count}")
    print("ok check-after-query expected=34 complete=34")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 bench/check-after-query.py COMPILER")
    os.umask(0o077)
    compiler = Path(sys.argv[1]).resolve()
    os.chdir(Path(__file__).resolve().parents[1])
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=Path("target").resolve()) as folder:
        measure(compiler, Path(folder))
