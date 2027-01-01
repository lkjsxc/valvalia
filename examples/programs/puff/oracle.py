"""Call unmodified C puff, then check its accepted streams with Python zlib."""
import ctypes as c
from dataclasses import dataclass
import struct
import zlib

from corpus import digest, require


@dataclass(frozen=True)
class Reply:
    code: int
    consumed: int
    produced: int
    prefix: bytes

    def encode(self):
        return (f"{self.code} {self.consumed} {self.produced} {len(self.prefix)}\n".encode()
                + self.prefix)


@dataclass(frozen=True)
class Call:
    name: str
    raw: bytes
    limit: int | None
    reply: Reply

    def encode(self):
        capacity = 0xffffffff if self.limit is None else self.limit
        return struct.pack("<II", len(self.raw), capacity) + self.raw

    def record(self):
        r = self.reply
        return dict(name=self.name, input=digest(self.raw), size=len(self.raw),
                    limit=self.limit, code=r.code, consumed=r.consumed,
                    produced=r.produced, written=len(r.prefix), output=digest(r.prefix))


def reference(library):
    puff = c.CDLL(str(library)).puff
    puff.argtypes = c.c_void_p, c.POINTER(c.c_ulong), c.c_char_p, c.POINTER(c.c_ulong)
    puff.restype = c.c_int

    def call(raw, limit, fill):
        source, dest = c.c_ulong(len(raw)), c.c_ulong(limit or 0)
        # A non-null pointer distinguishes a zero-size buffer from a scan.
        buf = None
        if limit is not None:
            buf = c.create_string_buffer(limit + 1)
            c.memset(buf, fill, limit + 1)
        code = puff(buf, c.byref(dest), raw, c.byref(source))
        if code > 0:
            require((source.value, dest.value) == (len(raw), limit or 0),
                    "C puff changed a retry length")
        require(source.value <= len(raw), "invalid source length")
        if buf is None:
            return (code, source.value, dest.value), b""
        require(dest.value <= limit and buf.raw[limit] == fill, "invalid destination bound")
        return (code, source.value, dest.value), buf.raw[:limit]

    def invoke(raw, limit):
        lengths, buf = call(raw, limit, 0x55)
        code, _, produced = lengths
        if limit is None:
            return Reply(*lengths, b"")
        written = produced
        if code > 0:
            # C leaves the size argument untouched on a retry. Two different
            # initial fills reveal exactly which bytes the call wrote.
            again, other = call(raw, limit, 0xaa)
            require(lengths == again, "C puff changed its answer between fills")
            written = next((i for i, (a, b) in enumerate(zip(buf, other)) if a != b), limit)
            require(other[written:] == b"\xaa" * (limit - written), "non-prefix C write")
        require(buf[written:] == b"\x55" * (limit - written), "unexpected C tail")
        return Reply(*lengths, buf[:written])

    return invoke


def expected(cases, library):
    invoke = reference(library)
    calls = []
    for case in cases:
        raw = case.raw
        scan = invoke(raw, None)
        if case.code is not None:
            require(scan.code == case.code, f"{case.name}: unexpected C code {scan.code}")
        calls.append(Call(case.name, raw, None, scan))
        decoder = zlib.decompressobj(-15)
        try:
            plain = decoder.decompress(raw)
            valid = decoder.eof
        except zlib.error:
            valid = False
        require(valid == (scan.code == 0), f"{case.name}: zlib and puff disagree")
        if case.plain is not None:
            require(valid and plain == case.plain, f"{case.name}: plaintext mismatch")
        if valid:
            size = len(plain)
            consumed = len(raw) - len(decoder.unused_data)
            require(scan == Reply(0, consumed, size, b""), f"{case.name}: scan mismatch")
            full = invoke(raw, size)
            require(full == Reply(0, consumed, size, plain), f"{case.name}: decode mismatch")
            calls.append(Call(case.name, raw, size, full))
            limits = [size - 1] if size else []
            # The Makefile also uses pufftest -f on zeros.raw. Its two
            # one-byte -f cases already have a half-size limit of zero.
            if case.name == "zeros.raw":
                limits.append(size // 2)
            for limit in limits:
                short = invoke(raw, limit)
                require(short.code == 1, f"{case.name}: output limit ignored")
                require(plain.startswith(short.prefix), f"{case.name}: invalid short output")
                calls.append(Call(case.name, raw, limit, short))
        else:
            # The short window fails after a full 32,767-byte prefix.
            # Truncations report zero on scan and fit within 4 KiB here.
            limit = max(4096, scan.produced)
            failure = invoke(raw, limit)
            require(failure.code == scan.code, f"{case.name}: error hidden by output limit")
            if scan.code < 0:
                require((failure.consumed, failure.produced) == (scan.consumed, scan.produced),
                        f"{case.name}: C changed error lengths")
            calls.append(Call(case.name, raw, limit, failure))
    require({call.reply.code for call in calls} == set(range(-11, 3)),
            "missing puff status")
    return calls
