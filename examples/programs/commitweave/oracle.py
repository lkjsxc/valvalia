"""Independent byte constructions for the command replay."""
from hashlib import sha1


def sha(data):
    return sha1(data).hexdigest()


def frame(tag, body):
    return tag + len(body).to_bytes(4, "big") + body


def line_script(old, new):
    from functools import lru_cache
    import re

    def split(data):
        return re.findall(rb"[^\n]*\n|[^\n]+$", data)

    x, y = split(old), split(new)

    @lru_cache(None)
    def solve(i, j):
        if i == len(x):
            return [("+", b) for b in y[j:]]
        if j == len(y):
            return [("-", b) for b in x[i:]]
        if x[i] == y[j]:
            return [("=", x[i])] + solve(i + 1, j + 1)
        delete = [("-", x[i])] + solve(i + 1, j)
        insert = [("+", y[j])] + solve(i, j + 1)
        return min(delete, insert, key=lambda ops: sum(k != "=" for k, _ in ops))

    script = solve(0, 0)
    assert b"".join(b for k, b in script if k != "+") == old
    assert b"".join(b for k, b in script if k != "-") == new
    edits = sum(k != "=" for k, _ in script)
    return "".join(k + b.hex() + "\n" for k, b in script) + f"edits {edits} {new.hex()}\n"


def word(n):
    return n.to_bytes(4, "big")


def delta(base, target):
    from itertools import takewhile
    from operator import eq
    from itertools import starmap

    stream = bytearray(word(len(target)))
    i = start = 0
    while i + 10 <= len(target):
        offset = base.find(target[i:i+4], 0, max(0, len(base)-6))
        if offset >= 0:
            common = starmap(eq, zip(base[offset:], target[i:]))
            n = sum(takewhile(bool, common))
            if n >= 10:
                if start < i:
                    stream += frame(b"I", target[start:i])
                stream += b"C" + word(offset) + word(n)
                i += n
                start = i
                continue
        i += 1
    if start < len(target):
        stream += frame(b"I", target[start:])
    return stream


def apply(base, stream):
    from io import BytesIO

    source = BytesIO(stream)
    out = bytearray()

    def take(n):
        at = source.tell()
        data = source.read(n)
        if len(data) != n:
            raise ValueError(f"short {at}")
        return data

    def size():
        return int.from_bytes(take(4), "big")

    total = size()
    if total > 2**24:
        raise ValueError("delta-limit 0")
    while source.tell() < len(stream):
        pos = source.tell()
        op = take(1)
        if op == b"C":
            start, n = size(), size()
            if start + n > len(base):
                raise ValueError(f"outside {pos}")
        elif op == b"I":
            n = size()
        else:
            raise ValueError(f"opcode {pos}")
        if not n:
            raise ValueError(f"empty-op {pos}")
        if n > total - len(out):
            raise ValueError(f"output {pos}")
        out.extend(take(n) if op == b"I" else base[start:start+n])
    if len(out) != total:
        raise ValueError(f"incomplete {len(stream)}")
    return bytes(out)


def make_pack(store):
    keys = sorted(store)
    index = bytearray(b"CWP1" + word(len(keys)))
    data = bytearray()
    depths = []
    blobs = []
    lines = []
    for rank, key in enumerate(keys):
        raw = store[key]
        payload, base, depth = raw, 0xffffffff, 0
        if raw[0:1] == b"B":
            if len(blobs) % 5 and len(raw) > 13:
                prior = blobs[-1]
                stream = delta(store[keys[prior]], raw)
                if len(stream) < len(raw):
                    payload, base, depth = stream, prior, depths[prior] + 1
            blobs.append(rank)
        depths.append(depth)
        pos = 8 + 52 * len(keys) + len(data)
        index += key.encode() + word(pos) + word(len(payload)) + word(base)
        data += payload
        lines.append(f"index {key} {pos} {len(payload)} {depth}\n")
    lines.append(f"pack {len(keys)} {sum(d > 0 for d in depths)} {max(depths, default=0)}\n")
    return bytes(index + data), "".join(lines)


def unpack(data):
    import struct

    magic, count = struct.unpack_from(">4sI", data)
    assert magic == b"CWP1"
    objects = {}
    values = []
    expected = 8 + 52 * count
    for rank in range(count):
        key, pos, n, base = struct.unpack_from(">40sIII", data, 8 + 52 * rank)
        assert pos == expected and n and pos + n <= len(data)
        expected += n
        raw = data[pos:pos+n]
        if base != 0xffffffff:
            assert base < rank
            raw = apply(values[base], raw)
        assert sha(raw) == key.decode()
        values.append(raw)
        objects[key.decode()] = raw
    assert expected == len(data) and len(objects) == count
    return objects


