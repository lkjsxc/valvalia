"""Read disposable unit review evidence for this experiment only.

The compiler owns authentication. No key access, store writes or admission
decisions here. Decode the subset of VVAIRB10 used by these closed programs.
"""
from dataclasses import dataclass
from hashlib import sha256
from json import dumps as quote


def digest(data):
    return sha256(data).hexdigest()


def need(value, reason):
    if not value:
        raise ValueError(reason)


class Reader:
    def __init__(self, data):
        self.data, self.at = data, 0

    def take(self, n):
        start = self.at
        self.at += n
        need(self.at <= len(self.data), "short record")
        return self.data[start:self.at]

    def done(self):
        need(self.at == len(self.data), "trailing record data")

    def word(self):
        return int.from_bytes(self.take(8), "little")

    def blob(self):
        return self.take(self.word())

    def text(self):
        return self.blob().decode("ascii")

    def many(self, read):
        return tuple(read() for _ in range(self.word()))


@dataclass
class Function:
    name: str
    arity: int
    result: int
    locals: tuple
    authority: tuple | None
    code: list
    sites: list


def words(*values):
    return " ".join(map(str, values))


class Program(Reader):
    def word(self):
        value, shift = 0, 0
        while True:
            byte = self.take(1)[0]
            value |= (byte & 127) << shift
            if byte < 128:
                return value
            shift += 7

    def __init__(self, data):
        super().__init__(data)
        need(self.take(8) == b"VVAIRB10", "IR version")
        self.lines = ["valvalia-ir 1"]
        for path in self.many(self.text):
            self.lines.append("source " + quote(path))
        self.types, self.members, self.hidden = [], {}, []
        for slot in range(self.word()):
            name, tag = self.text(), self.word()
            if tag == 50:
                self.members[slot] = self.many(self.word)
                tag = self.word()
            self.read_type(name, tag)
            if slot in self.members:
                self.lines.append(words("seal-members", slot, *self.members[slot]))
        self.functions = self.many(self.function)
        self.drops = self.many(lambda: (self.word(), self.word()))
        for ty, fn in self.drops:
            self.lines.append(words("destructor", ty, fn))
        need(self.word() == 0, "dynamic witness")
        self.done()
        self.ir = "\n".join(self.lines) + "\n"

    def read_type(self, name, tag):
        primitive = {0: "unit", 1: "bool", 2: "char", 4: "f64", 12: "str", 14: "stdout", 42: "f32"}
        extra = []
        if tag in primitive:
            kind = (primitive[tag],)
        elif tag == 3:
            kind = ("int", self.take(1)[0], ("unsigned", "signed")[self.word()])
        elif tag in (5, 48):
            copy = ("move", "copy")[self.word()]
            fields = []
            for _ in range(self.word()):
                start = self.at
                field = self.text()
                if tag == 48:
                    self.hidden.append((start, self.at))
                fields.extend((quote(field), self.word()))
            kind = ("struct sealed" if tag == 48 else "struct", copy, *fields)
        elif tag == 6:
            kind = ("enum", ("move", "copy")[self.word()])
            for _ in range(self.word()):
                variant = quote(self.text())
                fields = self.many(lambda: words(quote(self.text()), self.word()))
                extra.append(words("variant", variant, *fields))
            extra.append("endtype")
        elif tag in (7, 8):
            inner = self.word()
            kind = ("ref" if tag == 7 else "slice", ("shared", "mut")[self.word()], inner)
        elif tag == 9:
            kind = ("array", self.word(), self.word())
        else:
            raise ValueError(f"type tag {tag}")
        self.types.append((name, kind, tuple(extra)))
        self.lines.append(words("type", quote(name), *kind))
        self.lines.extend(extra)

    def place(self):
        parts = [self.word()]
        for _ in range(self.word()):
            tag = self.word()
            parts.append(("deref", "field", "variant")[tag])
            parts.extend(self.word() for _ in range(tag))
        return parts

    def instruction(self):
        op, w = self.word(), self.word
        if op == 0:
            return "text", w(), quote(self.blob().hex())
        if op == 1:
            return "int", w(), super().word()
        if op == 3:
            return "unit", w()
        if op in (4, 5, 6):
            dst, place = w(), self.place()
            mode = ("copy", "move") if op == 4 else ("shared", "mut")
            return ("read", "borrow", "slice-borrow")[op-4], dst, mode[w()], *place
        if op in (8, 15):
            return "array" if op == 8 else "struct", w(), *self.many(w)
        if op == 9:
            place = self.place()
            return "assign", w(), *place
        if op == 10:
            return "drop", *self.place()
        if op == 13:
            return "binary", w(), quote(self.text()), w(), w()
        if op in (14, 16):
            return "call" if op == 14 else "variant", w(), w(), *self.many(w)
        if op == 18:
            dst, place = w(), self.place()
            return "tag-test-place", dst, w(), *place
        if op == 19:
            return "intrinsic", w(), quote(self.text()), *self.many(w)
        if op == 20:
            return "if", w()
        if op in (21, 22):
            return ("else" if op == 21 else "end",)
        if op == 28:
            return "return", w()
        if op == 29:
            return "trap", quote(self.text())
        raise ValueError(f"instruction tag {op}")

    def function(self):
        file, name, n, result = self.word(), self.text(), self.word(), self.word()
        self.lines.append(words("fn", quote(name), n, result, "file", file))
        need(self.word() == self.word() == 0, "view result or test")
        authority = None
        if self.word():
            site = f"@{self.word()}/{self.word()}:{self.word()}"
            authority = self.many(self.text)
            self.lines.append(words("authority", site, *map(quote, authority)))
        need(self.word() == self.word() == 0, "guard")
        locals_ = self.many(lambda: (self.text(), self.word(), self.word()))
        for label, ty, mutable in locals_:
            self.lines.append(words("local", quote(label), ty, ("let", "mut")[mutable]))
        code, sites = [], []
        for _ in range(self.word()):
            src = f"{self.word()}/" if self.word() else ""
            sites.append(f"@{src}{self.word()}:{self.word()}")
            code.append(self.instruction())
            self.lines.append(words(sites[-1], *code[-1]))
        self.lines.append("endfn")
        return Function(name, n, result, locals_, authority, code, sites)


