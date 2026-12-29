"""Generate complete logs, then compare trace, fold and work before showing time."""
import oracle


def workload(tray, jam):
    args = (11, 256, 3, 8, tray)
    todo = list(range(1, 193))
    log, lost = [], set()
    serial = passes = 0
    while todo:
        chosen, todo = todo[:tray], todo[tray:]
        stack = []
        passes += 2
        for key in chosen:
            serial += 1
            stack.append((key, serial))
            log.append(f"ok 11 {serial} F")
        while stack:
            key, number = stack.pop()
            action = "ok"
            if jam and key % 5 == 0 and key not in lost:
                lost.add(key)
                action = "jam"
                todo.append(key)
            log.append(f"{action} 11 {number} B")
        todo.sort()
    line, report = oracle.replay(args, log)
    assert len(lost) == (38 if jam else 0)
    # Two envelopes each way per pass, fixed-width request and reply fields.
    wire_bytes = passes * 4 * 24 + len(log) * (58 + 65 + 59)
    return line, report, [serial, len(lost), passes, wire_bytes]


def check(engine, suite, cmd, run, compare, here, work):
    rust = work / "speed"
    run(["rustc", "--edition=2021", "-O", here / "speed.rs", "-o", rust])
    exe = [*cmd[:2], here / "speed.vva", *cmd[3:], "--grant", "clock"]
    records = []
    for tray, tag in ((4, "small"), (64, "large")):
        if suite != "all" and not suite.startswith("speed-" + tag):
            continue
        for jam in (False, True):
            if "-clean" in suite and jam or "-fifth" in suite and not jam:
                continue
            line, report, counts = workload(tray, jam)
            for policy in ("retain", "rebuild"):
                if suite.endswith(("-retain", "-rebuild")) and not suite.endswith(policy):
                    continue
                pairs = 384 * (1 + (counts[1] if policy == "rebuild" else 0))
                expected = report + "stats " + oracle.numbers([pairs, *counts]) + "\n"
                records.append((tag, jam, policy, policy + " " + line, expected.encode()))
    data = "".join(row[3] for row in records).encode()
    for name, command in (("rust", [rust]), (engine, exe)):
        result = run(command, data)
        for tag, jam, policy, _, expected in records:
            ns, _, result = result.partition(b"\n")
            assert ns.startswith(b"ns ") and int(ns[3:]) > 0
            compare(name + " speed", expected, result[:len(expected)])
            result = result[len(expected):]
            stats = expected.splitlines()[-1].decode()
            print("timing", name, tag, "fifth" if jam else "clean",
                  policy, int(ns[3:]), stats, flush=True)
        assert not result and records
    return len(records)
