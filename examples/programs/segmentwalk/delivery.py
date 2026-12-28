"""Independent application oracle. Includes the cumulative delivery prefix."""


def verify(script, trace):
    cases = []
    want = {"A": bytearray(), "B": bytearray()}
    for line in script.splitlines():
        words = line.split()
        if words[0] in ("send", "hex"):
            payload = bytes.fromhex(words[2]) if words[0] == "hex" else words[2].encode()
            want["B" if words[1] == "A" else "A"].extend(payload)
        elif words[0] == "end":
            cases.append(want)
            want = {"A": bytearray(), "B": bytearray()}
    got = {"A": bytearray(), "B": bytearray()}
    start = {"A": 18, "B": 2**32 - 3}
    index = 0
    lines = trace.splitlines()
    for number, line in enumerate(lines):
        words = line.split()
        if words[0] == "deliver":
            _, tick, side, seq, payload = words
            data = bytes.fromhex(payload)
            offset = len(got[side])
            if int(seq) != (start[side] + offset) % 2**32:
                raise SystemExit(f"case {index}: repeated or unordered delivery at {line}")
            if not data or data != cases[index][side][offset:offset + len(data)]:
                raise SystemExit(f"case {index}: incorrect payload at {line}")
            got[side].extend(data)
        elif words[0] == "end":
            for side, expected in cases[index].items():
                if expected != got[side]:
                    raise SystemExit(f"case {index} {side}: expected {expected!r}, got {got[side]!r}")
            if any(got.values()):
                report = f"bytes A={got['A'].hex()} B={got['B'].hex()}"
                if lines[number + 1] != report:
                    raise SystemExit(f"case {index}: summary disagrees with deliveries")
            index += 1
            got = {"A": bytearray(), "B": bytearray()}
    if index != len(cases):
        raise SystemExit("missing end")


def arrivals(trace):
    """Reconstruct both inboxes from transmission metadata, including ties."""
    queue = {}
    sent = {"A": 0, "B": 0}
    for line in trace.splitlines():
        row = line.split()
        if row[0] == "tx":
            now, side = int(row[1]), row[2]
            sent[side] += 1
            if sent[side] != int(row[3]):
                raise SystemExit(f"bad ordinal {line}")
            for latency in map(int, row[-2:]):
                if latency:
                    key = now + latency, "B" if side == "A" else "A"
                    queue.setdefault(key, []).append(row[4:9])
        elif row[0] == "rx":
            key = int(row[1]), row[2]
            if not queue.get(key) or queue[key].pop(0) != row[3:]:
                raise SystemExit(f"unexpected arrival {line}")
        elif row[0] == "end":
            if any(tick < int(row[1]) and packets for (tick, _), packets in queue.items()):
                raise SystemExit("missing arrival")
            queue.clear()
            sent = {"A": 0, "B": 0}
