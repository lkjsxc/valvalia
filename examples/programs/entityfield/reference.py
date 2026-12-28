"""Dictionary model. All handles are plain integers."""


class Field:
    def __init__(self):
        self.next = 0
        self.free = []
        self.live = {}

    def allocate(self):
        if self.free:
            key = self.free.pop()
        elif self.next < 256:
            key = self.next
            self.next += 1
        else:
            return None
        self.live[key] = {}
        return key

    def release(self, key):
        if self.live.pop(key, None) is None:
            return False
        if key < 512:
            self.free.append(key + 256)
        return True

    def execute(self, op, a, emit):
        if op == "new":
            key = self.allocate()
            emit("full" if key is None else f"new {key}")
        elif op == "has":
            emit(op, a[0], str(a[0] in self.live).lower())
        elif op == "del":
            emit(op, a[0], str(self.release(a[0])).lower())
        else:
            raise ValueError(op)


def simulate(text):
    field = Field()
    lines = []

    def emit(*args):
        lines.append(" ".join(map(str, args)) + "\n")

    for line in text.splitlines():
        if line.strip():
            op, *args = line.split()
            if op == "reset":
                field = Field()
            else:
                field.execute(op, list(map(int, args)), emit)
    return "".join(lines)