class Model:
    def __init__(self, store):
        self.store = store
        self.paths = {}
        self.last = None
        self.head = "main"
        self.refs = {}
        self.commits = {}

    def put(self, tag, body):
        raw = frame(tag, body)
        key = sha(raw)
        self.store[key] = raw
        return key

    def subtree(self, node):
        rows = []
        for component, value in node.items():
            if isinstance(value, dict):
                key = self.subtree(value)
                rows.append((component + "/", b"T", key))
            else:
                rows.append((component, b"B", value))
        body = b"".join(tag + order.rstrip("/").encode() + b"\0" + key.encode()
                        for order, tag, key in sorted(rows))
        return self.put(b"T", body)

    def tree(self):
        root = {}
        for path, value in self.paths.items():
            *components, name = path.split("/")
            node = root
            for part in components:
                node = node.setdefault(part, {})
            node[name] = value or {}
        self.last = self.subtree(root)
        return self.last

    def history(self, path):
        pending = {self.refs[self.head]}
        visited = set()
        lines = []

        def selected(key):
            if key is None:
                return {}
            return {p: v for p, v in self.commits[key]["paths"].items()
                    if p == path or p.startswith(path + "/")}

        while pending:
            key = pending.pop()
            record = self.commits[key]
            parents = record["parents"]
            visited.add(key)
            pending.update(set(parents) - visited)
            if path and selected(key) == selected(parents[0] if parents else None):
                continue
            lines.append((record["time"], key, record["message"]))
        lines.sort(reverse=True)
        return "".join(f"log {t} {k} {m}\n" for t, k, m in lines) + f"end {len(lines)}\n"

    def diff(self, left, right):
        def leaves(commit):
            return {p if v else p + "/": v for p, v in commit["paths"].items()}

        def children(key):
            if not key:
                return {}
            loaded.add(key)
            data = self.store[key]
            assert data[:1] == b"T"
            result = {}
            at = 5
            while at < len(data):
                end = data.index(0, at)
                if data[at] == ord("T"):
                    result[data[at + 1:end]] = data[end + 1:end + 41].decode()
                at = end + 41
            return result

        a, b = (self.commits[self.refs[k]] for k in (left, right))
        old, new = leaves(a), leaves(b)
        changes = []
        for p in sorted(old.keys() | new.keys()):
            if old.get(p) != new.get(p):
                status = "M" if p in old and p in new else "A" if p in new else "D"
                changes.append(f"{status} {p}\n")
        loaded = set()
        pending = [(a["tree"], b["tree"])]
        while pending:
            x, y = pending.pop()
            if x != y:
                pre, post = children(x), children(y)
                pending.extend((pre.get(k), post.get(k)) for k in pre.keys() | post.keys())
        return "".join(changes) + f"loaded {len(loaded)}\n"

    def command(self, line):
        cmd, _, args = line.partition(" ")
        if cmd == "add":
            path, _, data = args.partition(" ")
            key = self.put(b"B", bytes.fromhex(data))
            self.paths[path] = key
            return f"add {path} {key}\n"
        if cmd == "mkdir":
            self.paths[args] = ""
            return line + "\n"
        if cmd == "rm":
            self.paths = {p: v for p, v in self.paths.items()
                          if p != args and not p.startswith(args + "/")}
            return line + "\n"
        if cmd == "tree":
            return f"tree {self.tree()}\n"
        if cmd == "walk":
            assert args == self.last
            return "".join(f"file {p} {v}\n" if v else f"dir {p}\n"
                           for p, v in sorted(self.paths.items()))
        if cmd == "branch":
            key = self.refs[self.head]
            self.refs[args] = key
            return f"branch {args} {key}\n"
        if cmd == "checkout":
            key = self.refs[args]
            self.head = args
            root, self.paths = self.commits[key]["tree"], self.commits[key]["paths"].copy()
            return f"checkout {args} {key} {root}\n"
        if cmd == "commit":
            when, other, message = args.split(" ", 2)
            parents = [self.refs[self.head]] if self.head in self.refs else []
            if other != "-":
                parents.append(self.refs[other])
            tree = self.tree()
            body = (tree.encode() + int(when).to_bytes(8, "big") + bytes([len(parents)])
                    + "".join(parents).encode() + message.encode())
            key = self.put(b"C", body)
            self.commits[key] = dict(tree=tree, paths=self.paths.copy(), time=int(when),
                                     parents=parents, message=message)
            self.refs[self.head] = key
            return f"commit {self.head} {key} {tree}\n"
        if cmd == "refs":
            return f"head {self.head}\n" + "".join(
                f"ref {k} {v}\n" for k, v in sorted(self.refs.items()))
        if cmd == "log":
            return self.history(args)
        if cmd == "diff":
            return self.diff(*args.split())
        if cmd == "lines":
            return line_script(*(self.store[self.paths[p]][5:] for p in args.split()))
        if cmd == "delta":
            base, target = (self.store[self.paths[p]][5:] for p in args.split())
            stream = delta(base, target)
            assert apply(base, stream) == target
            return f"delta {stream.hex()} {target.hex()}\n"
        if cmd == "apply":
            path, data = args.split()
            base = self.store[self.paths[path]][5:]
            try:
                return f"apply {apply(base, bytes.fromhex(data)).hex()}\n"
            except ValueError as error:
                return f"error {error}\n"
        if cmd == "pack":
            self.packed = self.store.copy()
            self.pack_bytes, trace = make_pack(self.packed)
            assert unpack(self.pack_bytes) == self.packed
            return trace
        if cmd == "get":
            return f"get {args} {self.store[args].hex()}\n"
        raise ValueError(line)

    def fixture(self, path):
        commands, expected = [], []
        for line in path.read_text().splitlines():
            if line == "walk @":
                line = f"walk {self.last}"
            if line.startswith("get @"):
                line = "get " + self.paths[line[5:]]
            commands.append(line + "\n")
            expected.append(self.command(line))
        return "".join(commands).encode(), "".join(expected).encode()
