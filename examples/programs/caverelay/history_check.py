from season_check import FIX, SOURCE, compare, decode, levels, trace

# Equal scores with distinct order acceptance, one expiration, two different
# collapse priorities, a partial sortie and several last-turn victories.
RUNS = [(11, "5226", "0000"), (11, "5226", "1000"), (11, "00000", "00000"),
        (22, "20000", "52226"), (33, "2", "2"), (33, "0", "2"),
        (33, "9000", "5226"), (44, "77", "52"), (55, "5226", "5226")]


def saved(runs):
    catalog, won = levels(), set()
    records, restored, final = [], [], []
    for index, (key, x, y) in enumerate(runs, 1):
        _, needs, initial = catalog[key]
        assert not needs or needs in won
        board, rows = trace(initial, decode(x, y))
        records.append(f"record {index} {key} {x} {y} {board.record()} {rows[-1]}")
        restored += [f"attempt {index} {key}", *rows]
        final.append(board)
        if board.status == 1:
            won.add(key)
    available = "open" + "".join(f" {key}" for key, (_, needs, _) in catalog.items()
                                  if not needs or needs in won)
    content = "\n".join([f"season1 {len(SOURCE)}", SOURCE, *records, available, ""])
    return content, [available] + restored, final


def history(run, root):
    file, pending = root / "campaign", root / "pending"
    compare(run(root, ["begin", "begin", "record 1 22 0 0", "record 2 11 - -"]),
            ["open 11", "E begin 0 exists", "E record 2 locked", "E record 1 sequence"])
    assert file.read_bytes() == saved([])[0].encode()
    commands, expected = [], []
    for i, (key, a, b) in enumerate(RUNS, 1):
        commands.append(f"record {i} {key} {a} {b}")
        content, restored, final = saved(RUNS[:i])
        expected += content.splitlines()[-2:]
    assert [b.status for b in final] == [1, 1, 2, 1, 3, 4, 1, 0, 1]
    compare(run(root, commands), expected)
    assert file.read_bytes() == content.encode()
    assert file.stat().st_mode & 0o777 == 0o600
    pending.write_text(content[:79])
    compare(run(root, ["audit"]), restored)
    pending.unlink()
    pending.mkdir()
    compare(run(root, ["record 10 11 0 0"]), ["E disk 0 cleanup"])
    pending.rmdir()
    assert file.read_bytes() == content.encode()
    for before, after in [("Q 1 4 4", "Q 1 4 8"), ("open 11", "open 66")]:
        changed = content.replace(before, after, 1)
        assert changed != content
        file.write_text(changed)
        compare(run(root, ["audit"]), ["E campaign 0 mismatch"])
    file.write_text(content)
    pack = root / "pack"
    pack.write_text(SOURCE.replace("0020 1000", "3020 1000", 1))
    compare(run(root, ["audit"]), ["E campaign 0 pack"])
    pack.write_text(SOURCE)
    # Preload 31 independently encoded attempts to exercise the final append.
    full = RUNS + [(11, "-", "-")] * (32 - len(RUNS))
    file.write_text(saved(full[:31])[0])
    last = saved(full)[0]
    compare(run(root, ["record 32 11 - -", "record 33 11 - -"]),
            last.splitlines()[-2:] + ["E record 1 number"])
    assert file.read_bytes() == last.encode()
    file.write_text(content)
    file.unlink()
    demo = (FIX / "history.txt").read_text().splitlines()
    cases = RUNS[:4] + [RUNS[6], RUNS[7], (44, "7700", "5226")]
    wanted = ["open 11"]
    for i in range(1, len(cases) + 1):
        if i == 7:
            from plan_check import exhaustive
            wanted.append(exhaustive("plan 44 77 52 2 64 128 ?? ??")[0])
        wanted.extend(saved(cases[:i])[0].splitlines()[-2:])
    compare(run(root, demo), wanted + saved(cases)[1])
    assert file.read_text() == saved(cases)[0]
    file.write_text(content)
    print("history 9 attempts", len(restored), "restored records, 32/33, staging and tamper controls")
