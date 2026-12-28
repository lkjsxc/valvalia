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

    if stage < 4:
        return
    for name, data, answer in integer_cases():
        yield name, 6, data, answer

    if stage < 5:
        return
    for i, (data, v) in enumerate(control()):
        yield f"control/{i}", 6, data, None if v is None else f"= {v}"

    if stage < 6:
        return
    yield from validation()

    if stage < 7:
        return
    for i, data in enumerate(mem_cases()):
        yield f"memory/{i}", 6, data, None

    if stage < 8:
        return
    for i, data in enumerate(calls()):
        yield f"call/{i}", 6, data, None

    if stage < 9:
        return
    for i, data in enumerate(float_cases()):
        yield f"float/{i}", 6, data, None

    if stage < 10:
        return
    for i, data in enumerate(hosts()):
        yield f"host/{i}", 6, data, None

    if stage < 11:
        return
    for name, data, _ in benchmarks():
        yield name, 6, data, None

    for i, data in enumerate(fused_cases()):
        yield f"fused/{i}", 6, data, None

    if stage < 13:
        return
    for i, data in enumerate(sessions()):
        yield f"session/{i}", 8, data, None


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


def const(n, wide=False):
    return bytes([66 if wide else 65]) + leb(n, True)


def simple(ops, result='i', locals_='', extra=()):
    return wasm([code(ops + b'\x0b', locals_)], [sig('', result)], extra=extra)


