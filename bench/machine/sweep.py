"""Compare every byte position modulo 64 against the original residue."""

from hashlib import sha256
import json
import os
from pathlib import Path
import random
from statistics import correlation, median
import sys
import time

import check
import layout
import measure
import slice

ROUNDS = 8
COUNT = ROUNDS * 64 * 2
BASE = layout.LOOP % 64


def images():
    original = check.checked_original()
    pinned = dict(layout.layouts(original))
    result = []
    for residue in range(64):
        start = layout.BASE + (residue - BASE) % 64
        data = layout.place(original, start)
        if start in pinned and pinned[start] != data:
            raise ValueError("wrong reference copy")
        delta = start - layout.START
        slice.check(data, 0x423B + delta, 0x42F6 + delta)
        result.append(data)
    return result


def schedule():
    rng = random.Random(394918)
    for run in range(ROUNDS):
        if run % 4 == 0:
            orders = [rng.sample(range(4), 4) for _ in range(64)]
        offsets = list(range(64))
        rng.shuffle(offsets)
        for residue in offsets:
            # Balance the two pair orders and the two member orders in each
            # four-round block. Keep each control adjacent to its treatment.
            choice = orders[residue][run % 4]
            control_first = choice // 2
            for control in [control_first, 1 - control_first]:
                reverse = (choice + control) % 2
                yield run, residue, control, reverse


def usage(cpu, sibling):
    ticks = {}
    for line in Path("/proc/stat").read_text().splitlines():
        name, *values = line.split()
        if name in (f"cpu{cpu}", f"cpu{sibling}"):
            v = list(map(int, values))
            ticks[name] = sum(v[:3] + v[5:8]) / os.sysconf("SC_CLK_TCK")
    t = os.times()
    return (time.monotonic(), ticks[f"cpu{cpu}"], ticks[f"cpu{sibling}"],
            t.user + t.system + t.children_user + t.children_system)


def background(before, after):
    elapsed, busy, other, own = [b - a for a, b in zip(before, after)]
    return [100 * (busy - own) / elapsed, 100 * other / elapsed]


def choose_core():
    # The desktop exposes /proc but no sysfs topology. Require a unique peer.
    cores = {i: (info["physical id"], info["core id"]) for i, info in measure.cpuinfo().items()}
    pairs = []
    for cpu in sorted(os.sched_getaffinity(0)):
        sibling, = [i for i in cores if i != cpu and cores[i] == cores[cpu]]
        pairs.append((cpu, sibling))
    if len(pairs) == 1:
        return pairs[0]
    # Select before any sample, using only the preceding second of CPU time.
    before = {p: usage(*p) for p in pairs}
    time.sleep(1)
    return min(pairs, key=lambda p: sum(background(before[p], usage(*p))))


def capture(path):
    cpu, sibling = choose_core()
    kernel, model, cpu = measure.pin(cpu)
    print(kernel, model, "cpu", cpu, "sibling", sibling, flush=True)
    copies = images()
    count = 0
    try:
        with path.open("x") as out:
            print(json.dumps(dict(kernel=kernel, model=model, cpu=cpu, sibling=sibling,
                                  events=list(measure.EVENTS), ir=check.IR_HASH,
                                  hashes=[sha256(x).hexdigest() for x in copies])), file=out)
            for image in copies:
                measure.sample(image)
            before = usage(cpu, sibling)
            for run, residue, control, reverse in schedule():
                candidates = [copies[BASE], copies[BASE if control else residue]]
                order = [reverse, 1 - reverse]
                pair = {i: measure.sample(candidates[i]) for i in order}
                print(json.dumps([run, residue, control, reverse, pair[0], pair[1]]),
                      file=out, flush=True)
                count += 1
                if count % 128 == 0:
                    print("round", run + 1, "pairs", count, flush=True)
            print(json.dumps(dict(background=background(before, usage(cpu, sibling)))),
                  file=out)
    finally:
        print(f"pairs={count}/{COUNT} events={len(measure.EVENTS)}")


def ranks(values):
    ordered = sorted(values)
    return [ordered.index(v) + (ordered.count(v) - 1) / 2 for v in values]


def report(path):
    header, *rows, footer = map(json.loads, path.read_text().splitlines())
    if (len(rows) != COUNT or header["events"] != list(measure.EVENTS)
            or header["ir"] != check.IR_HASH or len(set(header["hashes"])) != 64):
        raise ValueError("wrong inputs or missing pairs")
    if any(header["hashes"][(BASE + start - layout.BASE) % 64] != expected
           for start, expected in layout.VARIANTS.items()):
        raise ValueError("reference hash")
    print(header["kernel"], header["model"], "cpu", header["cpu"], "sibling", header["sibling"])
    local, sibling = footer["background"]
    print(f"unaccounted busy {local:.2f}% sibling busy {sibling:.2f}%")
    if local > 5 or sibling > 3:
        raise ValueError("core busy")
    cells = {}
    for expected, row in zip(schedule(), rows):
        run, offset, control, reverse, a, b = row
        if (tuple(row[:4]) != expected or len(a) != len(b) or len(a) != len(measure.EVENTS)
                or any(type(x) is not int or x <= 0 for x in a + b)):
            raise ValueError("bad schedule or counters")
        for event, x, y in zip(measure.EVENTS, a, b):
            cells.setdefault((event, control, offset), []).append(100 * (y / x - 1))

    for event in measure.EVENTS:
        for control in (0, 1):
            ratios = [cells[event, control, off] for off in range(64)]
            first = [median(v[:4]) for v in ratios]
            second = [median(v[4:]) for v in ratios]
            a, b = ranks(first), ranks(second)
            rho = correlation(a, b) if len(set(a)) > 1 and len(set(b)) > 1 else 0
            low = sorted(range(64), key=first.__getitem__)[:8]
            held = median(second[k] for k in low)
            other = median(second[k] for k in range(64) if k not in low)
            print(f"{event:18} {'AA' if control else 'AB'} rho={rho:+.4f} "
                  f"held={held:+.5f}% rest={other:+.5f}% offsets={low}")
    print("cycle changes by offset, four-pair medians per half")
    print("offset AB1 AB2 AA1 AA2")
    for off in range(64):
        print(off, *(f"{median(cells['cycles', c, off][i:i + 4]):+.4f}%"
                     for c in (0, 1) for i in (0, 4)))
    print(f"complete pairs={len(rows)}/{COUNT} offsets=64/64 raw={sha256(path.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    mode, name = sys.argv[1:]
    if mode == "capture":
        capture(Path(name))
    elif mode != "report":
        raise ValueError("expected capture or report and a JSONL file name")
    report(Path(name))
