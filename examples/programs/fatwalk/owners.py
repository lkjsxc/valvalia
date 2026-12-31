"""Recover physical claims and directed edges from the exported walks."""
from collections import defaultdict
import struct

from images import Volume
from reports import expand, fields, records


def sharing():
    v = Volume()
    v.put(0, "PHOTOS", 2, attr=16)
    v.chain(2, 5)
    v.put(0, "INNER", 10, 2048, parent=2)
    v.put(1, "ALIAS", 2, attr=16)
    v.put(2, "MASTER", 20, 1536)
    v.put(3, "OTHER", 11, 2048)
    v.chain(10, 20, 21, 22)
    v.link(11, 20)
    v.put(4, "LEFT", 40, 1024)
    v.put(5, "RIGHT", 41, 1024)
    v.chain(40, 41, end=40)
    v.put(6, "SOLO", 60, 1024)
    v.chain(60, 61, end=60)
    v.put(7, "X", 80, 1024)
    v.put(8, "Y", 81, 512)
    v.chain(80, 81)
    return v.raw


def claims(data, text):
    offsets = {row[0]: int(row[1]) for row in fields(text, "slot")}
    rows = records(text)
    if len(rows) != len(offsets) or len(set(offsets.values())) != len(rows):
        raise AssertionError("slot identity")
    fat = 512 * struct.unpack_from("<H", data, 14)[0]
    other = fat + (data[16]-1) * struct.unpack_from("<H", data, 22)[0]*512
    blocks = next(int(n)//(512*data[13]) for name, _, n in fields(text, "map") if name == "data")

    def words(c):
        return tuple(struct.unpack_from("<H", data, at+2*c)[0] for at in (fat, other))

    owners = defaultdict(set)
    edges = defaultdict(set)
    loops = defaultdict(set)
    for uid, _, _, _, runs, status in rows:
        chain = expand(runs)
        slot = offsets[uid]
        first = struct.unpack_from("<H", data, slot+26)[0]
        if chain[:1] != ([first] if 2 <= first < blocks+2 else []):
            raise AssertionError("chain start differs from raw slot")
        if len(chain) != len(set(chain)) or any(c < 2 or c >= blocks+2 for c in chain):
            raise AssertionError("duplicate or out-of-range claim")
        for cluster in chain:
            owners[cluster].add(slot)
        for a, b in zip(chain, chain[1:]):
            if words(a) != (b, b):
                raise AssertionError("walk followed a disputed or absent edge")
            edges[a, b].add(slot)
        if chain:
            left, right = words(chain[-1])
            reason = status.split("+")[0]
            if (left != right) != (reason == "mirror"):
                raise AssertionError("disagreement did not end walk")
            if left == right and 2 <= left < blocks+2 and reason != "loop":
                raise AssertionError("premature walk end")
        if status.split("+")[0] == "loop":
            a = chain[-1]
            b = struct.unpack_from("<H", data, fat + 2*a)[0]
            if b not in chain:
                raise AssertionError("loop without a repeated target")
            edges[a, b].add(slot)
            loops[a, b].add(slot)
    return owners, edges, loops


def ids(values):
    return ",".join(map(str, sorted(values)))


def check_owners(data, text):
    owners, edges, loops = claims(data, text)
    spans = []
    for cluster, group in sorted(owners.items()):
        slots = ids(group)
        if spans and spans[-1][0] + spans[-1][1] == cluster and spans[-1][2] == slots:
            spans[-1][1] += 1
        else:
            spans.append([cluster, 1, slots])
    if fields(text, "own") != [[str(c), str(n), slots] for c, n, slots in spans]:
        raise AssertionError("incorrect claim span")
    for tag, table in [("edge", edges), ("loop", loops)]:
        expected = [[str(a), str(b), ids(group)] for (a, b), group in sorted(table.items())
                    if tag == "loop" or len(group) > 1]
        if fields(text, tag) != expected:
            raise AssertionError(f"incorrect {tag}")
    return owners


def exercise(replay):
    from images import golden
    for label, data in (("witness-nine", golden()), ("sharing", sharing())):
        text = replay.inventory(label, data)
        owners = check_owners(data, text)
        root = int.from_bytes(data[14:16], "little") + data[16]*int.from_bytes(data[22:24], "little")
        root *= 512
        if label == "witness-nine":
            if owners[9] != {root, root+64}:
                raise AssertionError("old shared cluster")
        else:
            directory = root + 2*512
            if (owners[2] != {root, root+32} or owners[20] != {root+64, root+96, directory}
                    or owners[81] != {root+224, root+256}
                    or len(fields(text, "loop")) != 3 or len(fields(text, "edge")) != 5):
                raise AssertionError("incomplete ownership coverage")
            replay.reject("claim span", check_owners, data, text.replace(b"own\t20\t3", b"own\t20\t2"))
    print("ownership=2 three_way_span=3 repeated_edges=5 closing_edges=3")