def integer_cases():
    for width, ty, cmp0, base in [(32, 'i', 69, 103), (64, 'l', 80, 121)]:
        mask = 2**width - 1
        low = -(2**(width - 1))
        for x, y in [(1, width + 1), (low, -1), (-7, 0), (-1, 3), (-low - 1, -3)]:
            a, b, c = x & mask, y & mask, y % width
            first = const(x, width == 64)
            both = first + const(y, width == 64)
            for i, v in enumerate([not a, a == b, a != b, x < y, a < b, x > y, a > b,
                                   x <= y, a <= b, x >= y, a >= b]):
                ops = (first if i == 0 else both) + bytes([cmp0 + i])
                yield f'cmp{width}/{i}/{x}', simple(ops), f'= {int(v)}'
            q = (abs(x) // abs(y)) * (1 if x*y >= 0 else -1) if y else 0
            values = [width - a.bit_length(), (a & -a).bit_length() - 1 if a else width,
                      a.bit_count(), a+b, a-b, a*b, q, a//(b or 1), x-q*y, a%(b or 1),
                      a&b, a|b, a^b, a<<c, x>>c, a>>c, (a<<c)|(a>>(width-c)),
                      (a>>c)|(a<<(width-c))]
            for i, v in enumerate(values):
                ops = (first if i < 3 else both) + bytes([base + i])
                data = simple(ops, ty)
                answer = f'= {v & mask}'
                if 6 <= i <= 9 and not y:
                    answer = f'! DivideByZero {len(data)-2}'
                if i == 6 and x == low and y == -1:
                    answer = f'! IntegerOverflow {len(data)-2}'
                yield f'int{width}/{base+i}/{x}/{y}', data, answer
    for op, wide, answer in [(167, True, 2**32-1), (172, False, 2**64-1), (173, False, 2**32-1)]:
        yield f'cast/{op}', simple(const(-1, wide) + bytes([op]), 'i' if wide else 'l'), f'= {answer}'


def hx(text):
    return bytes.fromhex(text)


def control():
    for c in (0, 1, 2, -1):
        yield simple(const(c) + hx('04 7f 41 0a 05 41 14 0b')), 10 if c else 20
        yield simple(hx('41 01 41 02') + const(c) + b'\x1b'), 1 if c else 2
        # br_table targets the inner block at zero and the outer by default.
        yield simple(hx('02 7f 02 7f 41 09') + const(c) +
                     hx('0e 01 00 01 0b 41 01 6a 0b')), 9 if c else 10
        yield simple(hx('02 7f 41 06') + const(c) + hx('0d 00 1a 41 07 0b')), 6 if c else 7
    yield simple(hx('02 40 41 0f 0f 0b 41 00')), 15
    yield simple(hx('02 7f 41 09 41 04 0c 00 0b')), 4
    yield simple(hx('41 05 21 00 02 40 03 40 20 00 45 0d 01 20 01 20 00 6a 21 01 '
                    '20 00 41 01 6b 21 00 0c 00 0b 0b 20 01'), locals_='ii'), 15
    yield simple(hx('41 01 22 00 1a 20 00'), locals_='i'), 1
    yield simple(hx('00')), None


def validation():
    valid = ['41 00', '00', '00 6a', '00 1a 41 02', '41 02 0f',
             '02 7f 41 01 0b', '02 40 0c 00 0b 41 02', '03 7f 0c 00 0b',
             '41 00 04 7f 41 02 05 41 01 0b', '41 00 04 40 01 0b 41 00',
             '42 02 a7', '42 00 50', '41 00 ac 50', '41 01 41 02 6a',
             '41 01 41 00 0d 00', '41 01 41 00 0e 00 00', '41 00 0c 00',
             '41 00 41 01 41 00 1b', '00 1b', '41 00 1a 41 02']
    invalid = ['', '42 01', '41 00 41 01', '6a', '41 00 42 00 6a',
               '20 00', '0c 01', '41 01 04 7f 41 02 0b', '05', '02 40',
               '41 00 02 40 1a 0b', '42 00 04 40 0b', '41 00 41 00 42 00 1b',
               '02 40 41 00 0e 01 00 01 0b 41 00', '00 42 00', '00 41 00 41 00',
               '41 00 04 7f 41 02 05 42 01 0b', 'ff', '41 01 0b', '0f']
    assert len(valid) == len(invalid) == 20
    for ok, group in [(True, valid), (False, invalid)]:
        for i, text in enumerate(group):
            yield f'verify/{ok}/{i}', 7, simple(hx(text)), 'valid' if ok else 'reject'


def memory(pages=1, limit=2, segments=()):
    sections = [(5, b'\1\1' + leb(pages) + leb(limit))]
    if segments:
        sections.append((11, vec([b'\0' + const(i) + b'\x0b' + blob(b) for i, b in segments])))
    return sections


def mem_cases():
    for store, loads, ty in [(54, [40], 'i'), (55, [41], 'l'), (58, [44, 45], 'i'),
                             (59, [46, 47], 'i'), (60, [48, 49], 'l'), (61, [50, 51], 'l'),
                             (62, [52, 53], 'l')]:
        for load in loads:
            ops = const(1) + const(-123, ty == 'l') + bytes([store, 0, 2])
            yield simple(ops + const(2) + bytes([load, 0, 1]), ty, extra=memory())
    for ops in [const(65535) + hx('28 00 00'), const(-1) + hx('2d 00 01'),
                const(65533) + const(3) + hx('36 00 00 41 00'), hx('41 01 40 00'),
                hx('41 02 40 00'), hx('41 01 40 00 1a 3f 00'), hx('41 00 28 02 01'),
                hx('41 00 28 03 00')]:
        yield simple(ops, extra=memory(segments=[(1, b'abcd'), (2, b'xx')]))
    yield simple(const(0), extra=memory(segments=[(65535, b'xx')]))
    yield simple(hx('41 00 28 00 00'))
    yield simple(hx('3f 00'), extra=memory(0))


def recursive(n):
    # factorial
    return wasm([code(const(n) + hx('10 01 0b')),
                 code(hx('20 00 45 04 7f 41 01 05 20 00 20 00 41 01 6b 10 01 6c 0b 0b'))],
                [sig(), sig('i')], [0, 1])


def global_section(mutable=True):
    return 6, b'\x01\x7f' + bytes([mutable]) + const(42) + b'\x0b'


def calls():
    yield recursive(6)
    yield recursive(31)
    yield wasm([code(hx('10 00 0b'))])
    yield wasm([code(hx('41 07 41 03 10 01 0b')), code(hx('20 00 20 01 6b 0b'))],
               [sig(), sig('ii')], [0, 1])
    for slot, f, position in [(0, 1, 0), (0, 2, 0), (1, 1, 0), (2, 1, 0), (0, 1, 2)]:
        table = (4, hx('01 70 00 02'))
        elems = (9, hx('01 00') + const(position) + bytes([11, 1, f]))
        yield wasm([code(const(4) + const(slot) + hx('11 01 00 0b')),
                    code(hx('20 00 41 02 6c 0b')), code(hx('41 00 0b'))],
                   [sig(), sig('i'), sig('i')], [0, 2, 0], extra=[table, elems])
    for mutable in [False, True]:
        yield simple(hx('23 00 41 01 6a 24 00 23 00'), extra=[global_section(mutable)])
    for text in ['10 01', '23 00', '41 00 11 00 00']:
        yield simple(hx(text))


def float_cases():
    import struct
    for ty, start, cmp0, nan in [('f', 139, 91, 0xff801234), ('d', 153, 97, 0xfff0000000001234)]:
        def literal(v):
            tag = b'\x43' if ty == 'f' else b'\x44'
            bits = nan.to_bytes(4 if ty == 'f' else 8, 'little')
            return tag + (bits if v is None else struct.pack('<' + ty, v))
        for x, y in [(2.5, -3.0), (-0.0, 0.0), (None, 1.0), (-1.5, None)]:
            for i in range(14):
                yield simple(literal(x) + (literal(y) if i >= 7 else b'') + bytes([start+i]), ty)
            for i in range(6):
                yield simple(literal(x) + literal(y) + bytes([cmp0+i]))
        for to, base in [('i', 168), ('l', 174)]:
            for sign in range(2):
                op = base + (2 if ty == 'd' else 0) + sign
                high = 1 << ((32 if to == 'i' else 64) - 1 + sign)
                for x in [-0.75, -2.5, -high, high, None, float('inf'), 123.75]:
                    yield simple(literal(x) + bytes([op]), to)
        for i in range(4):
            yield simple(const(-1, i >= 2) + bytes([(178 if ty == 'f' else 183) + i]), ty)
        yield simple(literal(None) + bytes([187 if ty == 'f' else 182]), 'd' if ty == 'f' else 'f')
        yield simple(literal(None) + bytes([188 if ty == 'f' else 189]), 'i' if ty == 'f' else 'l')
        yield simple(const(-2, ty == 'd') + bytes([190 if ty == 'f' else 191]), ty)
        a, b = (56, 42) if ty == 'f' else (57, 43)
        yield simple(const(1) + literal(None) + bytes([a, 0, 0]) + const(1) + bytes([b, 0, 0]),
                     ty, extra=memory())


def hosts():
    for name, addr, count, t in [(b'sum', 1, 4, 1), (b'weighted', 1, 6, 1),
                                 (b'sum', 65534, 3, 1), (b'bad', 0, 1, 1),
                                 (b'sum', 0, 1, 0), (b'sum', 3, 0, 1)]:
        ops = const(addr) + const(count) + hx('10 00') if t else const(1)
        yield wasm([code(ops + b'\x0b')], [sig(), sig('ii')], [0], [(b'env', name, t)],
                   memory(segments=[(1, b'Module')]))
    yield wasm([code(hx('41 00 41 03 10 00 41 00 41 09 3a 00 00 41 00 41 03 10 01 6a 0b'))],
               [sig(), sig('ii')], [0], [(b'env', b'sum', 1), (b'env', b'weighted', 1)],
               memory(segments=[(0, b'abc')]))


def benchmarks():
    # Count primes in [2, 32). On each unmarked i, strike i*i, i*i+i, ...
    sieve = hx('''
        41 02 21 00
        02 40 03 40
          20 00 41 20 4f 0d 01
          20 00 2d 00 00 45 04 40
            20 02 41 01 6a 21 02
            20 00 20 00 6c 21 01
            02 40 03 40
              20 01 41 20 4f 0d 01
              20 01 41 01 3a 00 00
              20 01 20 00 6a 21 01
              0c 00
            0b 0b
          0b
          20 00 41 01 6a 21 00
          0c 00
        0b 0b 20 02
    ''')
    # Copy 64 bytes from [64,128) into [0,64) and return the last byte.
    copy = hx('''
        03 40
          20 00 20 00 2d 00 40 3a 00 00
          20 00 41 01 6a 22 00 41 c0 00 49 0d 00
        0b 41 3f 2d 00 00
    ''')
    return [('sieve', simple(sieve, locals_='iii', extra=memory()), 11),
            ('recursive', recursive(12), 479001600),
            ('copy', simple(copy, locals_='i', extra=memory(segments=[(64, bytes(range(64)))])), 63)]


def fused_cases():
    for addr, delta in [(-1, 0), (0, 65536), (65535, 0)]:
        # The first bad address can belong to either load or store.
        yield simple(const(addr) + hx('21 00 20 00 41 00 2d 00') + leb(delta)
                     + hx('3a 00 00 41 01'), locals_='i', extra=memory())
    yield simple(hx('20 00 41 03 6a 22 00 20 00 41 01 6b 6c'), locals_='i')
    yield simple(hx('20 00 41 03 3a 00 00 20 00 2d 00 00'), locals_='i', extra=memory())


def paired(iterations):
    # Each entry reads the initial global and memory, then changes both.
    # Sharing either mutable instance would change the second answer.
    def worker(step):
        ops = const(iterations) + hx('21 00 03 40 20 00 41 01 6b 22 00 0d 00 0b')
        ops += hx('23 00 41 00 2d 00 00 6a') + const(step) + hx('6a 24 00')
        ops += hx('41 00 23 00 3a 00 00 41 00 2d 00 00 0b')
        return code(ops, 'i')
    return wasm([worker(3), worker(11)], extra=[global_section(), *memory(segments=[(0, b'\x05')])],
                exports=[(b'left', 0), (b'right', 1)])


def series(data, *requests):
    def arg(ty, bits):
        return types(ty) + bits.to_bytes(4 if ty in 'if' else 8, 'little')
    return blob(data) + vec([blob(name) + vec([arg(*a) for a in args]) for name, args in requests])


def sessions():
    data = paired(3)
    for a, b in [(b'left', b'right'), (b'right', b'left')]:
        yield series(data, (a, []), (b, []))
    yield series(data, (b'unknown', []))
    yield series(data, (b'left', [('i', 1)]))
    store = wasm([code(hx('20 00 24 00 0b')), code(hx('23 00 0b'))],
                 [sig('i', ''), sig()], [0, 1], extra=[global_section()],
                 exports=[(b'set', 0), (b'get', 1)])
    yield series(store, (b'get', []), (b'set', [('i', 99)]), (b'get', []))
    yield series(store, (b'set', [('f', 99)]))
    for ty in 'ilfd':
        identity = wasm([code(hx('20 00 0b'))], [sig(ty, ty)])
        yield series(identity, (b'run', [(ty, 0xdeadbeef)]))
    imported = wasm([], [sig('ii')], [], [(b'env', b'sum', 0)],
                    memory(segments=[(0, b'abc')]), [(b'check', 0)])
    yield series(imported, (b'check', [('i', 1), ('i', 2)]))
