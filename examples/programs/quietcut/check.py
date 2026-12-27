"""Check Quiet Cut against Python's PCM WAVE writer on one engine."""
import argparse
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import wave


MAIN = Path(__file__).resolve().with_name("main.vva")
COMPILER = os.environ.get("VALVALIA_COMPILER", "valvalia")


def pcm(samples):
    return struct.pack(f"<{len(samples)}h", *samples)


def encode(samples):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        writer.writeframes(pcm(samples))
    return buffer.getvalue()


def verify(data, samples):
    audible = [i for i, value in enumerate(samples) if abs(value) > 256]
    kept = samples[audible[0]:audible[-1] + 1] if audible else []
    with wave.open(io.BytesIO(data), "rb") as reader:
        count = reader.getnframes()
    expected = encode(kept)
    if data != expected or count != len(kept):
        raise AssertionError(f"expected {len(kept)} frames in {len(expected)} bytes, "
                             f"got {count} frames in {len(data)} bytes")


def run(source, engine, raw, status=0):
    result = subprocess.run(
        [COMPILER, "run", source, "--engine", engine,
         "--grant", "input", "--grant", "out", "--grant", "status"],
        input=raw, capture_output=True)
    if result.returncode != status or (status and result.stdout):
        raise AssertionError(f"expected status {status}, got {result.returncode}, "
                             f"{len(result.stdout)} output bytes, {result.stderr!r}")
    return result.stdout


def variant(directory, name, before, after):
    source = MAIN.read_text()
    if source.count(before) != 1:
        raise AssertionError(f"expected one occurrence of {before!r}")
    path = Path(directory) / name
    path.write_text(source.replace(before, after))
    return path


def wrong_threshold(directory, engine, samples):
    path = variant(directory, "threshold.vva", "sample.abs() <= 256", "sample.abs() < 256")
    data = run(path, engine, pcm(samples))
    try:
        verify(data, samples)
    except AssertionError:
        if data == encode([256, 257, 0, -32768, -256]):
            return
        raise
    raise AssertionError("the oracle accepted the wrong threshold")


def missing_fill(directory):
    path = variant(directory, "missing.vva",
                   "    data_hole.fill(&mut file, Le((end - data_start) as u32));", "")
    result = subprocess.run([COMPILER, "check", path], capture_output=True)
    if result.returncode <= 0 or b"E_OBLIGATION cannot drop data_hole" not in result.stderr:
        raise AssertionError(f"expected an unfilled data hole, got {result.stderr!r}")


def check(engine):
    cases = json.loads(MAIN.with_name("pulses.json").read_text())
    cases["capacity"] = [32767] + [0] * 7998 + [-32768]
    invalid = {"odd length": pcm([257]) + b"\0", "excess": pcm([257] * 8001)}
    total = len(cases) + len(invalid) + 2
    passed = 0
    try:
        for name, samples in cases.items():
            verify(run(MAIN, engine, pcm(samples)), samples)
            passed += 1
        for name, raw in invalid.items():
            run(MAIN, engine, raw, status=2)
            passed += 1
        with tempfile.TemporaryDirectory() as directory:
            name = "wrong threshold"
            wrong_threshold(directory, engine, cases["boundary"])
            passed += 1
            name = "missing fill"
            missing_fill(directory)
            passed += 1
    except Exception as error:
        raise SystemExit(f"{engine} failed after {passed}/{total} at {name}: {error}") from error
    print(f"{engine} complete {passed}/{total} ({len(cases)} WAVs, {len(invalid)} invalid, "
          "wrong threshold detected, missing fill refused with E_OBLIGATION)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("interpreter", "native"))
    check(parser.parse_args().engine)
