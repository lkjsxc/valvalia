"""Separate live process cuts from a filesystem model with explicitly lost writes."""
from check import OK, STREAM, client, frame, replicated, request, same, status
from cuts import interrupt
from receipts import once_frame
from resume import History, KEYS, ONE, PAIR


def reopen_twice(suite, root, base, initial):
    for attempt in range(2):
        with suite.server(root) as port, client(port) as c:
            before = 3 if attempt else initial
            status(c, base, before)
            for k in KEYS:
                c.get(k, b"1" if before == 3 else b"0")
            c.ask(ONE, *PAIR)
            for k in KEYS:
                c.get(k, b"1")
            status(c, base, 3)


def persistence(suite):
    prefix = frame(1, 1, b"x", b"0") + frame(2, 1, b"y", b"0")
    last = once_frame(3, request(*PAIR), ONE)
    model = History()
    model.rows = dict.fromkeys(KEYS, b"0")
    model.log = [prefix[:len(prefix)//2], prefix[len(prefix)//2:]]
    same(model.pair(), ONE)
    marker = model.image(3, STREAM)
    stable = prefix + last
    for point in ["tail", "rename", "directory"]:
        for side in ["before", "after"]:
            root = replicated(suite)
            phase = side + "-" + point
            with interrupt(suite, root, suite.cut_writer, phase) as port, client(port) as c:
                for key in KEYS:
                    c.ask(OK, b"SET", key, b"0")
                (root / phase).touch()
                if point == "tail":
                    c.send(*PAIR)
                else:
                    c.ask(ONE, *PAIR)
                    c.send(b"CHECKPOINT")
            published = point == "directory" or (point == "rename" and side == "after")
            same((root / "tail").read_bytes(), stable)
            same((root / "snapshot").exists(), published)
            if published:
                same((root / "snapshot").read_bytes(), marker)
            reopen_twice(suite, root, 3 if published else 0, 3)
    suite.passed("20.cuts", "six actual batch sync and publication process cuts, two successive reopens")

    # The model assumes prefix persistence of an unsynced append, atomic
    # rename and truncate, and stable names after successful directory sync.
    # The data file is synced before rename, so a surviving new name can
    # never expose a short image. A lost .next is always ignorable.
    cases = [
        ("before-log-sync", prefix, None, None, 2),
        ("before-log-sync", stable[:-1], None, None, 2),
        ("before-log-sync", stable, None, None, 3),
        ("after-log-sync", stable, None, None, 3),
        ("before-switch", stable, None, marker[:-2], 3),
        ("before-switch", stable, None, marker, 3),
        ("after-switch-old-name", stable, None, None, 3),
        ("after-switch-new-name", stable, marker, None, 3),
        ("before-directory-sync", stable, None, marker, 3),
        ("after-directory-sync", stable, marker, None, 3),
        ("after-truncate", b"", marker, None, 3),
    ]
    for phase, log, image, temp, initial in cases:
        root = replicated(suite)
        for name, data in [("tail", log), ("snapshot", image), (".next", temp)]:
            if data is not None:
                (root / name).write_bytes(data)
        try:
            reopen_twice(suite, root, 3 if image else 0, initial)
            same((root / "tail").read_bytes(), b"" if image else stable)
            if image:
                same((root / "snapshot").read_bytes(), marker)
        except Exception as error:
            raise AssertionError(phase) from error
    suite.passed("20.model", "11 modeled outcomes including independently dropped bytes and names, two restarts each")
