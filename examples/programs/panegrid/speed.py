"""Generate comparable logs with a full-width opaque background."""
def workload(which, count):
    lines = ["10 80 24", "11 1 80 24 80 24 8"]
    if which == "scroll":
        for y in range(24):
            lines += [f"12 1 0 {y}", f"13 1 1 {65+y}"]
    elif which == "move":
        lines += ["11 2 81 25 12 6 0", "11 3 87 27 12 6 0"]
    for frame in range(count):
        if which == "sparse":
            lines += [f"12 1 {frame*11%80} {frame*7%24}", f"13 1 {frame%8} {65+frame%26}"]
        elif which == "scroll":
            lines += ["14 1 0 24 1", "12 1 0 23", f"13 1 1 {65+frame%26}"]
        elif which == "move":
            lines += [f"17 3 {82+frame%10} {25+frame%4}"]
        lines += ["22 0"]
    lines += ["19"]
    return ("\n".join(lines)+"\n").encode()

def suite(count=120):
    return b"".join(workload(path, count) for path in ["sparse","scroll","move"])
