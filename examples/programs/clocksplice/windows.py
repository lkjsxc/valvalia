"""Independent paged scan over sessions with known flags, ties and cuts."""
from hashlib import sha256
import random
from chunks import chunked, good


def token(sid, raw, params, offset):
    root = sha256((raw + ";").encode()).hexdigest()
    message = " ".join(map(str, ["clocksplice-1", sid, root, *params, offset]))
    return f"{offset}:" + sha256(message.encode()).hexdigest()


def query(params, cursor="-"):
    return "W " + " ".join(map(str, [*params, cursor]))


def stream(a, b, shift):
    return ";".join([f"M {a} 0 {shift-4}", f"E {a} 0", f"E {a} 2", f"M {a} 4 {shift}",
                     f"E {a} 4", f"E {a} 6", f"M {a} 8 {shift+8}",
                     f"M {b} 0 {shift-4}", f"E {b} 1", f"E {b} 4", f"E {b} 8",
                     f"M {b} 12 {shift+8}", "D 1 2", f"P {a} 0 5", f"I {a} 0 0 0 8"])


def scan(params, shift):
    lo, hi, a, b, tolerance, _ = params
    events = [(shift+t, a, i, x, seg) for i, (t,x,seg) in
              enumerate([(-4,0,1), (-2,2,1), (0,4,1), (4,6,2)])]
    events += [(shift+t, b, i+4, x, 1) for i, (t,x) in enumerate([(-3,1),(0,4),(4,8)])]
    rows = []
    for t, d, n, x, seg in sorted(events):
        if lo <= t < hi:
            quality = "drift" if seg == 2 else "good"
            rows.append(f"event {d} {n} 0 {x} {t} {seg} {quality}")
    if lo <= shift+2 < hi:
        rows.append(f"point 0 {a} 0 5 {shift+2} 2 drift")
    for seg, start, end, flag in [(1, shift-4, shift, "good"), (2, shift, shift+8, "drift")]:
        if max(lo, start) < min(hi, end):
            rows.append(f"interval 1 {a} 0 {seg} {max(lo, start)} {min(hi,end)} {flag}")
    if lo <= shift < hi:
        rows.append(f"flag {a} 0 2 {shift}")
    for t, _, i, *_ in events[:4]:
        if lo <= t < hi:
            for u, _, j, *_ in events[4:]:
                if abs(t-u) <= tolerance:
                    rows.append(f"pair {i} {j}")
    return rows


def window_case(sid):
    rng = random.Random(sid)
    a, b = rng.sample(range(32), 2)
    shift = rng.randint(-500, 500)
    body = stream(a, b, shift)
    lo, hi = shift-4, shift+8
    params = (lo, hi, a, b, sid % 4, sid % 5 + 1)
    commands, answers = [], []
    full = scan(params, shift)
    pages = []

    def request(spec, start, size, invalid=False, override=None):
        cursor = "-" if not start else token(sid, body, params, start)
        n = len(commands)
        commands.append(query(spec, override or cursor))
        if invalid:
            answers.append(f"w {n} invalid")
            return []
        all_rows = scan(spec, shift)
        items = all_rows[start:start+size]
        end = start + len(items)
        more = token(sid, body, spec, end) if end < len(all_rows) else "end"
        answers.extend([f"w {n} {start} {len(items)} {more}", *items])
        return items

    for at in range(0, len(full), params[-1]):
        pages += request(params, at, params[-1])
    fresh = request((*params[:-1], 128), 0, 128)
    if pages != fresh:
        raise AssertionError("pages changed the result")
    cut = shift + (sid % 6)
    left = request((lo, cut, *params[2:-1], 128), 0, 128)
    right = request((cut, hi, *params[2:-1], 128), 0, 128)

    def units(rows):
        result = []
        for line in rows:
            if not line.startswith("interval "):
                result.append(line)
            else:
                fields = line.split()
                for t in range(int(fields[-3]), int(fields[-2])):
                    result.append((" ".join(fields[:-3]) + f" {t} " + fields[-1]))
        return sorted(result)
    if units(left + right) != units(full):
        raise AssertionError("window boundary lost or duplicated rows")
    request((lo+1, *params[1:]), params[-1], 0, True)
    request((*params[:4], params[4]+1, params[5]), params[-1], 0, True)
    request(params, params[-1], 0, True, token(sid+1, body, params, params[-1]))
    request(params, params[-1], 0, True, token(sid, body+" ", params, params[-1]))
    raw = (";".join([*commands, body])).encode()
    return chunked(sid, raw, rng), good(sid, raw, "\n".join(answers)+"\n")


