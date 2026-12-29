"""Individual tokens and numbered bytes. No circular search."""
from collections import deque


def workloads(path):
    for row in path.read_text().splitlines():
        yield row, answer(row)


def answer(row):
    words = iter(row.split())
    mode = next(words)
    ticks, n = int(next(words)), int(next(words))
    limits = {n: (int(next(words)), int(next(words)))}
    for i in range(n):
        assert int(next(words)) == i
        limits[i] = (int(next(words)), int(next(words)))
    events = [[] for _ in range(ticks)]
    for tick in words:
        op = next(words)
        if op == "start":
            args = int(next(words)), next(words), int(next(words))
        elif op == "cancel":
            args = (next(words),)
        else:
            i = n if op == "link" else int(next(words))
            args = i, int(next(words)), int(next(words))
        events[int(tick)].append((op, args))
    tokens = {i: [] for i in limits}
    queues = [deque() for _ in range(n)]
    uploads = {}
    pointer = 0
    original, end, cancelled = {}, {}, {}
    output = []
    for tick, arrivals in enumerate(events):
        opening = {i: len(tokens[i]) for i in limits}
        cuts = [0] * (n + 1)
        spill = [0] * (n + 1)
        spent = [0] * (n + 1)
        runs = []
        for op, args in arrivals:
            if op == "start":
                client, name, size = args
                queues[client].append(name)
                original[name] = size
                uploads[name] = deque(range(size))
            elif op == "cancel":
                name, = args
                cancelled[name] = tick
                next(q for q in queues if name in q).remove(name)
            else:
                i, capacity, rate = args
                limits[i] = capacity, rate
                cuts[i] += len(tokens[i][capacity:])
                del tokens[i][capacity:]
        for i, (capacity, rate) in limits.items():
            tokens[i].extend([tick] * rate)
            spill[i] = len(tokens[i][capacity:])
            del tokens[i][capacity:]
        while tokens[n]:
            order = [(i - pointer) % n for i in range(n) if queues[i] and tokens[i]]
            if not order:
                break
            i = (pointer + min(order)) % n
            pointer = (i + 1) % n
            tokens[n].pop()
            tokens[i].pop()
            spent[n] += 1
            spent[i] += 1
            name = queues[i][0]
            end[name] = tick
            offset = uploads[name].popleft()
            if not uploads[name]:
                queues[i].popleft()
            if runs and runs[-1][:2] == [tick, name]:
                assert sum(runs[-1][2:]) == offset
                runs[-1][3] += 1
            else:
                runs.append([tick, name, offset, 1])
        output.extend(f"send {t} {name} {start} {count}\n" for t, name, start, count in runs)
        if mode == "ledger":
            for i in [n, *range(n)]:
                rate = limits[i][1]
                output.append(f"meter {tick} {i} {opening[i]} {rate} {cuts[i]} "
                              f"{spill[i]} {spent[i]} {len(tokens[i])}\n")
                if i < n:
                    for name in queues[i]:
                        left = len(uploads[name])
                        output.append(f"queue {tick} {i} {name} {original[name]-left} {left}\n")
            output.append(f"next {tick} {pointer}\n")
    if mode == "ledger":
        sent = removed = waiting = 0
        for name, size in original.items():
            left = len(uploads[name])
            sent += size - left
            if name in cancelled:
                removed += left
                output.append(f"cancelled {name} {cancelled[name]} {size-left} {left}\n")
            elif left:
                waiting += left
                output.append(f"pending {name} {size-left} {left}\n")
            else:
                output.append(f"done {name} {end[name]} {size}\n")
        output.append(f"total {sent} {removed} {waiting}\n")
    return "".join(output)
