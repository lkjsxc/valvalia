"""Packed successor graphs and a partition proof against the raw FAT words."""
from collections import Counter
from itertools import product
import struct

from images import Volume
from owners import check_owners
from reports import expand, fields


def graphs():
    # Distinct four-cluster components. Extra cases use disjoint words after them.
    v = Volume(clusters=5200, copies=2)
    for i, assignment in enumerate(product(range(6), repeat=4)):
        base = 2 + 4*i
        values = (*range(base, base+4), 0, 65535)
        for j, choice in enumerate(assignment):
            v.link(base+j, values[choice])
    v.put(0, "TAKEN", 5186, 512)
    v.link(5186)
    v.chain(5187, 5188, end=5186)
    v.link(5189, 0xfff7)
    v.link(5190, 0xfff4)
    v.link(5191, 1)
    v.link(5192, 5189)
    v.link(5193, 5190)
    v.link(5194, 5202)
    v.link(5195, 5196)
    v.raw[v.tables[1]+5196*2] = 1
    v.link(5197, 5198)
    v.link(5199, 5197)
    v.link(5200, 5197)
    v.link(5201, 5197)
    return v.raw


def word_tables(data):
    sector, stride, reserved, copies, roots, small, width, big = struct.unpack_from(
        "<HBHBHHxH8xI", data, 11)
    start = reserved + copies * width + (roots * 32 + sector - 1) // sector
    count = ((small or big) - start) // stride
    return [struct.unpack_from(f"<{count+2}H", data, (reserved + i*width) * sector)
            for i in range(copies)]


def partition(data, text):
    tables = word_tables(data)
    owners = check_owners(data, text)
    last = len(tables[0])
    raw = tables[0]
    state = {}
    for c in range(2, last):
        if c in owners:
            kind = "claimed"
        elif raw[c] != tables[-1][c]:
            kind = "uncertain"
        elif raw[c] == 0:
            kind = "free"
        elif raw[c] == 0xfff7:
            kind = "bad"
        elif raw[c] == 1 or 0xfff0 <= raw[c] <= 0xfff6:
            kind = "reserved"
        else:
            kind = "orphan"
        state[c] = kind
    counts = Counter(state.values())
    totals = [counts[k] for k in ("claimed", "orphan", "free", "bad", "reserved", "uncertain")]
    totals.append(sum(len(group) > 1 for group in owners.values()))
    if fields(text, "space") != [list(map(str, totals))] or sum(totals[:-1]) != last - 2:
        raise AssertionError("bad partition totals")
    pool = {c for c in state if state[c] == "orphan"}
    inbound = Counter(raw[c] for c in pool if raw[c] in pool)
    joins = [[str(c), str(n)] for c, n in sorted(inbound.items()) if n > 1]
    if fields(text, "join") != joins:
        raise AssertionError("join indegrees")
    covered = set()
    terminals = Counter()
    for runs, reason, arg in fields(text, "orphan"):
        path = expand(runs)
        here = set(path)
        if not path or len(path) != len(here) or covered & here or not here <= pool:
            raise AssertionError("duplicate, missing or misclassified orphan")
        if any(raw[a] != b for a, b in zip(path, path[1:])):
            raise AssertionError("non-edge inside orphan path")
        tail = raw[path[-1]]
        if tail in here:
            kind = "cycle"
        elif tail in covered:
            kind = "join"
        elif tail >= 0xfff8:
            kind = "end"
        elif tail >= last:
            kind = "invalid"
        else:
            kind = state[tail]
        if kind == "orphan" or (reason, arg) != (kind, str(tail)):
            raise AssertionError(f"orphan termination {reason} {arg} vs {kind} {tail}")
        covered.update(here)
        terminals[kind] += 1
    if covered != pool:
        raise AssertionError("unreported orphan")
    for kind in ("bad", "reserved"):
        observed = [c for row in fields(text, kind) for c in expand(row[0])]
        if observed != [c for c in state if state[c] == kind]:
            raise AssertionError(f"incorrect {kind} words")
    return totals, terminals


def exercise(replay):
    data = graphs()
    raw = word_tables(data)[0]
    assignments = set()
    for base in range(2, 5186, 4):
        choices = [base, base+1, base+2, base+3, 0, 65535]
        assignments.add(tuple(choices.index(word) for word in raw[base:base+4]))
    if assignments != set(product(range(6), repeat=4)):
        raise AssertionError("incomplete graph enumeration")
    text = replay.inventory("successors", data)
    totals, reasons = partition(data, text)
    if (totals[:6] != [1, 4330, 865, 1, 2, 1]
            or not {"claimed", "bad", "reserved", "invalid", "uncertain", "free",
                    "join", "cycle", "end"} <= reasons.keys()):
        raise AssertionError(f"graph coverage {totals} {reasons}")
    replay.reject("partition totals", partition, data, text.replace(b"space\t1\t", b"space\t0\t"))
    print(f"assignments={len(assignments)} vertices={sum(totals[:6])} reasons={dict(reasons)}")
