"""Controlled one-slot snapshot edits. Each pair shares the entire rest of the volume."""
from random import Random

from images import Volume
from longnames import slots

FIRST = 640800
COUNT = 60


def pairs():
    kinds = ("add", "rename", "size", "move", "reuse", "uncertain")
    for i in range(COUNT):
        seed = FIRST + i
        rng = Random(seed)
        kind = kinds[i % len(kinds)]
        v = Volume(stride=rng.choice((1, 2)), copies=2, reserved=rng.randint(1, 4))
        a, b = rng.sample(range(10, 4098), 2)
        n = rng.randrange(1, 510)
        slot = rng.randrange(1, 20)
        v.deleted(0, slot + 1)
        v.put(0, "STABLE", 2, 3)
        v.link(2)
        v.link(a, 0xfff7 if kind == "uncertain" else 0xffff)
        v.link(b)
        alias = f"A{seed}.BIN"
        if kind != "add":
            v.put(slot, alias, a, n)
        before = bytes(v.raw)
        name = f"B{seed}.BIN" if kind in ("rename", "reuse", "uncertain") else alias
        new = b if kind in ("move", "reuse") else a
        v.put(slot, name, new, n + int(kind == "size"))
        at = v.root + slot * 32
        assert before[:at] == v.raw[:at] and before[at+32:] == v.raw[at+32:]
        assert before[at:at+32] != v.raw[at:at+32]
        yield seed, before, v.raw, at, kind


def multi():
    """A parent rename, a long-name edit and three ambiguous changes."""
    v = Volume(copies=2)
    v.put(0, "SUB", 2, attr=16)
    v.link(2)
    v.put(0, "KEEP", 3, 10, parent=2)
    v.link(3)
    v.put(2, "A~1.BIN", 4, 100)
    v.link(4)
    alias = v.raw[v.root+64:v.root+75]
    v.raw[v.root+32:v.root+64] = slots(alias, "Alias one")[0]
    v.put(3, "ONE", 5, 5)
    v.put(4, "TWO", 5, 5)
    v.link(5)
    v.put(5, "EMPTY", 0)
    v.put(6, "BOTH", 6, 1)
    v.link(6)
    v.link(7)
    before = bytes(v.raw)
    v.put(0, "RENAMED", 2, attr=16)
    v.raw[v.root+32:v.root+64] = slots(alias, "Alias two")[0]
    v.put(3, "THREE", 5, 5)
    v.put(5, "NOTHING", 0)
    v.put(6, "BOTH", 7, 3)
    expected = [(v.root + 32*i, "rename" if i < 3 else "uncertain") for i in (0, 2, 3, 5, 6)]
    return before, v.raw, expected


def single_evidence(data, at):
    entry = data[at:at+32]
    if entry[0] == 229:
        return "-"
    name = entry[:8].decode().strip() + "." + entry[8:11].decode()
    start = int.from_bytes(entry[26:28], "little")
    size = int.from_bytes(entry[28:32], "little")
    table = int.from_bytes(data[14:16], "little")*512
    pos = table + start*2
    word = int.from_bytes(data[pos:pos+2], "little")
    state = {0xffff: "ok", 0xfff7: "bad"}[word]
    base = table + (2*17+2)*512
    return f"F|{name}||{size}|{start}|{start}+1|{state}|unique|0|{base}|{data[13]*512}"


def inverse(forward, backward):
    a = forward.decode().strip().split("\t")
    b = backward.decode().strip().split("\t")
    if (len(a) != 5 or len(b) != 5 or a[0] != "delta" or a[:2] != b[:2]
            or {"add": "remove", "remove": "add"}.get(a[2], a[2]) != b[2]
            or a[3:] != b[3:][::-1]):
        raise AssertionError("asymmetric comparison")


def exercise(replay):
    from collections import Counter
    counts = Counter()
    for seed, before, after, at, kind in pairs():
        self_diff = replay.operation(f"{seed}-self", before, "compare", before)
        if self_diff:
            raise AssertionError("nonempty self comparison")
        forward = replay.operation(f"{seed}-forward", before, "compare", after)
        backward = replay.operation(f"{seed}-backward", after, "compare", before)
        old = single_evidence(before, at)
        new = single_evidence(after, at)
        if forward != f"delta\t{at}\t{kind}\t{old}\t{new}\n".encode():
            raise AssertionError(f"{seed} wrong change {forward!r}")
        inverse(forward, backward)
        if seed == FIRST:
            replay.reject("asymmetric", inverse, forward, forward)
        counts[kind] += 1
    if counts != {k: 10 for k in ("add", "rename", "size", "move", "reuse", "uncertain")}:
        raise AssertionError("pair coverage")
    before, after, expected = multi()
    if replay.operation("multi-self", before, "compare", before):
        raise AssertionError("nonempty multi self")
    forward = replay.operation("multi-forward", before, "compare", after).splitlines()
    reverse = replay.operation("multi-backward", after, "compare", before).splitlines()
    for f, r, (at, tag) in zip(forward, reverse, expected, strict=True):
        inverse(f, r)
        if not f.startswith(f"delta\t{at}\t{tag}\t".encode()):
            raise AssertionError("alias, order or identity ambiguity")
    print("multi_slots=5 stable_child=1")
    print(f"pairs={sum(counts.values())} controls={dict(counts)} seeds={FIRST}..{FIRST+COUNT-1}")
