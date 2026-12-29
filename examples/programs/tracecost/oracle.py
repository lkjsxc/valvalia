"""Synthetic fixture model. Resolve a PC by scanning the unsorted current ranges."""


def symbol(ranges, address):
    return next((name for start, end, name in ranges if start <= address < end),
                f"@{address}")


def publish(ranges, words):
    shadow = list(ranges)
    it = iter(words)
    for op in it:
        lo = int(next(it))
        if op == "-":
            for i, entry in enumerate(shadow):
                if entry[0] == lo:
                    del shadow[i]
                    break
            else:
                return ranges, "unload"
        else:
            hi, name = int(next(it)), next(it)
            if lo >= hi:
                return ranges, "range"
            if any(max(lo, a) < min(hi, b) for a, b, _ in shadow):
                return ranges, "overlap"
            shadow.append((lo, hi, name))
    return shadow, None


def audit(data):
    out = []
    ranges = []
    version = 0
    for line, row in enumerate(data.splitlines()[1:], 1):
        verb, *words = row.split()
        if verb == "map":
            ranges, error = publish(ranges, words)
            if error:
                out.append(f"error {line} 1 {error}")
            else:
                version += 1
            listing = "".join(f" {lo}..{hi}={name}" for lo, hi, name in sorted(ranges))
            out.append(f"version {version}{listing}")
        if verb == "sample":
            out.extend(f"at {pc} {symbol(ranges, int(pc))}" for pc in words[3:])
    return "".join(line + "\n" for line in out)


def immediate(body):
    version = 0
    ranges = []
    records = []
    for row in body.splitlines():
        verb, *words = row.split()
        if verb == "map":
            ranges, error = publish(ranges, words)
            assert not error, row
            version += 1
        if verb == "sample":
            thread, weight, depth, *stack = map(int, words)
            assert depth == len(stack)
            names = tuple(symbol(ranges, pc) for pc in stack)
            records.append((len(records), version, thread, weight, names))
    return records


def frames(records):
    return "".join(f"frame {i} {v} {t} {w} {' '.join(names)}\n"
                   for i, v, t, w, names in records)


def weights(records):
    result = {}
    for _, _, _, weight, names in records:
        path = ";".join(names)
        result[path] = result.get(path, 0) + weight
    return result


def folded(records):
    return "".join(f"{path} {n}\n" for path, n in sorted(weights(records).items()))


def hot(records):
    from collections import Counter
    own, inclusive, calls, costs = (Counter() for _ in range(4))
    for _, _, _, w, names in records:
        own[names[-1]] += w
        inclusive.update({name: w for name in names})
        for edge in zip(names, names[1:]):
            calls[edge] += 1
            costs[edge] += w
    out = [f"total {len(records)} {sum(own.values())}"]
    for name in sorted(inclusive, key=lambda key: (-own[key], key)):
        out.append(f"hot {name} {own[name]} {inclusive[name]}")
    for a, b in sorted(calls):
        out.append(f"edge {a} {b} {calls[a, b]} {costs[a, b]}")
    return "".join(line + "\n" for line in out)


def diff(before, after):
    a, b = weights(immediate(before)), weights(immediate(after))
    changes = [(b.get(p, 0) - a.get(p, 0), p) for p in a.keys() | b.keys()]
    return "".join(f"{p} {a.get(p, 0)} {b.get(p, 0)} {d:+d}\n"
                   for d, p in sorted(changes, key=lambda item: (-item[0], item[1])))


def replay(data):
    # Name all samples immediately. The queue model needs only IDs and numbers.
    records = immediate(data)
    queues = [[], []]
    log = []
    mode = data.splitlines()[0]
    track = mode != "replay"
    sizes = [0]
    seen = set()
    ranges = []
    peak = 0
    cancelled = set()
    version = 0
    batch = 0
    sequence = 0

    def drain(limits):
        for worker, n in enumerate(limits):
            for key, v, _ in queues[worker][:n]:
                log.append(f"done {key} {worker} {v}\n")
            del queues[worker][:n]

    def live():
        nonlocal peak
        if track:
            ids = {version} | {v for queue in queues for _, v, _ in queue}
            if mode == "private":
                held = {(v, w) for w, q in enumerate(queues) for _, v, _ in q}
                held.update(pair for pair in seen if pair[0] == version)
                size = sizes[version] + sum(sizes[v] for v, _ in held)
            else:
                size = sum(sizes[v] for v in ids)
            peak = max(peak, size)
            log.append("live" + "".join(f" {v}" for v in sorted(ids)) + "\n")

    for line, row in enumerate(data.splitlines()[1:], 1):
        verb, *words = row.split()
        if verb == "map":
            version += 1
            ranges, error = publish(ranges, words)
            assert not error
            sizes.append(sum(len(name) for _, _, name in ranges))
        if verb == "enqueue":
            worker, size = map(int, words)
            seen.add((version, worker))
            queues[worker].append((batch, version, range(sequence, sequence + size)))
            batch += 1
            sequence += size
        if verb == "drain":
            drain(map(int, words))
        if verb == "cancel":
            target = int(words[0])
            found = False
            for worker, queue in enumerate(queues):
                for ix, (key, v, samples) in enumerate(queue):
                    if key == target:
                        cancelled.update(samples)
                        del queue[ix]
                        log.append(f"cancel {key} {worker} {v}\n")
                        found = True
                        break
            if not found:
                return f"error {line} 1 pending\n"
        if verb in {"map", "enqueue", "cancel", "drain"}:
            live()
    drain([batch, batch])
    live()
    if track:
        log.append("live\n")
    if mode in ("private", "shared"):
        copied = sum(sizes[v] for v, _ in seen) if mode == "private" else 0
        log.append(f"cost {copied} {peak} {len(sizes)}\n")
    assert sequence == len(records)
    records = [r for r in records if r[0] not in cancelled]
    return "".join(log) + frames(records) + hot(records)
