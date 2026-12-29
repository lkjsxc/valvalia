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


def model(args):
    job, n, copies, section, tray = args
    book = make_book(n, copies, section)
    lines = [f"job {job} plan {n} {copies} {section} {tray} {len(book)}\n"]
    paper = {}
    complete = {}
    events = []
    while len(complete) < len(book):
        selected = [k for k in book if k not in complete][:tray]
        stack = []
        for key in selected:
            serial = len(paper) + 1
            pair = book[key][:2]
            lines.append(f"ok {serial} {numbers(key)} F {numbers(pair)}\n")
            events.append(f"ok {job} {serial} F")
            paper[serial] = (key, pair)
            stack.append(serial)
        for requested in reversed(selected):
            serial = stack.pop()
            key, front = paper[serial]
            pair = book[requested][2:]
            lines.append(f"ok {serial} {numbers(key)} B {numbers(pair)}\n")
            events.append(f"ok {job} {serial} B")
            complete[key] = front + pair
    lines.append(read(complete, n, copies, section))
    return "".join(lines), events


def plans():
    from itertools import product
    data, expected = [], []
    for args in product([4], range(1, 33), (1, 2), range(1, 5), range(1, 5)):
        data.append(f"plan {numbers(args)}\n")
        expected.append(model(args)[0])
    assert len(data) == 1024
    return "".join(data).encode(), "".join(expected).encode()
