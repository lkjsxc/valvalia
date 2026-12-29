"""A timeline of segments per (track, channel), independent of playback state."""
from fractions import Fraction


def read(source):
    header, *rows = [line.split() for line in source.splitlines()]
    mode, width, end = header[:3]
    tracks, cues, actions = {}, {}, []
    for kind, *a in rows:
        if kind == "track":
            name, key = a
            tracks[name] = len(name) if key == "length" else 0 if key == "snap" else int(key)
        elif kind == "cue":
            cues[a[1]] = a[0], dict(zip(map(int, a[2::2]), map(int, a[3::2])))
        else:
            actions.append((int(a[0]), kind, *a[1:]))
    return mode, int(width), int(end), tracks, cues, actions


def level(segment, t):
    if not segment:
        return 0
    s, start, target, duration, first, name = segment
    if t >= s + duration:
        return target
    return int(start + Fraction(t - s, duration) * (target - start))


def timeline(tracks, cues, actions):
    by_key = {}
    for t, op, *fields in actions:
        if op == "release":
            by_key.setdefault((fields[0], int(fields[1])), []).append((t, None))
        if op == "go":
            name = fields[0]
            desk, levels = cues[name]
            d = int(fields[1]) if len(fields) > 1 else tracks[desk]
            for ch, value in levels.items():
                line = by_key.setdefault((desk, ch), [])
                old = line[-1][1] if line else None
                line.append((t, (t, level(old, t), value, d, old[4] if old else name, name)))
    return by_key


def at(line, t):
    return next((s for start, s in reversed(line) if start <= t), None)


def expected(source, late=None):
    if "\nreplace " in source:
        clean, prefix, block = revised(source)
        return prefix + expected(clean, block)
    mode, width, end, tracks, cues, actions = read(source)
    lines = timeline(tracks, cues, actions)
    last = {}
    out = []
    ticks = range(end + 1)
    if mode == "jump":
        ticks = [a[0] for a in actions if a[1] == "seek"]
    for t in ticks:
        if mode in ("block", "parallel", "scan", "active"):
            cut, slots, reverse, retry = map(int, source.splitlines()[0].split()[3:])
            if late == t:
                out.append(f"rejected revision {t} {min(end+1, t+cut)}\n")
            if retry and t == (cut if cut <= end else 0):
                for kind in ("missing", "repeated", "range", "identity", "revision", "contents", "messages", "count"):
                    out.append(f"rejected {kind} {t} {min(end+1, t+cut)}\n")
        for ch in range(1, width + 1):
            active = [(desk, seg) for desk in tracks if (seg := at(lines.get((desk, ch), []), t))]
            desk, seg = max(active, key=lambda pair: level(pair[1], t), default=("-", None))
            value = level(seg, t)
            name = seg[-1] if seg else "-"
            manual = next((a[3] if a[1] == "manual" else "-" for a in reversed(actions)
                           if a[0] <= t and a[1] in ("manual", "clear") and int(a[2]) == ch), "-")
            black = next((int(a[2]) for a in reversed(actions) if a[0] <= t and a[1] == "black"), 0)
            final = 0 if black else value if manual == "-" else int(manual)
            row = f"{final} {value} {desk} {name} {manual} {black}"
            if mode in ("play", "jump") or row != last.get(ch):
                out.append(f"F {t} {ch} {row}\n")
                last[ch] = row
        requests = actions if mode != "jump" else [(t, "inspect", i) for i in range(1, width+1)]
        for tick, op, *fields in requests:
            if op != "inspect" or tick != t:
                continue
            ch = int(fields[0])
            out.append(f"I {t} {ch}\n")
            for desk in tracks:
                seg = at(lines.get((desk, ch), []), t)
                if seg:
                    s, a, b, d, first, name = seg
                    out.append(f"C {desk} {level(seg, t)} {a} {b} {s} {d} {first} {name}\n")
    text = "".join(out)
    if mode in ("scan", "active"):
        text += counters(source, text)
    return text


def reconstruct(source, answer):
    rows = {}
    for line in answer.splitlines():
        if line.startswith("F "):
            _, tick, ch, tail = line.split(" ", 3)
            rows[int(tick), ch] = tail
    frame = {}
    if "\nreplace " in source:
        source, _, _ = revised(source)
    header, rest = source.split("\n", 1)
    dense = expected("play " + " ".join(header.split()[1:3]) + "\n" + rest)
    for line in dense.splitlines():
        if line.startswith("F "):
            _, tick, ch, tail = line.split(" ", 3)
            frame[ch] = rows.get((int(tick), ch), frame.get(ch))
            if frame[ch] != tail:
                raise ValueError(f"unreconstructable frame {tick} channel {ch}")


def revised(source):
    lines = source.splitlines()
    _, track, name, *words = lines.pop().split()
    window = not lines[0].startswith("edit ")
    cut = int(lines[0].split()[3]) if window else 3
    late = None
    lines[0] = lines[0].replace("edit", "trace")
    i = next(i for i, row in enumerate(lines) if row.startswith("cue ") and row.split()[2] == name)
    duplicates = [k for k, x in enumerate(words[::2]) if x in words[:2*k:2]]
    if duplicates:
        prefix = f"rejected {len(lines)+1} {4+2*duplicates[0]} duplicate\n"
    elif lines[i].split()[1] != track:
        prefix = f"rejected {len(lines)+1} 2 track\n"
    else:
        lines[i] = " ".join(["cue", track, name, *words])
        uses = [int(r.split()[1]) for r in lines if r.startswith("go ") and r.split()[2] == name]
        bound = min(uses) if uses else int(lines[0].split()[2])+1
        kept = bound // cut
        if window and uses:
            late = kept * cut
        if window and not uses:
            kept = (bound + cut - 1) // cut
        prefix = f"edited {min(uses) if uses else '-'} {kept}\n"
    return "\n".join(lines), prefix, late


def counters(source, answer):
    mode, width, end, tracks, cues, actions = read(source)
    cut, slots, *_ = map(int, source.splitlines()[0].split()[3:])
    history = timeline(tracks, cues, actions)
    evaluated = checkpoints = messages = 0
    for line in history.values():
        for i, (tick, seg) in enumerate(line):
            if not seg:
                if i and line[i-1][1]:
                    messages += 4
                continue
            messages += 14
            start, a, b, d, *_ = seg
            stop = line[i+1][0] if i+1 < len(line) else end
            evaluated += stop-start if mode == "scan" else min(stop-start, d) if a != b else 0
            messages += 5 * sum(level(seg, t) != level(seg, t-1) for t in range(start+1, stop+1))
    for t in range(0, end+1, cut):
        final = min(t + cut - 1, end)
        checkpoints += 3 + 2*width + width*len(tracks)
        checkpoints += 9 * sum(bool(at(line, final)) for line in history.values())
        messages += 8 * slots
    changed = sum(row.startswith("F ") for row in answer.splitlines())
    return f"counts {evaluated} {changed} {checkpoints} {messages}\n"
