"""Full capture model. Frame positions come from the source script."""
from dataclasses import dataclass


@dataclass
class Save:
    name: int
    at: int
    past: int
    future: int = 0

    @property
    def first(self):
        return max(0, self.at - self.past)


def simulate(script):
    rows = []
    def complete(end=False):
        for save in pending[:]:
            stop = save.at + save.future
            if not end and len(frames) < stop:
                continue
            pending.remove(save)
            selected = frames[save.first:stop]
            last = save.first + len(selected) - 1
            flag = int(stop > len(frames))
            rows.append(f"clip {save.name} {save.first} {last} {w} {h} {fps} {len(selected)} {flag}")
            for i, raw in enumerate(selected):
                if trace:
                    mode, data = packet(selected, i)
                    rows.append(f"packet {save.name} {save.first+i} {mode} {data.hex()}")
                rows.append(raw.hex())

    for line_no, line in enumerate(script.decode().splitlines(), 1):
        cmd, *fields = line.split()
        args = list(map(int, fields))
        if cmd == "video":
            w, h, fps, window = args
            frames = []
            trace = False
            seen = set()
            pending = []
        elif cmd == "save":
            name, past, *future = args
            assert 0 < past <= window and frames and name not in seen
            seen.add(name)
            pending.append(Save(name, len(frames), past, *future))
            complete()
        elif cmd == "trace":
            trace = True
        elif cmd == "held":
            held = set(range(max(0, len(frames) - window), len(frames)))
            for req in pending:
                held.update(range(req.first, len(frames)))
            rows.append("held" + "".join(f" {i}" for i in sorted(held)))
        elif cmd == "end":
            complete(True)
        else:
            raw = bytes.fromhex(line)
            assert len(raw) == w*h
            frames.append(raw)
            complete()
    return "".join(row + "\n" for row in rows).encode()


def packet(frames, i):
    if i == 0:
        return "raw", frames[0]
    return "xor", bytes(a ^ b for a, b in zip(frames[i], frames[i-1]))


def unpack(output, work):
    rows = iter(output.splitlines())
    count = 0
    for row in rows:
        if not row.startswith(b"clip "):
            continue
        name, first, last, w, h, fps, n, flag = map(int, row.split()[1:])
        assert n == last - first + 1 and fps > 0 and flag in (0, 1)
        raw = []
        for i in range(n):
            line = next(rows)
            if line.startswith(b"packet "):
                _, clip, num, tag, payload = line.split()
                assert (int(clip), int(num)) == (name, first+i)
                data = bytes.fromhex(payload.decode())
                assert tag == (b"xor" if i else b"raw")
                decoded = bytes(a ^ b for a, b in zip(data, raw[-1])) if i else data
                line = next(rows)
                assert line == decoded.hex().encode()
            raw.append(bytes.fromhex(line.decode()))
        assert all(len(frame) == w*h for frame in raw)
        path = work / f"{name}.gray8"
        path.write_bytes(b"".join(raw))
        data = path.read_bytes()
        assert [data[i:i+w*h] for i in range(0, len(data), w*h)] == raw
        count += 1
    return count
