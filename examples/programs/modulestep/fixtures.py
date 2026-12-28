"""Fixture assembly and supplementary arithmetic expectations."""


def leb(n, signed=False):
    out = bytearray()
    while True:
        b = n & 127
        n >>= 7
        if n == (-1 if signed and b & 64 else 0):
            return bytes(out) + bytes([b])
        out.append(b | 128)


def cases(stage):
    for tag in range(4):
        width = 32 << (tag // 2)
        signed = bool(tag & 1)
        k = (width - 1) // 7
        limit = 1 << (width - signed)
        encodings = [leb(limit - 1, signed), leb(-limit if signed else 0, signed),
                     b'\x80' * (k + 1), leb(limit, signed), b'\x81\x80\x00']
        for i, data in enumerate(encodings):
            for n in range(len(data) + 1):
                yield f"leb{tag}.{i}/{n}", tag, data[:n], None
