"""Independent application oracle. Includes the cumulative delivery prefix."""


def verify(script, trace):
    cases = []
    want = {"A": bytearray(), "B": bytearray()}
    for line in script.splitlines():
        words = line.split()
        if words[0] == "send":
            want["B" if words[1] == "A" else "A"].extend(words[2].encode())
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
