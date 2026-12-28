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
    if stage < 2:
        return
    sample = module((0, b'a'), (1, b'b' * 129), (0, b''), (10, b'c'))
    for i in [*range(17), len(sample) - 1, len(sample)]:
        yield f'split/{i}', 4, sample[:i], None
    for i, data in enumerate([b'x', HEADER[:4] + b'\2', module((2, b''), (1, b'')),
                              module((1, b''), (1, b'')), HEADER + b'\x0c',
                              HEADER + b'\0\0' * 65, HEADER + b'\x01' + b'\xff' * 5]):
        yield f'section-error/{i}', 4, data, None


HEADER = b'\0asm\1\0\0\0'


def blob(b):
    return leb(len(b)) + b


def module(*sections):
    return HEADER + b''.join(bytes([tag]) + blob(b) for tag, b in sections)
