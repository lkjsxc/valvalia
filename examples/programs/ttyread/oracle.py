"""Closed-form, single-read answers for the four-tick grid."""
from itertools import product

CHOICES = [None, 120, 127, 10, 4]


def line_answer(arrivals):
    # Split before editing. Work backwards in each span so an erase
    # never reaches into a completed line.
    def edited(span):
        left = []
        debt = 0
        for tick, value in reversed(span):
            if value == 127:
                debt += 1
            elif debt:
                debt -= 1
            else:
                left.append((tick, value))
        return left[::-1]

    start = 0
    records = []
    ends = []
    for i, (tick, value) in enumerate(arrivals):
        if value in (4, 10):
            body = edited(arrivals[start:i])
            records.append(body + ([(tick, value)] if value == 10 else []))
            ends.append(tick)
            start = i + 1
    tail = edited(arrivals[start:])
    if not records:
        return None, [], [], tail
    head = records.pop(0)
    if len(head) > 3:
        records.insert(0, head[3:])
    return (ends[0], 'line' if head else 'record'), head[:3], records, tail


def byte_answer(arrivals):
    times = [t for t, _ in arrivals]
    threshold = times[2] if len(times) >= 3 else None
    expiry = next((a + 2 for a, b in zip(times, times[1:] + [7]) if b - a >= 2), None)
    if threshold is not None and (expiry is None or threshold < expiry):
        return (threshold, 'minimum'), arrivals[:3], arrivals[3:]
    if expiry is None:
        return None, [], arrivals
    split = sum(t < expiry for t in times)
    return (expiry, 'expiry'), arrivals[:split], arrivals[split:]


def values(items):
    return ''.join(f' {b}@{t+1}' for t, b in items)


def grid(line):
    profile = 'line test keep' if line else 'byte test keep 3 2'
    for choices in product(CHOICES, repeat=4):
        arg = f'trace {profile} start test 0 read 3'
        for t, b in enumerate(choices, 1):
            arg += f' {t} advance' if b is None else f' {t} byte {b}'
        arg += ' 7 advance'
        data = [(t, b) for t, b in enumerate(choices, 1) if b is not None]
        if line:
            result, taken, records, edit = line_answer(data)
            left = sum(records, [])
        else:
            result, taken, left = byte_answer(data)
        out = '' if not result else f'read 1 0 {result[0]} {result[1]}{values(taken)}\n'
        out += f'left{values(left)}\n'
        if line:
            out += 'records' + ''.join(f' {len(r)}' for r in records) + f'\nedit{values(edit)}\n'
        if not result:
            out += 'wait 1 0 3 ' + ('line' if line else 'minimum 3') + '\n'
        yield arg, out
