"""Run identical bounded batches through Rust, native and the IR interpreter."""

import hashlib
import itertools
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile
import time

import classic
import scenarios
import replay
import frontier
import windows
import inventory
import alternatives
import pairs
import interrupt
import audit
from classic import require


def digest(data):
    return hashlib.sha256(data).hexdigest()


def commands(build):
    compiler = Path(os.environ["VALVALIA_COMPILER"]).resolve()
    return {
        "rust": [build / "reference"],
        "native": [build / "pitwindow"],
        "interpreter": [compiler, "run", build / "race.vvair", "--no-store",
                        "--library-dir", compiler.parent / "library",
                        "--engine", "interpreter", "--grant", "input", "--grant", "out"],
    }


def run(command, payload, build):
    with tempfile.TemporaryDirectory(dir=build) as execution:
        start = time.perf_counter()
        proc = subprocess.run(command, input=payload, cwd=execution, capture_output=True,
                              timeout=int(os.environ.get("PITWINDOW_TIMEOUT", "900")))
        seconds = time.perf_counter() - start
        require(not list(Path(execution).iterdir()), (command, "unexpected file effect"))
        require((proc.returncode, proc.stderr) == (0, b""),
                (command, proc.returncode, proc.stderr[:1024]))
    return proc.stdout, seconds


def compare(name, expected, actual):
    if expected != actual:
        lines = itertools.zip_longest(expected.splitlines(True), actual.splitlines(True))
        for i, (wanted, got) in enumerate(lines, 1):
            if wanted != got:
                raise AssertionError(f"{name} line {i} expected {wanted!r} got {got!r}")
        raise AssertionError(f"{name} output differs")


def changed(name, expected, actual):
    require(expected != actual, name)
    try:
        compare(name, expected, actual)
    except AssertionError as exc:
        print("detected", str(exc)[:250])
    else:
        raise ValueError("changed result accepted")


def suite(build, name, cases, validate, batch=512):
    expected = None
    payload = b"\n".join(cases)
    if name == "classic":
        require(digest(payload) == "6bc1b5f67a90e074faa57d525c60d2ab08f5952d4cb17b08996d9fe233de907b",
                "changed round five population")
    # Preserve every delimiter and leave the final valid record unterminated.
    batches = [b"\n".join(cases[i:i+batch]) + (b"\n" if i+batch < len(cases) else b"")
               for i in range(0, len(cases), batch)]
    require(b"".join(batches) == payload and cases[-1], name)
    print(f"{name} expected={len(cases)} batches={len(batches)} input={digest(payload)}")
    for route, command in commands(build).items():
        data = b"".join(run(command, chunk, build)[0] for chunk in batches)
        if expected is None:
            expected = data
        compare(name + "/" + route, expected, data)
        counts = validate(cases, data)
        print(f"{name}/{route} completed={len(cases)} exit=0 stderr=empty files=0 "
              f"output={digest(data)} {counts}")
    require(expected, name)
    altered = expected.replace(b"F 1850 ", b"F 1851 ", 1)
    if altered == expected:
        altered = b"!" + expected[1:]
    changed(name, altered, data)
    return expected


def bench(build):
    sample = b"\n".join(classic.LONG[:8]) + b"\n"
    routes = commands(build)
    samples = {name: [] for name in routes}
    expected = None
    for trial in range(5):
        order = list(routes)
        if trial % 2:
            order.reverse()
        for name in order:
            data, seconds = run(routes[name], sample, build)
            if expected is None:
                expected = data
                classic.inspect(classic.LONG[:8], data)
            compare(name, expected, data)
            samples[name].append(seconds)
    for name, times in samples.items():
        print(f"{name} median={statistics.median(times):.6f}s n=5 seeds=73000..73007 "
              f"input={digest(sample)} output={digest(expected)}")
    return 8, 15


def check(build):
    cases = classic.cases()
    quick = sys.argv[2:] == ["--checkpoint"]
    if quick:
        cases = cases[:9] + classic.BAD + classic.LONG[:2]
        old = suite(build, "opening-controls", cases, classic.inspect)
    else:
        old = suite(build, "classic", cases, classic.validate)
    print("opening winners", classic.opening())
    translated = [scenarios.translate(line).line() for line in cases if line not in classic.BAD]
    suite(build, "translations", translated, scenarios.same_classic(old, cases))
    limits = scenarios.exact(scenarios.limits(64))
    suite(build, "limits", *limits)
    cuts = scenarios.exact(replay.cases())
    suite(build, "cuts", *cuts)
    tiny = scenarios.exact(frontier.tiny(quick) + frontier.boundaries())
    suite(build, "frontier", *tiny)
    service = scenarios.exact(windows.cases())
    suite(build, "windows", *service)
    stock = inventory.cases()
    suite(build, "stock", *stock)
    groups = [cases, translated, limits[0], cuts[0], tiny[0], service[0], stock[0]]
    choices = alternatives.cases()
    suite(build, "alternatives", *choices)
    groups.append(choices[0])
    policies = pairs.cases()
    suite(build, "pairs", *policies)
    groups.append(policies[0])
    disruptions = interrupt.cases()
    suite(build, "interruptions", *disruptions)
    groups.append(disruptions[0])
    controls = scenarios.exact([
        (b"M 1 0 0 0 0 3 0 C 1 1", b"B\n"),
        (b"M 1 0 0 0 0 3 0 C 1 0", b"E\n"),
        (b"M 1 0 0 0 0 3 0 - - 1", b"M 0 1 1 1 48 1\nF 0 1 0 0 0 0\n"),
        (b"M 1 0 0 2 0 0 0 CGH 000 2", b"M 3 2 2 2 96 2 0 0 0\nN\n"),
    ])
    suite(build, "profile-controls", *controls)
    groups.append(controls[0])
    return sum(map(len, groups)), 3


def book(build):
    inputs, validate, save = audit.cases()
    data = suite(build, "race-book", inputs, validate, batch=24)
    save(build, data)
    return len(inputs), 3


def dispatch(path, options):
    if options == ["--bench"]:
        return bench(path)
    if options == ["--book"]:
        return book(path)
    require(options in ([], ["--checkpoint"]), options)
    total, routes = check(path)
    return total + book(path)[0], routes


if __name__ == "__main__":
    print("host", platform.node())
    path = Path(sys.argv[1]).resolve()
    try:
        count, routes = dispatch(path, sys.argv[2:])
    except Exception as error:
        print(f"scope failed, reason={error!r}")
        raise
    print(f"expected={count * routes} completed={count * routes} "
          f"results={count * routes} complete")
