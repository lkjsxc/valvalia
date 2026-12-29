"""Construct inputs from typed events. Malformed input has hand-written locations."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Trace:
    events: tuple = ()
    width: int = 2
    cores: int = 2
    offsets: tuple = (0, 1)
    names: tuple = ("x", "y")
    plan: tuple = ()
    cut: int | None = None

    def source(self):
        fields = [f"{k}={v}" for k, v in zip(self.names, self.offsets, strict=True)]
        ops = [f"{c}{op}{self.names[f]}" for c, op, f in self.events]
        if self.cut is not None:
            ops.insert(0, f"~{self.cut}")
        if self.plan:
            ops.insert(0, "@" + ",".join(map(str, self.plan)))
        return " ".join([str(self.width), str(self.cores), *fields, "|", *ops])

    def answer(self, number):
        rows = [f"trace {number} {self.width} {self.cores} {len(self.names)} {len(self.events)}"]
        for i, (k, v) in enumerate(zip(self.names, self.offsets)):
            rows.append(f"field {i} {k} {v} {v // self.width}")
        for i, (c, op, f) in enumerate(self.events):
            rows.append(f"access {i} {c} {op} {f}")
        given = self.simulate(0, rows)
        padded = self.simulate(1, rows)
        changed = [i for i, (a,b) in enumerate(zip(given, padded, strict=True)) if a != b]
        first = changed[0] if changed else "-"
        rows.append(f"changes {len(changed)} {first}")
        rows.extend(f"changed {i}" for i in changed)
        return "\n".join(rows) + "\n"

    def simulate(self, layout, rows):
        lines = [f if layout else self.offsets[f] // self.width for _, _, f in self.events]
        cores = [[0] * 5 for _ in range(self.cores)]
        fields = [[0] * 5 for _ in self.names]
        pairs = {(a, b): [0] * 3 for a in range(self.cores)
                 for b in range(self.cores) if a != b}
        outcomes = []
        for i, (c, op, f) in enumerate(self.events):
            line = lines[i]
            prefix = [j for j in reversed(range(i)) if lines[j] == line]

            def before(core):
                """Latest touches back to the most recent foreign write."""
                history = []
                for j in prefix:
                    other, action, field = self.events[j]
                    if other == core:
                        history.append((j, field))
                    elif action == "W":
                        break
                return history

            hit = bool(before(c))
            source = "-"
            later = set()
            for j in prefix:
                writer, action, _ = self.events[j]
                if action == "W":
                    if writer != c and not later - {writer}:
                        source = writer
                        pairs[writer, c][0] += 1
                    break
                later.add(writer)
            state = "hit" if hit else "miss"
            rows.append(f"event {layout} {i} {line} {state} {source}")
            if not hit:
                previous = next((j for j in prefix if self.events[j][0] == c), None)
                loss = "first"
                if previous is not None:
                    loss = next(j for j in reversed(prefix) if j > previous and self.events[j][1] == "W")
                rows.append(f"fill {layout} {i} {loss}")
            victims = []
            if op == "W":
                for v in range(self.cores):
                    history = before(v)
                    if v != c and history:
                        last, word = history[0]
                        same = next((j for j, w in history if w == f), "-")
                        kind = "false" if same == "-" else "true"
                        victims.append((v, kind, same, last, word))
                        pairs[c, v][1 if kind == "true" else 2] += 1
                        rows.append(f"lost {layout} {i} {line} {c} {v} {self.offsets[f]} "
                                    f"{kind} {same} {last} {self.offsets[word]}")
            for counts in (cores[c], fields[f]):
                counts[0 if hit else 1] += 1
                counts[2] += source != "-"
                for _, kind, *_ in victims:
                    counts[3 if kind == "true" else 4] += 1
            outcomes.append((hit, source, victims))
        from itertools import groupby
        for start, (hit, _, _) in enumerate(outcomes):
            if hit:
                continue
            core = self.events[start][0]
            line = lines[start]
            end = next((j for j in range(start + 1, len(lines)) if lines[j] == line
                        and self.events[j][0] != core and self.events[j][1] == "W"), None)
            log = [j for j in range(start, end or len(lines))
                   if lines[j] == line and self.events[j][0] == core]
            rows.append(f"retire {layout} {start} {core} {line} {end or '-'} {log[-1]} {len(log)}")
            for word, group in groupby(log, lambda j: self.events[j][2]):
                run = list(group)
                rows.append(f"run {layout} {start} {word} {run[0]} {run[-1]} {len(run)}")
        for key, group in (("core", cores), ("word", fields)):
            for i, items in enumerate(group):
                rows.append(f"{key} {layout} {i} " + " ".join(map(str, items)))
        for a in range(self.cores):
            for b in range(a + 1, self.cores):
                for v, w in ((a, b), (b, a)):
                    rows.append(f"pair {layout} {v} {w} " + " ".join(map(str, pairs[v, w])))
        return outcomes
