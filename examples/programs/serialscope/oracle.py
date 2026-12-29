"""Interval oracle. No decoder state is carried from tick to tick."""
from dataclasses import dataclass

def boolean(value):
    return str(bool(value)).lower()


@dataclass
class Case:
    tx: list
    rx: list
    preset: str = "E4"
    delay: int = 3

    def line(self, cmd):
        def wire(runs):
            return " ".join(f"{length} {v}" for length, v in runs)
        return f"{cmd} 300 700 {self.delay} {self.preset} | {wire(self.tx)} | {wire(self.rx)}\n"


class Sweep:
    def __init__(self, runs):
        self.end = 0
        self.high = []
        self.falls = []
        self.spans = []
        bit, source = True, 0
        for i, (n, level) in enumerate(runs, 1):
            start = self.end
            self.end += n
            if level <= 300 or level >= 700:
                if bit and level <= 300:
                    self.falls.append(start)
                bit, source = level >= 700, i
            self.spans.append((start, self.end, level, i, bit, source))
            if bit:
                self.high.append((start, self.end))

    def levels(self, side):
        rows = []
        for start, _, _, i, bit, force in self.spans:
            rows.append(f"level {side} {i} {start} {boolean(bit)} {force}\n")
            if start in self.falls:
                rows.append(f"fall {side} {start}\n")
        return "".join(rows)


def levels():
    a = [(3, 500), (2, 300), (1, 100), (1, 699), (2, 700), (2, 900), (1, 301), (1, 0)]
    b = [(3, 0), (1, 1023), (2, 0)]
    for c in [Case(a, b), Case([], a), Case([(1, 100)] * 128, [])]:
        yield c.line("levels"), "@1\n" + Sweep(c.tx).levels(1) + Sweep(c.rx).levels(2)
