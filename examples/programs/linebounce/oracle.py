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
        return "\n".join(rows) + "\n"
