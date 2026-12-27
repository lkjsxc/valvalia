"""Byte cursors are held by the client, member IDs and extents by the store."""
from pathlib import Path
import struct
import tempfile

from check import HERE, TARGET, compile_ir, snapshot
from journal_check import validate
from sink_check import channels


def members(path):
    raw = validate(path)
    at = 12

    def word():
        nonlocal at
        at += 8
        return struct.unpack_from('<Q', raw, at-8)[0]

    for _ in range(10):
        word()
    for _ in range(min(word(), 64)):
        word()
    high = word()
    slots = {}
    for _ in range(8):
        n = word()
        if n:
            label = raw[at:at+n].decode()
            at += n
            slots[label] = word()
    return high, slots


def feed(c, label, gen, frames, first=1):
    c.expect('feed '+label, [(f'frame {label} {gen} {i} {i}', frame)
                             for i, frame in enumerate(frames, first)],
             b''.join(snapshot(i, frame) for i, frame in enumerate(frames, first)))


def reply(label, key, data, start, limit):
    piece = data[start:start+limit]
    return [(f'bytes {label} {key} {start+len(piece)}', piece)]


def lifecycle(engine, ir):
    old, new, other = b'old!\n.\n', b'new!\n.\n', b'next\n.\n'
    ids = dict(build=1, test=2, lint=3, docs=4)
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        path = Path(d)/'sealed'
        grant = ['--grant', f'store={d}']
        with channels(engine, ir, grant) as (c, _, _):
            for label, data in [('docs', old), ('test', other)]:
                c.expect('replay '+label, [f'open {label} 1'])
                feed(c, label, 1, [data])
                c.expect('member '+label, [f'memberid {label} {ids[label]} 1 7'])
                c.expect(f'bytes {label} {ids[label]} 0 2', reply(label, ids[label], data, 0, 2))
                assert members(path) == (4, ids)
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('retire docs', ['retired docs 3'])
            del ids['docs']
            assert members(path) == (4, ids)
            c.expect('register docs docs', ['registered docs 3'])
            ids['docs'] = 5
            assert members(path) == (5, ids)
            c.expect('replay docs', ['open docs 2'])
            feed(c, 'docs', 2, [new])
        with channels(engine, ir, grant) as (c, _, _):
            assert members(path) == (5, ids)
            c.expect('member docs', ['memberid docs 5 1 7'])
            c.expect('bytes test 2 2 8', reply('test', 2, other, 2, 8))
            c.expect('bytes docs 5 2 8', reply('docs', 5, new, 2, 8))
            c.expect('bytes docs 5 8 1', ['reject'])
            stale = c.run('bytes docs 4 2 8')
            assert members(path) == (5, ids)
    return stale


def identity(engine):
    def oracle(got):
        assert got == ['expired docs 4'], got

    oracle(lifecycle(engine, compile_ir(HERE/'stored.vva', 'stored')))
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        root = Path(d)
        for src in HERE.glob('*.vva'):
            (root/src.name).write_bytes(src.read_bytes())
        src = root/'transcript.vva'
        text = src.read_text()
        check = 'identity != member.identity'
        assert text.count(check) == 1
        src.write_text(text.replace(check, 'false'))
        wrong = lifecycle(engine, compile_ir(root/'stored.vva', 'wrong-member'))
        try:
            oracle(wrong)
        except AssertionError:
            assert wrong == reply('docs', 4, b'new!\n.\n', 2, 8), wrong
        else:
            raise AssertionError('stale continuation survived')
        print('old expired, fresh and independent reader resumed, mutant returned', wrong)


def slices(engine):
    from check import borrowed
    borrowed(engine)
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        grant = ['--grant', f'store={d}']
        with channels(engine, ir, grant) as (c, _, _):
            for label, key in [('docs', 4), ('test', 2)]:
                c.expect('replay '+label, [f'open {label} 1'])
                frames = [f'{label}{i}\n.\n'.encode() for i in range(6)]
                feed(c, label, 1, frames)
                c.expect(f'bytes {label} {key} 14 7', reply(label, key, b''.join(frames), 14, 7))
                c.expect(f'bytes {label} {6-key} 14 7', [f'expired {label} {6-key}'])
    print('two branded labels at byte 14, cold to hot across byte 16')
