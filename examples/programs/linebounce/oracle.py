"""Construct inputs from typed events. Malformed input has hand-written locations."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Trace:
    events: tuple = ()
    width: int = 2
    cores: int = 2
    offsets: tuple = (0, 1)
    names: tuple = ("x", "y")

    def source(self):
        fields = [f"{k}={v}" for k, v in zip(self.names, self.offsets, strict=True)]
        ops = [f"{c}{op}{self.names[f]}" for c, op, f in self.events]
        return " ".join([str(self.width), str(self.cores), *fields, "|", *ops])

    def answer(self, number):
        rows = [f"trace {number} {self.width} {self.cores} {len(self.names)} {len(self.events)}"]
        for i, (k, v) in enumerate(zip(self.names, self.offsets)):
            rows.append(f"field {i} {k} {v} {v // self.width}")
        for i, (c, op, f) in enumerate(self.events):
            rows.append(f"access {i} {c} {op} {f}")
        rows.extend(self.simulate())
        return "\n".join(rows) + "\n"

    def before(self, i, line, core):
        """Reconstruct this residency backwards from the ordered input prefix."""
        touches = []
        for j in range(i - 1, -1, -1):
            c, op, f = self.events[j]
            if self.offsets[f] // self.width == line:
                if c == core:
                    touches.append((j, f))
                elif op == "W":
                    break
        return touches

    def simulate(self):
        rows = []
        for i, (c, op, f) in enumerate(self.events):
            line = self.offsets[f] // self.width
            hit = bool(self.before(i, line, c))
            source = "-"
            later = set()
            for j in range(i - 1, -1, -1):
                writer, action, word = self.events[j]
                if self.offsets[word] // self.width != line:
                    continue
                if action == "W":
                    if writer != c and not later - {writer}:
                        source = str(writer)
                    break
                later.add(writer)
            state = "hit" if hit else "miss"
            rows.append(f"event 0 {i} {line} {state} {source}")
            if op == "W":
                for v in range(self.cores):
                    history = self.before(i, line, v)
                    if v != c and history:
                        last, word = history[0]
                        same = next((j for j, w in history if w == f), "-")
                        kind = "false" if same == "-" else "true"
                        rows.append(f"lost 0 {i} {line} {c} {v} {self.offsets[f]} "
                                    f"{kind} {same} {last} {self.offsets[word]}")
        return rows