def window_batches():
    for first in range(91000, 91048, 4):
        inputs, answers = zip(*(window_case(i) for i in range(first, first+4)))
        yield f"windows-{first}-{first+3}", b"".join(inputs), 4, 0, b"".join(answers)


def window_limits():
    # Resume a second physical recording with different cut positions. Only
    # the logical records participate in the fingerprint. Mutate one byte of
    # the same logical records, including a whitespace-only change.
    sid = 92000
    rng = random.Random(sid)
    body = stream(8, 2, 0)
    params = (-4, 8, 8, 2, 0, 2)
    rows = scan(params, 0)
    nxt = token(sid, body, params, 2)
    cases = []

    def recording(session, raw, spec, cursor, answer):
        data = (query(spec, cursor) + ";" + raw).encode()
        packet = chunked(session, data, rng)
        cases.append((packet, good(session, data, answer)))

    recording(sid, body, params, "-", "\n".join([f"w 0 0 2 {nxt}", *rows[:2]]) + "\n")
    after = token(sid, body, params, 4)
    recording(sid, body, params, nxt, "\n".join([f"w 0 2 2 {after}", *rows[2:4]]) + "\n")
    changed = (*params[:2], 2, 8, *params[4:])
    for session, raw, spec in ((sid+1, body, params), (sid, body+" ", params),
                               (sid, body, changed), (sid, body, (*params[:-1], 3))):
        recording(session, raw, spec, nxt, "w 0 invalid\n")
    for cursor in ("2", "3:", "bad", "0"+nxt, token(sid, body, params, 0),
                   token(sid, body, params, 1), token(sid, body, params, 1000000)):
        recording(sid, body, params, cursor, "w 0 invalid\n")
    recording(sid, body, (2, 2, *params[2:]), "-", "w 0 0 0 end\n")
    raw, answers = zip(*cases)
    yield "window-cursors", b"".join(raw), len(cases), 0, b"".join(answers)

    invalid = [b"W 2 1 0 1 0 1 -", b"W 1 2 0 1 0 0 -", b"W 1 2 0 1 0 1025 -",
               b"W 1 2 0 0 0 1 -", b"W 1 2 0 1 8000000000000000001 1 -"]
    inputs = [b"@7:"+s for s in invalid]
    results = [b"error 7 0 Range\n"] * len(inputs)
    inputs += [b"W 1 2 0 1 0 1 -", b"@9:E 0 2;W 1 2 0 1 0 1 -", b"@8:W 0 1 2 3 4 5"]
    results += [b"error Syntax\n", b"error 9 6 Syntax\n", b"error 8 0 Syntax\n"]
    yield "window-refusals", b"\n".join(inputs), len(inputs), 2, b"".join(results)


def audit_windows(raw, output):
    """Reassemble printed pages, check scan order and partition time units."""
    totals = dict(scans=0, pages=0, invalid=0, requests=0, resumed=0)

    def units(rows):
        result = []
        for row in rows:
            if row.startswith(b"interval "):
                fields = row.split()
                begin, end = map(int, fields[-3:-1])
                assert 0 < end - begin <= 12
                for t in range(begin, end):
                    result.append((*fields[:-3], t, fields[-1]))
            else:
                result.append(tuple(row.split()))
        return sorted(result)

    answers = iter(output.splitlines())
    for frame in raw.splitlines():
        ident, parts = frame[1:].split(b":", 1)
        records = parts.replace(b"|", b"").split(b";")
        commands = [r.split() for r in records if r.startswith(b"W ")]
        assert next(answers).split()[:2] == [b"session", ident]
        assert len(commands) >= 8
        pages, scans = [], []
        cursor = b"-"
        for i, command in enumerate(commands):
            totals["requests"] += 1
            fields = next(answers).split()
            assert fields[:2] == [b"w", str(i).encode()]
            tail = len(commands) - i
            if tail <= 4:
                assert fields[2:] == [b"invalid"]
                totals["invalid"] += 1
                continue
            begin, length = map(int, fields[2:4])
            assert length <= int(command[6])
            values = [next(answers) for _ in range(length)]
            if tail > 7:
                assert begin == len(pages) and command[7] == cursor
                cursor = fields[4]
                if cursor != b"end":
                    assert length == int(command[6])
                pages.extend(values)
                totals["pages"] += 1
                totals["resumed"] += int(begin > 0)
            else:
                assert begin == 0 and fields[4] == b"end"
                scans.append(values)
        full, left, right = scans
        assert cursor == b"end" and full == pages and units(left + right) == units(full)
        totals["scans"] += 1
    assert next(answers, None) is None
    return totals
