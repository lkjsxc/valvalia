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
    runs = []
    for tick, arrivals in enumerate(events):
        for op, args in arrivals:
            if op == "start":
                client, name, size = args
                queues[client].append(name)
                uploads[name] = deque(range(size))
            elif op == "cancel":
                name, = args
                next(q for q in queues if name in q).remove(name)
            else:
                i, capacity, rate = args
                limits[i] = capacity, rate
                del tokens[i][capacity:]
        for i, (capacity, rate) in limits.items():
            tokens[i].extend([tick] * rate)
            del tokens[i][capacity:]
        while tokens[n]:
            order = [(i - pointer) % n for i in range(n) if queues[i] and tokens[i]]
            if not order:
                break
            i = (pointer + min(order)) % n
            pointer = (i + 1) % n
            tokens[n].pop()
            tokens[i].pop()
            name = queues[i][0]
            offset = uploads[name].popleft()
            if not uploads[name]:
                queues[i].popleft()
            if runs and runs[-1][:2] == [tick, name]:
                assert sum(runs[-1][2:]) == offset
                runs[-1][3] += 1
            else:
                runs.append([tick, name, offset, 1])
    return "".join(f"send {t} {name} {start} {count}\n" for t, name, start, count in runs)
