"""Run Cue Match on a single engine and compare complete WAV and report bytes."""
import argparse
import io
import os
from pathlib import Path
import random
import shutil
import struct
import subprocess
import tempfile
import wave


HERE = Path("examples/programs/cuematch")
MAIN = HERE / "main.vva"
COMPILER = os.environ["VALVALIA_COMPILER"]
DEMO = (HERE / "demo.txt").read_bytes()
TAPS = [0, 1024, 0, 1024, 0]
CLICK = [2048, 0, 0, 0, 0]


def equal(label, got, want):
    if got != want:
        raise AssertionError(f"{label} got {repr(got)[:240]}, expected {repr(want)[:240]}")


def encode(values, channels=1):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((channels, 2, 8000, 0, "NONE", "not compressed"))
        w.writeframes(struct.pack(f"<{len(values)}h", *values))
    return buf.getvalue()


def chunk(tag, payload):
    return tag + struct.pack("<I", len(payload)) + payload + bytes(len(payload) % 2)


def riff(chunks):
    return b"RIFF" + struct.pack("<I", 4 + len(chunks)) + b"WAVE" + chunks


def decode(data, channels):
    with wave.open(io.BytesIO(data), "rb") as w:
        count = w.getnframes()
        equal("PCM format", w.getparams()[:3], (channels, 2, 8000))
        return struct.unpack(f"<{channels * count}h", w.readframes(count))


