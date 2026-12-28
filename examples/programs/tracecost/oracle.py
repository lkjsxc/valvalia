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