def payload(path):
    r = Reader(path.read_bytes())
    need(r.take(18) == b"valvalia-store-v2\n", "store envelope")
    size = r.word()
    r.take(64)  # Only the compiler authenticates the envelope.
    data = r.take(size)
    r.done()
    return data


class Unit:
    def __init__(self, path):
        raw = payload(path)
        r = Reader(raw)
        need(r.take(8) == b"VVAUNIT7" and r.text() == "linux-x86_64-valvalia-layout-1", "unit ABI")
        self.name = r.text()
        start = r.at
        self.input, self.body, self.admission, self.native = (r.text() for _ in range(4))
        header = r.blob()
        self.header = Program(header)
        after_header = r.at
        self.seals = {}
        for ty, kind, _ in self.header.types:
            if kind[0] == "struct sealed":
                name, slot = r.text(), r.word()
                need((r.text(), r.word(), r.word()) == ("", 0, 1), "seal form")
                self.seals[ty] = (name, slot, r.many(r.text))
        exports = r.many(lambda: (r.word(), r.text(), r.text(), r.text()))
        need(exports == tuple((1, self.name, "", f.name) for f in self.header.functions),
             "nonlocal export")
        before_dependencies = r.at
        self.dependencies = r.many(lambda: (r.text(), r.text()))
        after_dependencies = r.at
        self.layouts = r.many(lambda: (r.word(), r.word(), r.word(), r.word(), r.word(),
                                       r.many(r.word), r.many(lambda: r.many(r.word))))
        self.effects = r.many(lambda: r.many(r.text))
        for _ in self.effects:
            need(r.word() == 0, "mutation summary")
        need(r.word() == 0, "package")
        r.done()

        # Link identity omits provenance, dependencies and sealed field names.
        for a, b in reversed(self.header.hidden):
            header = header[:a] + b"\0" + header[b:]
        self.identity = digest(raw[:start] + bytes(16) + len(header).to_bytes(8, "little") + header
                               + raw[after_header:before_dependencies] + bytes(8) + raw[after_dependencies:])
        suffix = path.name.removeprefix("valvalia-unit-interface-7-")
        link = Reader(payload(path.with_name("unit-review-bodies-4-" + suffix)))
        body = Reader(link.blob())
        need((body.text(), body.text()) == (self.identity, self.body), "interface/body identity")
        count, self.meaning = body.word(), body.text()
        need(body.word() == 1, "missing origins")
        self.roles = body.many(lambda: (body.word(), body.many(body.text)))
        self.origins, self.type_names, self.display = (body.many(body.text) for _ in range(3))
        data = body.blob()
        body.done()
        need(digest(data) == self.body, "IR identity")
        self.program = Program(data)
        self.imports = {}
        for i, (local, _) in enumerate(self.roles):
            if not local:
                self.imports[i] = (link.text(), link.text(), link.text())
        link.done()
        need(len(self.roles) == len(self.program.functions) == len(self.origins)
             == count + len(self.imports), "function inventory")
