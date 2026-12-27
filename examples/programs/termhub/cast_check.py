from decimal import Decimal
import json
import struct

from check import HERE, compile_ir, program, record


def encode(events):
    return b''.join(struct.pack('<II', ms, len(text)) + text for ms, text in events)


def recording(engine):
    with program(engine, compile_ir(HERE/'main.vva', 'hub')) as (c, _):
        events = [(0, b'\x1b['), (1, b'31m"\\'), (90, '界🙂'.encode()),
                  (90, bytes(range(32))), (1203, b'\x1b'), (0xffffffff, b'[0m\n')]
        request = record('cast 24 132', encode(events))
        for byte in request:
            c.channel.sendall(bytes([byte]))
        head, body = c.get()
        assert c.get() == 'done'
        assert head == 'cast 6' and body[-1:] == b'\n'
        lines = [json.loads(line, parse_float=Decimal) for line in body[:-1].split(b'\n')]
        assert lines[0] == {'version': 2, 'width': 132, 'height': 24}
        assert lines[1:] == [[Decimal(ms)/1000, 'o', data.decode()] for ms, data in events]
        assert ''.join(line[2] for line in lines[1:]).encode() == b''.join(data for _, data in events)
        [(head, value)] = c.run('cast 1 65535')
        assert head == 'cast 0' and json.loads(value) == {'version': 2, 'width': 65535, 'height': 1}
        for bad in (b'\xff', b'\xc0\x80', b'\xe7\x95', b'\xed\xa0\x80'):
            c.expect('cast 1 1', ['invalid utf8 19'], encode([(0, b'ok'), (1, b'x'+bad)]))
        for data in (b'\0', encode([(2, b'a'), (1, b'b')]), encode([(0, b'xx')])[:-1]):
            c.expect('cast 1 1', ['reject'], data)
        c.expect('cast 0 80', ['syntax Dimension 5'])
    print('asciicast header and 6 output events, split escapes, all C0, 4 UTF-8 refusals', flush=True)
