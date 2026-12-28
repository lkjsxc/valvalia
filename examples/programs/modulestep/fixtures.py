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


    if stage < 3:
        return
    for i, data in enumerate(tables()):
        yield f"tables/{i}", 5, data, None

HEADER = b'\0asm\1\0\0\0'


def blob(b):
    return leb(len(b)) + b


def module(*sections):
    return HEADER + b''.join(bytes([tag]) + blob(b) for tag, b in sections)


def vec(entries):
    return leb(len(entries)) + b''.join(entries)


def sig(args='', result='i'):
    return b'\x60' + blob(types(args)) + blob(types(result))


def types(text):
    return bytes(127 - 'ilfd'.index(t) for t in text)


def code(ops, locals_=''):
    return blob(vec([b'\1' + types(t) for t in locals_]) + ops)


def wasm(bodies, signatures=None, indices=None, imports=(), extra=(), exports=None):
    entries = [(1, vec(signatures if signatures is not None else [sig()]))]
    if imports:
        entries.append((2, vec([blob(ns) + blob(key) + b'\0' + leb(t)
                                for ns, key, t in imports])))
    if indices is None:
        indices = [0] * len(bodies)
    entries.extend([(3, vec(list(map(leb, indices)))),
                    (7, vec([blob(k) + b'\0' + leb(i) for k, i in
                             (exports if exports is not None else [(b'run', len(imports))])])),
                    (10, vec(bodies)), *extra])
    return module(*sorted(entries))


def tables():
    yield HEADER
    yield wasm([code(b'\x0b', 'fil')], [sig('ilfd', ''), sig('i', 'l')], [1],
               [(b'env', b'read', 0)], exports=[(b'x', 1), (b'y', 0)])
    yield wasm([code(b'\x0b')], exports=[(b'a', 0), (b'a', 0)])
    yield wasm([code(b'')], indices=[7])
    yield wasm([code(b'')], exports=[(b'z', 1)])
    yield wasm([code(b'')], exports=[(b' ', 0)])
    yield wasm([], indices=[0])
    yield wasm([blob(b'\1' + leb(257) + b'\x7f')])
    yield wasm([b'\x04\x00'])
    for payload in [b'\1\x60\1\x7b', b'\1\x60\0\2', b'\1\x40', b'\0\0']:
        yield module((1, payload))
