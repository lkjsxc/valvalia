"""Observe physical concurrency separately from deterministic worker identities."""
from collections import Counter
import itertools
import re
import subprocess
import time
from pathlib import Path

from oracle import Track, frames, gather, sheet, stereo, wav
import speed


def specimen():
    # Three tracks leave one idle worker. The initial echo at t=63
    # outlasts the last change at t=18, even after a silent start gap.
    bank = {"echo": [0]*63 + [256], "dry": [256], "off": [0], "invert": [-256]}
    tracks = [
        Track("clap", 0, "echo", "dry", [100, 0], [(1, 0, "off")]),
        Track("late", 17, "dry", "invert", [32767, -32768, 0],
              [(18, 0, "invert"), (18, 1, "dry")]),
        Track("noise", 17, "dry", "invert", [120, 0, -9]),
    ]
    return bank, tracks


def trace(bank, tracks, reverse, widths):
    # Derive receipts independently from the per-sample, per-channel
    # schedule. Count nonzero history cells separately for every track.
    ids = [(3 - n % 4) if reverse else n % 4 for n in range(len(tracks))]
    lines = [f"track {i} worker {w}" for i, w in enumerate(ids)]
    output = frames(bank, tracks)
    ends = [0] * 4
    selected = []
    switches = []
    products = 0
    for tr, worker in zip(tracks, ids):
        switches.extend((worker, at) for at, _, _ in tr.changes)
        for at in range(tr.start, tr.start + len(tr.data)):
            pair = [tr.active(c, at) for c in (0, 1)]
            selected.append((worker, at, pair))
            for name in pair:
                ends[worker] = max(ends[worker], at + len(bank[name]))
                products += len(bank[name])
    lines.extend(f"worker {i} end {end}" for i, end in enumerate(ends))
    release = max((t + 1 for _, t, _ in selected), default=0)
    blocks = [0] * 4
    start = index = peak = 0
    sizes = itertools.cycle(widths)
    for phase, limit in enumerate([release, len(output)]):
        while start < limit:
            stop = min(start + next(sizes), limit)
            inputs = [(w, pair) for w, t, pair in selected if start <= t < stop]
            table = {list(bank).index(k) for _, pair in inputs for k in pair}
            rows = sorted(table, reverse=bool(index % 2))
            lines.append(f"join {index} {start} {stop} {rows}")
            extra = stop - start
            for w, end in enumerate(ends):
                if start >= end:
                    continue
                through = min(end, stop)
                extra += through - start
                blocks[w] += 1
                actual = [pair for i, pair in inputs if i == w]
                count = sum(1 for i, t in switches if i == w and start <= t < stop)
                work = sum(len(bank[k]) for pair in actual for k in pair)
                flag = "last" if end == through else "more"
                lines.append(f"block {w} {start} {through} {len(actual)} {count} {work} {flag}")
            peak = max(peak, extra * 2)
            start = stop
            index += 1
        if phase == 0:
            delays = []
            pending = 0
            for i in sorted(range(len(tracks)), key=ids.__getitem__):
                tail = frames(bank, [tracks[i]])[release:]
                for at, (left, right) in enumerate(tail, release):
                    pending += (left != 0) + (right != 0)
                    if left or right:
                        delays.append(f"delay {i} {at} {left} {right}")
            lines.append(f"released {release} nonzero {pending}")
            lines.extend(delays)
            lines.append(f"history rings {len(tracks)*1024} metadata {len(tracks)*64} samples 0 copies 0")
    for w in range(4):
        lines.append(f"stream {w} blocks {blocks[w]} frames {ends[w]}")
    lines.append(f"consumed {len(selected)} changes {len(switches)} products {products} extra {peak}")
    lines.append("shutdown nonzero 0")
    return "\n".join(lines) + "\n" + stereo(output)


