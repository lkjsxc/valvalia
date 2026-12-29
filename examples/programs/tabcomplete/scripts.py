"""Generate traces from the accepted prefix lengths of independent flat lists."""


def serial(api, sources, line, pos, steps):
    data = api.frame("S", line.raw, pos, sources) + api.n(len(steps))
    number = 1
    text = "request 1\n"
    versions = [1] * len(sources)
    sent = [0] * len(sources)
    seen = [0] * len(sources)
    passes = [0] * len(sources)
    retired = [False] * len(sources)
    for action, budget in steps:
        assert action == "p"
        data += action + api.n(budget)
        for i, (key, tag, rows) in enumerate(sources):
            if retired[i]:
                continue
            lo = sent[i]
            hi = min(len(rows), lo + budget)
            sent[i] = seen[i] = hi
            retired[i] = hi == len(rows)
            passes[i] += 1
            count = sum(bool(api.winners(line, pos, [(key, tag, [row])])) for row in rows[lo:hi])
            text += (f"page {number} {key} {versions[i]} {passes[i]} {lo} {hi} "
                     f"{int(retired[i])} {count}\n")
        visible = []
        for i, (key, tag, rows) in enumerate(sources):
            text += f"slot {key} {sent[i]} {seen[i]} {passes[i]} {int(retired[i])}\n"
            visible.append((key, tag, rows[:seen[i]]))
        hits = api.winners(line, pos, visible)
        text += api.report(line, pos, hits).replace("matches", "partial", 1)
    return data, text


def rounds(api):
    names = ["ab", "a", "b", "ab"]
    for cut in range(len(names) + 1):
        sources = [(7, "first", api.commands(*names[:cut])),
                   (3, "second", api.commands(*names[cut:]))]
        yield serial(api, sources, api.plain("a"), 1, [("p", n) for n in (0, 1, 2, 1, 1)])
    line = api.Line().word(("q", "go")).spaces(1).word(("p", "a"), ("q", "b"))
    yield serial(api, api.SOURCES, line, 6, [("p", n) for n in (2, 2, 3, 1)])
