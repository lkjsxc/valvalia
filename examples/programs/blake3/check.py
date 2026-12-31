"""Check complete records against published BLAKE3 answers and one-shot Rust."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

from cases import SEED, describe, encode, generated, malformed, official
from prepare import HERE, upstream

GRANTS = [flag for name in ("input", "out", "errors", "status") for flag in ("--grant", name)]
ERROR = b"blake3: invalid or incomplete record\n"


def run(command, data, invalid=False):
    with TemporaryDirectory() as empty:
        start = perf_counter()
        result = subprocess.run(command, input=data, capture_output=True, cwd=empty, timeout=600)
        seconds = perf_counter() - start
        if os.listdir(empty):
            raise ValueError(f"{command[0]} created files in the working directory")
    expected = (2, ERROR) if invalid else (0, b"")
    if (result.returncode, result.stderr) != expected:
        raise ValueError(f"{command} status {result.returncode}, stderr {result.stderr[:500]!r}")
    return result.stdout, seconds


def compare(case, actual, expected):
    if actual != expected:
        offset = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                      min(len(actual), len(expected)))
        raise ValueError(f"{case.label()} mismatch at result byte {offset}")


def check_stream(name, command, cases, answers=None):
    # Bound interpreter invocations by both the number of records and their size.
    records = []
    elapsed = 0.0
    while len(records) < len(cases):
        start = len(records)
        group, size = [], 0
        for case in cases[start:start + 24]:
            if group and size + len(case.data) > 131072:
                break
            group.append(case)
            size += len(case.data)
        data, seconds = run(command, encode(group))
        elapsed += seconds
        pos = 0
        for case in group:
            end = pos + 32 + case.width
            record = data[pos:end]
            common = min(case.width, 32)
            if len(record) != end - pos or record[:common] != record[32:32 + common]:
                raise ValueError(f"{name} {case.label()} short output or inconsistent prefix")
            if answers is not None:
                compare(case, record, answers[len(records)])
            records.append(record)
            pos = end
        if pos != len(data):
            raise ValueError(f"{name} unexpected trailing output")
        print(f"{name} {len(records)}/{len(cases)} records in {elapsed:.3f} s", flush=True)
    print(f"{name} output sha256 {sha256(b''.join(records)).hexdigest()}", flush=True)
    return records


def controls(name, command, cases, answers):
    if run(command, b"")[0]:
        raise ValueError(f"{name} output for empty stream")
    bad = malformed(cases, answers)
    for label, (data, expected) in bad.items():
        actual, _ = run(command, data, invalid=True)
        if actual != expected:
            raise ValueError(f"{name} {label} damaged the completed output")
    print(f"{name} empty stream and {len(bad)} invalid streams passed", flush=True)
    return 1 + len(bad)


def wrong_caller(build, compiler, options, cases, answers):
    # Leave the hash implementation alone. Change only the caller's update site.
    source = (build / "main.vva").read_text()
    update = "hasher.update(&block[..take]);"
    if source.count(update) != 1:
        raise ValueError("expected one update site")
    wrong = source.replace(update, "if take == step { " + update + " }")
    pairs = [(case, answer) for case, answer in zip(cases, answers)
             if len(case.data) in (1024, 1025)]
    subset, expected = zip(*pairs)
    caught = 0
    with TemporaryDirectory(dir=build) as tmp:
        path = Path(tmp) / "wrong.vva"
        path.write_text(wrong)
        (path.parent / "reference_impl.vva").write_bytes((build / "reference_impl.vva").read_bytes())
        for engine in ("native", "interpreter"):
            command = [compiler, "run", path, "--engine", engine, *GRANTS, *options]
            result, _ = run(command, encode(subset))
            if len(pairs) != 6 or result != b"".join(expected[:3]) * 2:
                raise ValueError(f"{engine} wrong caller did not drop just the final byte")
            for i in range(3, 6):
                try:
                    compare(subset[i], result[i * 163:(i + 1) * 163], expected[i])
                except ValueError as error:
                    caught += 1
                    print(f"{engine} caught {error}", flush=True)
                else:
                    raise ValueError(f"{engine} missed the dropped final byte")
    return caught


def measure(commands, cases, answers):
    data, wanted = encode(cases), b"".join(answers)
    samples = {name: [] for name in commands}
    order = list(commands)
    print("timing", describe(cases), "one warmup and seven samples", flush=True)
    for trial in range(8):
        for name in (order if trial % 2 == 0 else reversed(order)):
            actual, seconds = run(commands[name], data)
            if actual != wanted:
                raise ValueError(f"{name} timed output mismatch")
            if trial:
                samples[name].append(seconds)
    for name, times in samples.items():
        center = median(times)
        mad = median(abs(t - center) for t in times)
        print(f"{name} median {center:.9f} s MAD {mad:.9f} s samples {times}", flush=True)


def main(counts):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="prepared directory with prebuilt artifacts")
    parser.add_argument("--library-dir", type=Path, help="matching external library, if needed")
    parser.add_argument("--timings", action="store_true")
    args = parser.parse_args()
    build = args.directory.resolve()
    files = upstream(build)
    for name in ("main.vva", "reference.rs"):
        files[name] = (HERE / name).read_bytes()
    for name, content in files.items():
        if (build / name).read_bytes() != content:
            raise ValueError(f"stale staged file {name}")
    compiler = Path(os.environ["VALVALIA_COMPILER"]).resolve()
    options = ["--no-store"]
    if args.library_dir:
        options.extend(["--library-dir", args.library_dir.resolve()])
    commands = {
        "rust": [build / "reference"],
        "native": [build / "native"],
        "interpreter": [compiler, "run", build / "main.vvair", "--engine", "interpreter",
                        *GRANTS, *options],
    }
    print("host", platform.node(), platform.machine())
    for path in (compiler, build / "reference", build / "native", build / "main.vvair"):
        print(path, "sha256", sha256(path.read_bytes()).hexdigest())
    cases, answers = official(files["test_vectors.json"])
    extra = generated()
    print("official", describe(cases), flush=True)
    for name, command in commands.items():
        counts["official"] += len(check_stream(name, command, cases, answers))
        counts["controls"] += controls(name, command, cases, answers)
    print("generated seed", SEED, describe(extra), flush=True)
    oracle = check_stream("rust", commands["rust"], extra)
    counts["generated"] += len(oracle)
    for name in ("native", "interpreter"):
        counts["generated"] += len(check_stream(name, commands[name], extra, oracle))
    counts["caught"] = wrong_caller(build, compiler, options, cases, answers)
    if args.timings:
        # Small common workload across engines, then the full corpus for both executables.
        sample = [(c, a) for c, a in zip(cases + extra, answers + oracle)
                  if len(c.data) in (1024, 1025)]
        measure(commands, *zip(*sample))
        measure({n: commands[n] for n in ("rust", "native")}, cases + extra, answers + oracle)


if __name__ == "__main__":
    expected = {"official": 3 * 105, "generated": 3 * 129, "controls": 3 * 15, "caught": 2 * 3}
    completed = dict.fromkeys(expected, 0)
    try:
        main(completed)
        if completed != expected:
            raise ValueError("incomplete coverage")
    except Exception as error:
        raise SystemExit(f"failed {completed} of {expected}, {error}") from error
    print("complete", ", ".join(f"{name} {completed[name]}/{n}" for name, n in expected.items()))
