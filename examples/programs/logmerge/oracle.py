"""Reconstruct completed entries from byte zero on every observation."""


class Bad(Exception):
    def __init__(self, job, offset, reason):
        self.data = f"error {job} {offset} {reason}\n".encode()


def parse(job, data, ended):
    rows = []
    offset = 0
    mark = 0
    opened = False
    for line in data.split(b"\n")[:-1]:
        def reject(reason):
            raise Bad(job, offset, reason)
        if offset + min(len(line), 4096) >= 65536:
            reject("total")
        if len(line) >= 4096:
            reject("long")
        if not line:
            reject("blank")
        if line.startswith(b" "):
            if not opened:
                reject("orphan")
            if not all(32 <= b <= 126 for b in line):
                reject("text")
            t, j, i, text = rows[-1]
            rows[-1] = (t, j, i, text + line + b"\n")
            offset += len(line)+1
            continue
        if line.startswith(b"@"):
            if not line.startswith(b"@ ") or not line[2:].isdigit() or int(line[2:]) > 4294967295:
                reject("mark")
            if int(line[2:]) < mark:
                reject("decrease")
            mark = int(line[2:])
            opened = False
            offset += len(line)+1
            continue
        fields = line.split(b" ", 2)
        if not fields[0].isdigit() or int(fields[0]) > 4294967295:
            reject("time")
        if len(fields) != 3 or not fields[2] or len(fields[1]) != 1:
            reject("fields")
        if fields[1] not in (b"I", b"W", b"E"):
            reject("level")
        if not all(32 <= b <= 126 for b in fields[2]):
            reject("text")
        if int(fields[0]) < mark:
            reject("late")
        opened = True
        rows.append((int(fields[0]), job, len(rows), line+b"\n"))
        offset += len(line)+1
    if min(len(data), offset + 4097) > 65536:
        raise Bad(job, offset, "total")
    if len(data)-offset > 4096:
        raise Bad(job, offset, "long")
    if ended and offset != len(data):
        raise Bad(job, offset, "fragment")
    return mark, rows[:-1] if opened and not ended else rows


def encode(row):
    t, job, serial, payload = row
    return f"{t} {job} {serial} {payload.hex()}\n".encode()


def token(chunk):
    if chunk is None:
        return b"!"
    return b"+" + chunk.hex().encode()


def single(name, chunks):
    script = f"log {len(chunks)+1}\n".encode()
    script += b"".join(token(chunk)+b"\n" for chunk in chunks) + b"!\n"
    try:
        data = b""
        for chunk in chunks:
            data += chunk
            parse(0, data, False)
        rows = parse(0, data, True)[1]
        return name, script, b"".join(map(encode, rows))+b"done\n"
    except Bad as exc:
        return name, script, exc.data


IDLE = "-"


def script(steps, mode="sort", limit=65536):
    out = f"{mode} {len(steps)} {len(steps[0])} {limit}\n".encode()
    for actions in steps:
        out += b" ".join(b"-" if a == IDLE else token(a) for a in actions) + b"\n"
    return out


def replay(steps, limit=65536, trace=False, stats=False, transfers=None):
    jobs = len(steps[0])
    streams = [b""] * jobs
    ended = [False] * jobs
    seen = set()
    output = bytearray()
    published = []
    peaks = [0]*5
    pending = list(steps)
    for i, actions in enumerate(pending):
        partial = opened = 0
        closed = []
        low = 1 << 32
        try:
            for j, a in enumerate(actions):
                if a != IDLE:
                    if ended[j]:
                        raise Bad(j, len(streams[j]), "ended")
                    if a is None:
                        ended[j] = True
                    else:
                        streams[j] += a
                mark, rows = parse(j, streams[j], ended[j])
                if stats:
                    stop = streams[j].rfind(b"\n")+1
                    partial += len(streams[j])-stop
                    full = parse(j, streams[j][:stop], True)[1]
                    opened += sum(len(r[3]) for r in full[len(rows):])
                if not ended[j]:
                    low = min(low, mark)
                closed.extend(row for row in rows if row[1:3] not in seen)
        except Bad as exc:
            return output + exc.data
        eligible = sorted(r for r in closed if r[0] < low)[:limit]
        if stats:
            waiting = sum(len(r[3]) for r in closed)
            sent = sum(len(a) for a in actions if isinstance(a, bytes))
            batches = [sorted(r for r in closed if r[1] == j and r[0] < low)[:limit]
                       for j in range(jobs)]
            offered = sum(len(r[3]) for batch in batches for r in batch)
            if transfers is not None:
                transfers.append(sum(map(len, batches)))
            peaks = list(map(max, peaks, [partial, opened, waiting, offered, sent]))
        published.extend(eligible)
        for row in eligible:
            assert row[1:3] not in seen
            seen.add(row[1:3])
            output += encode(row)
        if trace:
            for job in range(jobs):
                ids = [str(r[2]) for r in sorted(closed)
                       if r[1] == job and r[1:3] not in seen]
                output += (" ".join(["queue", str(job), *ids])+"\n").encode()
        output += f"step {i} {len(eligible)}\n".encode()
        if i+1 == len(pending) and all(ended) and len(eligible) < len(closed):
            pending.append((IDLE,)*jobs)
    if not all(ended):
        return output + b"script end\n"
    offline = sorted(r for j, stream in enumerate(streams) for r in parse(j, stream, True)[1])
    assert published == offline
    if stats:
        output += ("peaks " + " ".join(map(str, peaks)) + "\n").encode()
    return output + b"done\n"


def schedules():
    from itertools import combinations
    a = [b"3 I a\n@ ", b"4\n", None]
    b = [b"3 E b\n", b"  trace\n@ 4\n", None]
    for left in combinations(range(6), 3):
        x, y = iter(a), iter(b)
        yield [(next(x), IDLE) if i in left else (IDLE, next(y)) for i in range(6)]
    yield list(zip(a, b))
    yield [(b"8 I x\n@ 9\n", IDLE, b"7 I y\n@ 9\n"),
           (None, b"2 E late\n@ 8\n", None), (IDLE, None, IDLE)]
