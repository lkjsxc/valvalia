"""Full capture model. Frame positions come from the source script."""
from dataclasses import dataclass


@dataclass
class Save:
    name: int
    at: int
    past: int
    future: int = 0
    slot: int = 0
    cursor: int = 0
    ready: bool = False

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
            selected = frames[save.first:stop]
            last = save.first + len(selected) - 1
            flag = int(stop > len(frames))
            info = f"{save.name} {save.first} {last} {w} {h} {fps} {len(selected)} {flag}"
            pending.remove(save)
            if streaming:
                rows.append(f"begin {info} {save.slot} {generation[save.slot]}")
                save.ready = True
                continue
            del active[save.slot]
            rows.append(f"clip {info}")
            for i, raw in enumerate(selected):
                if trace:
                    mode, data = packet(selected, i)
                    rows.append(f"packet {save.name} {save.first+i} {mode} {data.hex()}")
                rows.append(raw.hex())

    def retained():
        held = set() if draining else set(range(max(0, len(frames) - window), len(frames)))
        for req in active.values():
            held.update(range(req.first + req.cursor, min(req.at + req.future, len(frames))))
        return held

    def storage():
        if not copy:
            return len(retained())
        saved = sum(min(req.at + req.future, len(frames)) - req.first - req.cursor
                    for req in active.values())
        return min(window, len(frames)) + saved

    def remaining():
        held = retained()
        rows.append("held" + "".join(f" {i}" for i in sorted(held)))

    def release(name, i):
        if not ledger:
            return
        live = name != 0 and not draining and max(0, len(frames)-window) <= i < len(frames)
        count = sum(req.first + req.cursor <= i < min(req.at + req.future, len(frames))
                    for req in active.values())
        rows.append(f"release {name} {i} {count + int(live)}")

    def cancel(name):
        nonlocal cancelled
        cancelled += 1
        req = next(r for r in active.values() if r.name == name)
        if req in pending:
            pending.remove(req)
        del active[req.slot]
        for i in range(req.first + req.cursor, min(req.at + req.future, len(frames))):
            release(name, i)
        rows.append(f"cancelled {req.name} {req.cursor}")

    def step(mask, remove=0):
        nonlocal steps, peak_history, peak_packets, accepted, discarded, completed
        steps += 1
        if trace:
            rows.append(f"joined {steps} 4")
        batch = sorted(active.items())
        sending = [req for slot, req in batch if mask & (1 << slot) and req.ready
                   and req.first + req.cursor < min(req.at + req.future, len(frames))]
        encoders = {r.slot for r in sending if not r.cursor}
        peak_packets = max(peak_packets, len(sending))
        def sample():
            return len(encoders) + 2 * sum(r.cursor > 0 for r in active.values())
        peak_history = max(peak_history, sample())
        if remove:
            cancel(remove)
            encoders.intersection_update(active)
        for slot, req in batch:
            if not req.ready or not mask & (1 << slot):
                continue
            selected = frames[req.first:req.at+req.future]
            if req.name == remove:
                if req.cursor < len(selected):
                    discarded += 1
                    rows.append(f"discard {steps} {slot} {remove} {w*h}")
            elif req.cursor == len(selected):
                completed += 1
                rows.append(f"finish {req.name} {req.cursor}")
                del active[slot]
            else:
                tag, delta = packet(selected, req.cursor)
                i = req.first + req.cursor
                rows.append(f"packet {req.name} {i} {tag} {delta.hex()}")
                rows.append(f"row {req.name} {i} {frames[i].hex()}")
                req.cursor += 1
                release(req.name, i)
                accepted += 1
                encoders.discard(slot)
                peak_history = max(peak_history, sample())
        remaining()

    for line_no, line in enumerate(script.decode().splitlines(), 1):
        cmd, *fields = line.split()
        args = list(map(int, fields)) if cmd not in ("layout", "workers") else fields
        if cmd == "video":
            w, h, fps, window = args
            frames = []
            ledger = trace = False
            seen = set()
            pending = []
            active = {}
            generation = [0] * 4
            streaming = False
            steps = 0
            stats = draining = copy = False
            copied = 0
            peak_store = peak_history = peak_packets = 0
            accepted = discarded = completed = cancelled = 0
            size = w*h
        elif cmd == "save":
            name, past, *future = args
            assert 0 < past <= window and frames and name not in seen
            seen.add(name)
            slot = next(i for i in range(4) if i not in active)
            generation[slot] += 1
            save = Save(name, len(frames), past, *future, slot=slot)
            active[slot] = save
            pending.append(save)
            if copy:
                copied += len(frames) - save.first
            peak_store = max(peak_store, storage())
            complete()
        elif cmd == "cancel":
            cancel(*args)
        elif cmd == "trace":
            trace = True
        elif cmd == "held":
            remaining()
        elif cmd == "ledger":
            ledger = True
        elif cmd == "workers":
            assert args[0] in ("serial", "forward", "reverse")
        elif cmd == "layout":
            copy = args == ["copy"]
        elif cmd == "stats":
            stats = True
        elif cmd == "stream":
            streaming = True
        elif cmd in ("step", "race"):
            step(*args)
        elif cmd == "end":
            complete(True)
            before = steps
            draining = True
            for i in range(max(0, len(frames)-window), len(frames)):
                release(0, i)
            while active:
                step(15)
            if stats:
                rows.append(f"peak {peak_store*size} {peak_history*size} {peak_packets*size}")
                rows.append(f"traffic {copied*size} {(accepted + discarded)*size*2}")
                rows.append(f"shutdown {steps} {steps-before} {accepted} {discarded} {completed} {cancelled}")
        else:
            raw = bytes.fromhex(line)
            assert len(raw) == w*h
            if len(frames) >= window:
                release(0, len(frames)-window)
            frames.append(raw)
            copied += len(pending) if copy else 0
            peak_store = max(peak_store, storage())
            complete()
    return "".join(row + "\n" for row in rows).encode()


def packet(frames, i):
    if i == 0:
        return "raw", frames[0]
    return "xor", bytes(a ^ b for a, b in zip(frames[i], frames[i-1]))


def reassemble(output):
    """Decode the packet stream into complete stage-three exports."""
    open_clips = {}
    rows = []
    for line in output.splitlines():
        op, *args = line.split()
        if op == b"begin":
            name, first, last, w, h, fps, n, flag, slot, generation = map(int, args)
            assert name not in open_clips
            open_clips[name] = (args[:8], [], [])
        elif op == b"packet" and open_clips:
            name, num, tag, data = args
            info, decoded, confirmed = open_clips[int(name)]
            assert int(num) == int(info[1]) + len(decoded)
            assert tag == (b"xor" if decoded else b"raw")
            payload = bytes.fromhex(data.decode())
            if decoded:
                payload = bytes(x ^ y for x, y in zip(payload, decoded[-1], strict=True))
            decoded.append(payload)
        elif op == b"row" and open_clips:
            name, num, data = args
            info, decoded, confirmed = open_clips[int(name)]
            assert int(num) == int(info[1]) + len(confirmed)
            assert data == decoded[len(confirmed)].hex().encode()
            confirmed.append(data)
        elif op == b"cancelled":
            name, count = map(int, args)
            discarded = open_clips.pop(name, None)
            assert count == (len(discarded[2]) if discarded else 0)
        elif op == b"finish":
            name, count = map(int, args)
            info, decoded, confirmed = open_clips.pop(name)
            assert count == len(confirmed) == len(decoded) == int(info[6])
            rows.append(b"clip " + b" ".join(info))
            rows.extend(confirmed)
    assert not open_clips
    return b"".join(row + b"\n" for row in rows)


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