def requests(multi):
    bank, tracks = specimen()
    body = sheet(bank, tracks)
    audio = frames(bank, tracks)
    assert len(audio) == 64 and audio[-1] == (25600, 0)
    assert all(pair == (0, 0) for pair in audio[1:17])
    assert "clips 2 1" in stereo(audio)
    for command in ["mix", "workers 3", "reverse 16", "borrow 65"]:
        yield command + "\n" + body, stereo(audio)
    yield "export\n" + body, wav(audio)
    for order in ("normal", "reverse"):
        pattern = "1,3,16,65" if order == "normal" else "17,1,3,16"
        for form, want in [("frames", stereo(audio)), ("wav", wav(audio))]:
            source = f"parallel {form} {order} {pattern}\n" + body
            if order == "normal" and form == "frames":
                example = Path(__file__).with_name("fixtures") / "parallel.mix"
                assert example.read_text() == source + "\n"
            yield source, want
        want = trace(bank, tracks, order == "reverse", list(map(int, pattern.split(","))))
        yield f"parallel trace {order} {pattern}\n" + body, want
    # Equal and opposite echoes must both survive, even when the entire
    # rendered track pair is quiet. Delays cross slot 63 into slot 62.
    bank = {"echo": [0]*63 + [256], "off": [0]}
    tracks = [Track("one", 63, "echo", "off", [11]), Track("two", 63, "echo", "off", [-11])]
    expected = trace(bank, tracks, True, [65, 16, 3])
    assert "delay 1 126 -2816 0\ndelay 0 126 2816 0" in expected
    assert "frames 127 clips 0 0" in expected
    yield "parallel trace reverse 65,16,3\n" + sheet(bank, tracks), expected
    yield "parallel wav normal 256\n" + sheet(bank, tracks), wav([(0, 0)] * 127)
    yield Path(__file__).with_name("fixtures").joinpath("join.mix").read_text(), stereo([(0, 25600), (25600, 0)])
    bank, tracks = multi
    yield "parallel trace reverse 3,1\n" + sheet(bank, tracks), trace(bank, tracks, True, [3, 1])
    yield "parallel frames normal 1\n" + sheet(bank, tracks), stereo(frames(bank, tracks))
    yield "parallel wav normal 16", wav([])
    yield "parallel trace normal 3", trace({}, [], False, [3])
    yield "parallel frames normal 1,0", "error 1 block\n"
    yield "parallel frames normal " + ",".join(["1"]*33), "error 1 pattern\n"
    yield "parallel frames normal 1 excess", "error 1 command\n"
    yield "parallel frames side 1", "error 1 assignment\n"
    yield "parallel bad normal 1", "error 1 output\n"
    yield "parallel wav normal 2\ntrack bad 0 a b 1", "error 2 left\n"


def paired(ir):
    text = ir.read_text()
    assert text.startswith("valvalia-ir 1\n")
    files = re.findall(r'^source "([^"]+)"', text, re.M)
    functions = re.findall(r'^fn (.*?)\n(.*?)^endfn$', text, re.M | re.S)
    assert any('::par_for_each<' in name for name, _ in functions)
    pairs = []
    for number, (name, body) in enumerate(functions):
        if "::visit_chunks<" not in name:
            continue
        source = files[int(name.rsplit(" file ", 1)[1])]
        assert source.endswith("/library/slice.vva")
        for site, a, b in re.findall(r'^@(\S+) par\n@\S+ call \d+ (\d+) .*\n@\S+ call \d+ (\d+) ', body, re.M):
            assert int(a) == int(b) == number
            pairs.append(f"{Path(source).name}:{site} recursive pair {number}")
    assert pairs, "missing recursive paired calls"
    print("IR", *pairs, flush=True)


def sample(binary, temp, grant, width):
    bank, tracks = speed.workload()
    text = f"parallel frames normal {width}\n" + sheet(bank, tracks)
    count = min(8, 131072 // (len(text) + 5))
    assert count >= 2
    batch = "\n---\n".join([text] * count).encode()
    want = stereo(frames(bank, tracks)).encode() * count
    source, dest = temp / "repeat.mix", temp / "repeat.output"
    source.write_bytes(batch)
    with source.open("rb") as src, dest.open("wb") as dst:
        with subprocess.Popen([binary], stdin=src, stdout=dst) as child:
            status = Path("/proc") / str(child.pid) / "status"
            observed = Counter()
            deadline = time.monotonic() + 35
            try:
                while child.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError("thread sampler")
                    try:
                        line = re.search(r"^Threads:\s+(\d+)", status.read_text(), re.M)
                    except (FileNotFoundError, ProcessLookupError):
                        break
                    if line:
                        observed[int(line.group(1))] += 1
                    time.sleep(0.0001)
                assert child.wait(timeout=3) == 0
            finally:
                if child.poll() is None:
                    child.kill()
    assert dest.read_bytes() == want
    # A Linux task count is a process snapshot. It cannot tell how
    # many of these tasks are running the visitor at the same time.
    assert observed and min(observed) >= 1
    if grant == 1:
        assert max(observed) == 1
    print(f"native threads={grant} block={width} peak={max(observed)} "
          f"histogram={dict(sorted(observed.items()))} repeats={count}", flush=True)