def peak(samples, weights):
    scores = []
    for start in range(len(samples) - len(weights) + 1):
        score = 0
        for offset, weight in enumerate(weights):
            magnitude = abs(samples[start + offset])
            score += min(255, magnitude // 128) * weight
        scores.append(score)
    best = max(scores)
    if best <= 0:
        raise AssertionError("positive cue required for a success fixture")
    return scores.index(best), best


def oracle(left, right, weights):
    a, x = peak(left, weights)
    b, y = peak(right, weights)

    # Give the cue time zero. Negative times precede it. Look up each
    # channel by local time, without constructing padded copies.
    first = min(-a, -b)
    stop = max(len(left) - a, len(right) - b)
    pairs = [(left[t + a] if 0 <= t + a < len(left) else 0,
              right[t + b] if 0 <= t + b < len(right) else 0)
             for t in range(first, stop)]
    loud = [i for i, (l, r) in enumerate(pairs) if max(abs(l), abs(r)) > 256]
    start, end = (loud[0], loud[-1] + 1) if loud else (len(pairs), len(pairs))
    report = (f"left {a} {x} {-a - first}\nright {b} {y} {-b - first}\n"
              f"keep {start} {end} {len(pairs)}\n").encode()
    return report, pairs[start:end]


def verify(result, report, pairs):
    equal("exit", (result.returncode, result.stderr), (0, report))
    data = result.stdout
    equal("file size", len(data), 44 + 4 * len(pairs))
    equal("RIFF size", struct.unpack_from("<I", data, 4)[0], len(data) - 8)
    equal("data size", struct.unpack_from("<I", data, 40)[0], 4 * len(pairs))
    samples = decode(data, 2)
    equal("stereo frames", list(zip(samples[::2], samples[1::2])), pairs)
    equal("WAV", data, encode([v for pair in pairs for v in pair], 2))


def run(engine, files, request, width=1, main=MAIN):
    return subprocess.run(
        [COMPILER, "run", main, "--engine", engine, "--grant", f"files={files}",
         "--grant", "input", "--grant", "out", "--grant", "err",
         "--grant", "status", "--grant", f"threads={width}"],
        input=request, capture_output=True)


def positive():
    # Nonzero quiet samples on the right must survive beside left-only taps.
    # On the left the full-scale negative pulse is followed by a quiet tail.
    taps = encode([-256, 257, -32768, 0, -257, 256, 0])
    odd = chunk(b"JUNK", b"abc")
    yield "odd chunk", riff(odd + taps[12:]), encode([128, 4096, 0, 128]), [2, -1]

    # A positive maximum need not be audible. This exercises an exact window.
    yield "empty trim", encode([-256, 128]), encode([256, 0]), [1, 0]

    # The last complete window wins on the right. Exercise both signed byte
    # endpoints, negative PCM and the maximum width with an uneven noise tail.
    rng = random.Random(422030)
    noise = [rng.randint(-4096, 4096) for _ in range(47)]
    other = [0] * 9 + [32767, 0] * 16
    yield "noise", encode(noise), encode(other), [127, -128] * 16

    # Simultaneous exact frame and byte limits, with an aligned trailing chunk.
    limit = encode([0] * 7998 + [512, 0])
    yield "limits", riff(limit[12:] + chunk(b"LIST", bytes(32768 - len(limit) - 8))), \
        encode([512, 0]), [1, 0]


def negative():
    valid = encode(TAPS)
    chunks = valid[12:]
    fmt = chunks[:24]
    data = chunks[24:]
    yield "bad RIFF size", valid + b"x", "riff_size 4"
    yield "truncated pad", riff(chunks + chunk(b"note", b"x")[:-1]), "pad 63"
    yield "oversized chunk", riff(fmt + b"data" + b"\xff" * 4), "chunk_size 40"
    yield "duplicate fmt", riff(chunks + fmt), "duplicate_fmt 54"
    yield "duplicate data", riff(chunks + data), "duplicate_data 54"
    yield "missing data", riff(fmt), "missing_data 36"
    yield "wrong rate", valid[:24] + struct.pack("<I", 44100) + valid[28:], "sample_rate 24"
    yield "partial frame", riff(fmt + chunk(b"data", b"x")), "partial_frame 40"
    yield "frame limit", encode([0] * 8001), "frame_limit 40"
    yield "file limit", bytes(32769), "file_limit 32768"
    yield "short", encode([512]), "short"
    yield "no match", encode([0, 0, 0]), "nonpositive"


def bad_requests():
    yield "zero template", "0 0", "zero_template"
    yield "long template", "1 " * 33, "template_length"
    yield "short template", "1", "template_length"
    yield "bad weight", "-129 1", "weight"
    yield "negative maximum", "-1 -1", "left nonpositive"


def rejected(result, reason):
    equal("error", (result.returncode, result.stdout, result.stderr),
          (2, b"", (reason + "\n").encode()))


def mutant(engine, tmp, expected):
    root = tmp / "latest"
    root.mkdir()
    for src in HERE.glob("*.vva"):
        shutil.copy(src, root)
    path = root / "search.vva"
    text = path.read_text()
    equal("mutation sites", text.count("if score > best.score"), 1)
    path.write_text(text.replace("if score > best.score", "if score >= best.score"))
    result = run(engine, HERE / "fixtures", DEMO, main=root / "main.vva")
    try:
        verify(result, *expected)
    except AssertionError:
        # Accept only this specific successful misalignment.
        verify(result, b"left 3 8 0\nright 0 16 3\nkeep 1 4 8\n",
               [(1024, 0), (0, 0), (1024, 2048)])
        return
    raise AssertionError("latest tie accepted")


def obligation(tmp):
    source = tmp / "cleanup.vva"
    source.write_text("""use std::antivalue::{Draft, Le};
fn header(stop: bool) -> Option<Vec<u8>> {
    let mut file = Draft::new();
    let (size, hole) = file.later::<Le<u32>>();
    file.place(size);
    if stop { hole.give_up(&mut file); return None; }
    hole.fill(&mut file, Le(0u32));
    file.finish()
}
pub fn main() { assert!(header(true).is_none()); }
""")
    subprocess.run([COMPILER, "check", source], check=True)
    missing = tmp / "open.vva"
    missing.write_text(source.read_text().replace("hole.give_up(&mut file); ", ""))
    result = subprocess.run([COMPILER, "check", missing], capture_output=True)
    if result.returncode != 1 or b"open.vva:6:15: E_OBLIGATION cannot drop hole" not in result.stderr:
        raise AssertionError(f"unexpected hole verdict {result}")


def check(engine, tmp):
    files = tmp / "fixtures"
    files.mkdir()
    good, bad, requests = list(positive()), list(negative()), list(bad_requests())
    total = len(good) + len(bad) + len(requests) + 4
    passed = 0
    name = "demo"
    try:
        equal("demo input", DEMO, b"taps.wav\nclick.wav\n1 0\n")
        for path, samples in [("taps.wav", TAPS), ("click.wav", CLICK)]:
            equal(path, (HERE / "fixtures" / path).read_bytes(), encode(samples))
        expected = oracle(TAPS, CLICK, [1, 0])
        for width in (1, 2):
            name = f"demo width {width}"
            verify(run(engine, HERE / "fixtures", DEMO, width), *expected)
            passed += 1

        for name, left, right, weights in good:
            (files / "left.wav").write_bytes(left)
            (files / "right.wav").write_bytes(right)
            request = "left.wav\nright.wav\n" + " ".join(map(str, weights)) + "\n"
            answer = oracle(decode(left, 1), decode(right, 1), weights)
            verify(run(engine, files, request.encode()), *answer)
            passed += 1

        (files / "left.wav").write_bytes(encode(TAPS))
        for name, data, reason in bad:
            (files / "right.wav").write_bytes(data)
            rejected(run(engine, files, b"left.wav\nright.wav\n1 0\n"), "right " + reason)
            passed += 1
        for name, pattern, reason in requests:
            request = f"taps.wav\nclick.wav\n{pattern}\n".encode()
            rejected(run(engine, HERE / "fixtures", request), reason)
            passed += 1

        name = "latest peak"
        mutant(engine, tmp, expected)
        passed += 1
        name = "live hole and cleanup"
        obligation(tmp)
        passed += 1
        equal("coverage", passed, total)
    except Exception as error:
        raise SystemExit(f"{engine} failed {passed}/{total} at {name}: {error}") from error
    print(f"{engine} complete {passed}/{total}: {len(good) + 2} WAVs (demo widths 1,2), "
          f"{len(bad) + len(requests)} exact errors, latest tie rejected "
          "(peak 1 -> 3, right pulse 0 -> 2), E_OBLIGATION and cleanup checked")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("interpreter", "native"))
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cuematch-", dir="target") as directory:
        check(args.engine, Path(directory))
