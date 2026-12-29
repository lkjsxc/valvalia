"""Physical model, independent of valvalia's sheet arithmetic."""


def parts(pages, copies, limit):
    for copy in range(1, copies + 1):
        for section, first in enumerate(range(1, pages + 1, 4 * limit), 1):
            yield copy, section, list(range(first, min(first + limit * 4, pages + 1)))


def boundaries():
    data, expected = [], []
    for n in (1, 4, 5, 8, 9):
        for tray in (1, 3):
            data.append(f"sections 1 {n} 2 2 {tray}\n")
            index = 0
            for c, s, pages in parts(n, 2, 2):
                blanks = -len(pages) % 4
                size = (len(pages) + blanks) // 4
                expected.append(f"section {c} {s} {pages[0]} {len(pages)} {size} {blanks}\n")
                for depth in range(1, size + 1):
                    expected.append(f"key {index} {c} {s} {depth}\n")
                    index += 1
    return "".join(data).encode(), "".join(expected).encode()


def make_book(n, copies, limit):
    book = {}
    for c, s, pages in parts(n, copies, limit):
        leaves = [[0] * 4 for _ in range((len(pages) + 3) // 4)]
        source = iter(pages)
        for leaf in leaves:
            leaf[1] = next(source, 0)
            leaf[2] = next(source, 0)
        for leaf in reversed(leaves):
            leaf[3] = next(source, 0)
            leaf[0] = next(source, 0)
        for i, leaf in enumerate(leaves, 1):
            book[c, s, i] = leaf
    return book


def numbers(values):
    return " ".join(map(str, values))


def read(book, n, copies, limit):
    out = []
    for c, s, pages in parts(n, copies, limit):
        if s == 1:
            out.append(f"read {c}")
        leaves = [book[c, s, i+1] for i in range((len(pages)+3)//4)]
        for sheet in leaves:
            out.append(f" {sheet[1]} {sheet[2]}")
        for sheet in reversed(leaves):
            out.append(f" {sheet[3]} {sheet[0]}")
        if pages[-1] == n:
            out.append("\n")
    assert "".join(out) == "".join(
        f"read {c} " + numbers([*range(1, n+1)] + [0] * (-n % 4)) + "\n"
        for c in range(1, copies+1))
    return "".join(out) + "fold ok\n"


def folds():
    data, expected = [], []
    for n in (1, 4, 5, 8, 9, 17):
        data.append(f"proof 3 {n} 2 2 1\n")
        book = make_book(n, 2, 2)
        for key, sheet in book.items():
            expected.append(f"sheet {numbers(key)} {numbers(sheet)}\n")
        expected.append(read(book, n, 2, 2))
    for sheets, result in [
        ("0 1 2 3", "read 1 1 2 3 0\nfold ok"),
        ("3 1 2 0", "read 1 1 2 0 3\nreject fold"),
        ("", "reject sheets 0 1"),
        ("0 1 2 3 0 0 0 0", "reject sheets 2 1"),
    ]:
        data.append(f"inspect 3 3 1 1 1 {sheets}\n")
        expected.append(result + "\n")
    return "".join(data).encode(), "".join(expected).encode()


def model(args, log=None):
    job, n, copies, section, tray = args
    book = make_book(n, copies, section)
    mode = "plan" if log is None else "replay"
    lines = [f"job {job} {mode} {n} {copies} {section} {tray} {len(book)}\n"]
    paper = {}
    complete = {}
    events = []
    accepted = set()
    attempts = dict.fromkeys(book, 0)
    cancel = bool(log and log[-1] == "cancel")
    source = iter(enumerate(log[:-1] if cancel else log or [], 1))

    def report(stopped=False):
        fed = len(paper)
        done = len(complete)
        spoiled = sum(e.startswith("jam ") for e in events)
        pending = fed - done - spoiled
        if stopped and cancel:
            lines.append("canceled\n")
            spoiled += pending
            pending = 0
            for k in book:
                if k not in complete:
                    lines.append(f"unfinished {numbers(k)} {attempts[k]}\n")
        lines.append(f"paper {fed} {pending} {done} {spoiled}\n")


    def ack(serial, key, side, pair):
        rest = f"{serial} {numbers(key)} {side} {numbers(pair)}\n"
        action = "ok"
        if log is not None:
            for i, event in source:
                action, origin, number, face = event.split()
                identity = (int(number), face)
                if int(origin) != job:
                    reason = "job"
                elif identity in accepted:
                    reason = "duplicate"
                elif int(number) != serial:
                    reason = "serial"
                elif face != side:
                    reason = "side"
                else:
                    break
                lines.append(f"refuse {i} {reason}\n")
            else:
                if serial and not cancel:
                    lines.append("next " + rest)
                return False
        lines.append(action + " " + rest)
        accepted.add((serial, side))
        events.append(f"{action} {job} {serial} {side}")
        return action

    while len(complete) < len(book):
        selected = [k for k in book if k not in complete][:tray]
        stack = []
        survived = []
        for key in selected:
            serial = len(paper) + 1
            pair = book[key][:2]
            outcome = ack(serial, key, "F", pair)
            if not outcome:
                report(True)
                return "".join(lines), events
            paper[serial] = (key, pair)
            attempts[key] += 1
            if outcome == "ok":
                stack.append(serial)
                survived.append(key)
        for requested in reversed(survived):
            serial = stack.pop()
            key, front = paper[serial]
            pair = book[requested][2:]
            outcome = ack(serial, key, "B", pair)
            if not outcome:
                report(True)
                return "".join(lines), events
            if outcome == "ok":
                complete[key] = front + pair
        if any(attempts[k] == 3 and k not in complete for k in book):
            lines.append("exhausted\n")
            for k in book:
                if k not in complete:
                    lines.append(f"unfinished {numbers(k)} {attempts[k]}\n")
            report()
            return "".join(lines), events
    if log is not None:
        ack(0, (), "F", ())
        lines.append("complete\n")
    report()
    lines.append(read(complete, n, copies, section))
    return "".join(lines), events


def replay(args, log):
    return (" ".join(["replay", numbers(args), *log]) + "\n", model(args, log)[0])


def prefixes():
    lines = []
    for args in [(5, 8, 1, 2, 2), (5, 9, 2, 2, 4)]:
        _, log = model(args)
        for i in range(len(log) + 1):
            lines.append(replay(args, log[:i]))
        for bad in ("ok 6 1 F", "ok 5 1 F", "ok 5 90 B", "ok 5 2 B"):
            lines.append(replay(args, [log[0], bad, *log[1:]]))
        lines.append(replay(args, [*log, log[-1]]))
    return batch(lines)


def batch(pairs):
    return tuple("".join(items).encode() for items in zip(*pairs))


def plans(copies=(1, 2), pages=range(1, 33)):
    from itertools import product
    data, expected = [], []
    for args in product([4], pages, copies, range(1, 5), range(1, 5)):
        data.append(f"plan {numbers(args)}\n")
        expected.append(model(args)[0])
    assert len(data) == 16 * len(pages) * len(copies)
    return "".join(data).encode(), "".join(expected).encode()


def generate(args, failures):
    log = []
    while True:
        result, accepted = model(args, log)
        last = next((line for line in result.splitlines() if line.startswith("next ")), None)
        if last is None:
            return log
        _, serial, c, s, d, face, *_ = last.split()
        action = "jam" if len(accepted) in failures else "ok"
        log.append(f"{action} {args[0]} {serial} {face}")


def jams():
    pairs = []
    for args in [(6, 1, 1, 2, 1), (6, 8, 1, 2, 2), (6, 9, 2, 2, 4)]:
        for i in range(len(model(args)[1])):
            pairs.append(replay(args, generate(args, {i})))
    args = (6, 13, 1, 2, 3)
    for failures in ({0, 1, 2}, {0, 3}, {3, 4}, {0, 5, 8}):
        pairs.append(replay(args, generate(args, failures)))
    args = (6, 8, 1, 2, 2)
    for failures in ({0, 1, 2, 3, 4}, {2, 3, 6, 7, 10}):
        pairs.append(replay(args, generate(args, failures)))
    log = generate(args, {2})
    pairs.append(replay(args, log[:5] + ["ok 6 2 B"] + log[5:]))
    return batch(pairs)


def cancels():
    cases = []
    for args in [(7, 1, 1, 2, 1), (7, 8, 1, 2, 2), (7, 9, 2, 2, 3)]:
        for failures in (set(), {0}, {args[-1]}):
            log = generate(args, failures)
            for i in range(len(log) + 1):
                cases.append(replay(args, log[:i] + ["cancel"]))
    return batch(cases)


def workers():
    cases = []
    for count in range(1, 5):
        for args in [(9, 3, 1, 2, 1), (9, 17, 2, 2, 4)]:
            log = generate(args, {1, 4})
            for records in (log, log[:2], log[:4] + ["cancel"]):
                line, result = replay(args, records)
                cases.append((f"serial {count} " + line, result))
    return batch(cases)


def deliveries():
    cases = []
    args = (10, 13, 2, 2, 4)
    for fault in ("missing", "duplicate", "job", "key", "side", "request", "worker",
                  "position", "stale"):
        log = generate(args, {4} if fault == "stale" else set())
        line, answer = replay(args, log)
        lines = answer.splitlines(keepends=True)
        for i, row in enumerate(lines):
            if " B " in row and (fault != "stale" or int(row.split()[1]) > 4):
                reason = "serial" if fault == "stale" else fault
                lines.insert(i, f"refuse batch {reason}\n")
                break
        else:
            raise AssertionError("no target back")
        cases.append((f"serial 3 inject {fault} " + line, "".join(lines)))
    return batch(cases)
