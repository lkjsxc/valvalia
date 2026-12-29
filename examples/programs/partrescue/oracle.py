"""Reference model. Reconstruct a line from the visible records on every call."""


def parity(blocks, width):
    # Count ones independently at each bit position.
    return bytes(sum((sum(b[j] >> k & 1 for b in blocks) % 2) << k
                     for k in range(8)) for j in range(width))


def archive(data, cols, width, losses=()):
    stride = cols * width
    rows = (len(data) + stride - 1) // stride
    padded = data.ljust(rows * stride, b"\0")
    blocks = [padded[i:i+width] for i in range(0, len(padded), width)]
    text = [f"G {rows} {cols} {width} {len(data)}"]
    for i, block in enumerate(blocks):
        word = "?" if i in losses else block.hex()
        text.append(f"D {i//cols} {i%cols} {word}")
    for r in range(rows):
        text.append(f"R {r} {parity(blocks[r*cols:(r+1)*cols], width).hex()}")
    for c in range(cols):
        text.append(f"C {c} {parity(blocks[c::cols], width).hex()}")
    return "\n".join(text) + "\n.\n"


class Model:
    def __init__(self, frame):
        header, *records, _ = frame.splitlines()
        self.rows, self.cols, self.width, self.length = map(int, header.split()[1:5])
        self.cells = {}
        self.checks = {}
        self.round = 0
        self.log = []
        for record in records:
            tag, *indices, value = record.split()
            if tag == "D":
                pos = tuple(map(int, indices))
                self.cells[pos] = None if value == "?" else bytes.fromhex(value)
            else:
                self.checks[tag, int(indices[0])] = bytes.fromhex(value)

    def scan(self):
        self.round += 1
        self.log.append(f"round {self.round}")
        offers, errors = [], []
        for (tag, i), check in sorted(self.checks.items(), key=lambda p: ("RC".index(p[0][0]), p[0][1])):
            coords = [p for p in self.cells if p["RC".index(tag)] == i]
            unknown = [p for p in coords if self.cells[p] is None]
            known = [self.cells[p] for p in coords if self.cells[p] is not None]
            residual = parity([check] + known, self.width)
            if len(unknown) == 1:
                r, c = unknown[0]
                self.log.append(f"offer {tag} {i} {r} {c} {residual.hex()}")
                offers.append(((r, c), residual))
            if not unknown and any(residual):
                errors.append(f"bad {tag} {i}")
        if errors:
            self.log.append(errors[0])
        return offers, errors

    def step(self):
        offers, errors = self.scan()
        if errors:
            return False
        writes = {}
        for pos in sorted({p for p, _ in offers}):
            values = {value for key, value in offers if key == pos}
            r, c = pos
            if len(values) != 1:
                self.log.append(f"conflict {r} {c}")
                return False
            block = values.pop()
            limit = max(0, self.length - (r * self.cols + c) * self.width)
            if any(block[limit:]):
                self.log.append(f"padding {r} {c}")
                return False
            writes[pos] = block
        for (r, c), block in writes.items():
            self.log.append(f"put {r} {c} {block.hex()}")
        self.cells.update(writes)
        return True

    def restore(self, trace=True, options=(), audit=False):
        while True:
            start = len(self.log)
            before = self.cells.copy()
            ok = self.step()
            if audit:
                offers = sum(s.startswith("offer ") for s in self.log[start:])
                count = sum(s.startswith("put ") for s in self.log[start:])
                retired = offers - count if ok else 0
                discarded = 0 if ok else offers
                self.log.insert(len(self.log)-count, f"counts {count} {retired} {discarded}")
            if not trace:
                del self.log[start:len(self.log) - int(not ok)]
            if not ok:
                break
            for (r, c), b in self.cells.items():
                if b is not None:
                    assert all(a[r * self.cols + c] == b[0] for a in options)
            if before == self.cells:
                unknown = sorted(p for p, v in self.cells.items() if v is None)
                if unknown:
                    self.log.append("missing" + "".join(f" {r} {c}" for r, c in unknown))
                else:
                    data = b"".join(self.cells[p] for p in sorted(self.cells))
                    self.log.append("file " + (data[:self.length].hex() or "-"))
                break
        return self.text()

    def text(self):
        return "".join(line + "\n" for line in self.log)


def command(frame, mode):
    return frame.replace("\n", " " + mode + "\n", 1)
