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


def policies(engine):
    from delivery_check import ledger, item, publish, preview
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        grant = ['--grant', f'store={d}']
        path = Path(d)/'sealed'
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('replay docs', ['open docs 1'])
            publish(c, 1, 6)
            c.expect('follow a docs 1 2', [])
            c.expect('follow b docs 1 4', [])
            b = (2, 'b', 3, 4, 0, 4, 1, b'')
            ledger(validate(path), 2, (1, 'a', 3, 2, 0, 2, 1, b''), b)
            c.expect('filter a 2', [], b'row 4')
            ledger(validate(path), 2, (1, 'a', 3, 2, 0, 2, 2, b'row 4'), b)
            c.expect('pull a', [item(4), 'cursor a docs 4'])
            ledger(validate(path), 2, (1, 'a', 3, 3, 4, 2, 2, b'row 4'), b)
            c.expect('position b', ['position b 2 4 4 0'])
            preview(c, 'b', 1, 5, 1, 2, 3, 4)
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('pull b', [item(5), 'cursor b docs 5'])
            c.expect('pull a', [item(4), 'cursor a docs 4'])
            ledger(validate(path), 2, (1, 'a', 3, 3, 4, 2, 2, b'row 4'),
                   (2, 'b', 3, 4, 5, 4, 1, b''))
    print('owned starts 2 and 4, changed only a, offers 4/5 across restart')


def paused(engine):
    ir = compile_ir(HERE/'stored.vva', 'stored')
    frames = [b'a\x00cdefg\n.\n', b'hi\0j\n.\n'] + [b'tail\n.\n']*3
    data = b''.join(frames)
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        with channels(engine, ir, ['--grant', f'store={d}']) as (c, _, _):
            c.expect('replay docs', ['open docs 1'])
            feed(c, 'docs', 1, frames)
            for start, count in [(1, 15), (0, 3), (3, 10), (13, 30), (len(data), 1)]:
                c.expect(f'bytes docs 4 {start} {count}', reply('docs', 4, data, start, count))
    print('transfer paused after four bytes inside frame one, resumed through NUL and cold/hot boundary')


def receipt(identity, epoch, byte):
    return struct.pack('<QQQ', identity, epoch, byte)


def receipts(engine):
    from delivery_check import ledger
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        path = Path(d)/'sealed'
        grant = ['--grant', f'store={d}']
        good = receipt(4, 1, 2)
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('replay docs', ['open docs 1'])
            feed(c, 'docs', 1, [b'hello\n.\n'])
            c.expect('follow a docs 0 0', [])
            for data, expected in [(good, []), (good[:-1], ['badlength 23']),
                                   (good+b'x', ['badlength 25']),
                                   (receipt(3, 1, 5), ['expired receipt']),
                                   (receipt(4, 2, 5), ['expired receipt']),
                                   (receipt(4, 1, 9), ['reject']),
                                   (receipt(4, 1, 1), ['reject']), (good, [])]:
                c.expect('ackbytes a', expected, data)
                ledger(validate(path), 1, (1, 'a', 3, 0, 0, 0, 0, b''), offsets={'a': 2})
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('atbyte a', ['atbyte a 4 1 2'])
            c.expect('bytes docs 4 2 3', reply('docs', 4, b'hello\n.\n', 2, 3))
    print('23/25 bad lengths, expired member and reader, bounds, byte 2 unchanged')


def sealed(engine):
    import subprocess as sp
    from check import COMPILER
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        root = Path(d)
        for src in HERE.glob('*.vva'):
            (root/src.name).write_bytes(src.read_bytes())
        src = root/'dispatch.vva'
        text = src.read_text()
        site = 'self.book.retire(i, out);'
        assert text.count(site) == 1
        forge = ('\n            let forged = super::transcript::MemberRange { '
                 'log: &self.logs[i], identity: 4, offset: 2, limit: 3 };')
        src.write_text(text.replace(site, site + forge))
        line = text[:text.index(site)].count('\n') + 2
        failure = sp.run([COMPILER, 'check', root/'stored.vva'], capture_output=True, timeout=120)
        expected = (f'dispatch.vva:{line}:26: E_SEAL only the defining unit may access a sealed '
                    'representation through a declared member of transcript::MemberRange')
        assert failure.returncode and expected.encode() in failure.stderr, failure.stderr
    assert lifecycle(engine, compile_ir(HERE/'stored.vva', 'stored')) == ['expired docs 4']
    print('foreign range construction refused at retirement, stale lookup refused, fresh control passed')


def obligations(engine):
    import subprocess as sp
    from check import COMPILER
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        root = Path(d)
        module = root/'extent.vva'
        entry = root/'contract.vva'
        body = (HERE/'extent.vva').read_text()
        client = (HERE/'fixtures/contract.vva').read_text()
        module.write_text(body)
        entry.write_text(client)

        def run():
            return sp.run([COMPILER, 'run', entry, '--engine', engine, '--grant', 'out'],
                          capture_output=True, timeout=60)

        good = run()
        assert good.returncode == 0 and good.stdout == b'0 7\n', good.stderr
        assert client.count('remaining(8, 8)') == 1
        entry.write_text(client.replace('remaining(8, 8)', 'remaining(8, 9)'))
        bad = run()
        assert bad.returncode and b'contract.vva:4:34: E_CONTRACT cannot prove precondition of ' in bad.stderr and b'extent::remaining`: arg1 <= arg0' in bad.stderr, bad.stderr
        entry.write_text(client)
        assert body.count('    total - offset') == 1
        # The end-of-stream call runs first. Keep it correct so only the
        # second call can violate the postcondition in this twin.
        wrong = '    if offset == 1 { total } else { total - offset }'
        module.write_text(body.replace('    total - offset', wrong))
        bad = run()
        assert bad.returncode and b'extent.vva:2: R0010 postcondition failed' in bad.stderr, bad.stderr
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        with channels(engine, ir, ['--grant', f'store={d}']) as (c, _, _):
            c.expect('replay docs', ['open docs 1'])
            feed(c, 'docs', 1, [b'hello\n.\n'])
            c.expect('bytes docs 4 8 1', [('bytes docs 4 8', b'')])
            c.expect('bytes docs 4 9 1', ['reject'])
    print('8/8 and 1/8 passed, precondition 9/8 and wrong return 8 at 1/8 refused')


def compaction(engine):
    from delivery_check import ledger
    ir = compile_ir(HERE/'stored.vva', 'stored')
    frames = [f'{i:02}\0tail\n.\n'.encode() for i in range(10)]
    data = b''.join(frames)
    trim = sum(map(len, frames[:2]))
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        path = Path(d)/'sealed'
        grant = ['--grant', f'store={d}']
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('replay docs', ['open docs 1'])
            feed(c, 'docs', 1, frames[:8])
            c.expect('follow held docs 0 0', [])
            c.expect('ackbytes held', [], receipt(4, 1, 2))
            c.expect('hold held', [])
            c.expect('hold held', ['reject'])
            assert frames[0] in validate(path)
            feed(c, 'docs', 1, frames[8:], 9)
            assert frames[0] not in validate(path)
            c.expect('follow fresh docs 0 0', [])
            c.expect('hold fresh', [f'bytegap docs 0 {trim}'])
            c.expect('finish fresh', ['reject'])
            c.expect('finish held', reply('docs', 4, b''.join(frames[:8]), 2, 131072))
            c.expect('finish held', ['reject'])
            c.expect('bytes docs 4 2 100', [f'bytegap docs 2 {trim}'])
            c.expect(f'bytes docs 4 {trim} 100', reply('docs', 4, data, trim, 100))
            ledger(validate(path), 2, (1, 'held', 3, 0, 0, 0, 0, b''),
                   (2, 'fresh', 3, 0, 0, 0, 0, b''), offsets={'held': 2})
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('hold held', [f'bytegap docs 2 {trim}'])
    print('pinned prefix finished after trim, live and reopened reads reported byte gap', trim)


def resumed(engine):
    from delivery_check import ledger
    ir = compile_ir(HERE/'stored.vva', 'stored')
    data = b'one\n.\nt\0wo\n.\n'
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        path = Path(d)/'sealed'
        grant = ['--grant', f'store={d}']
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('replay docs', ['open docs 1'])
            feed(c, 'docs', 1, [data[:6], data[6:]])
            c.expect('follow a docs 0 0', [])
            c.expect('follow b docs 0 0', [])
            c.expect('resume a 1 2', reply('docs', 4, data, 0, 2))
            c.expect('ackbytes a', [], receipt(4, 1, 2))
            c.expect('resume a 1 7', reply('docs', 4, data, 2, 7))
            c.expect('resume b 2 7', reply('docs', 4, data, 0, 7))
            ledger(validate(path), 2, (1, 'a', 3, 0, 0, 0, 0, b''),
                   (2, 'b', 3, 0, 0, 0, 0, b''), offsets={'a': 2})
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('resume a 1 7', reply('docs', 4, data, 2, 7))
            c.expect('resume b 2 7', reply('docs', 4, data, 0, 7))
            c.expect('resume a 1 0', ['reject'])
            c.expect('unfollow a', [])
            c.expect('follow a docs 0 0', [])
            c.expect('resume a 1 7', ['expired receipt'])
            c.expect('resume a 3 7', reply('docs', 4, data, 0, 7))
            ledger(validate(path), 3, (2, 'b', 3, 0, 0, 0, 0, b''),
                   (3, 'a', 3, 0, 0, 0, 0, b''))
    print('reader resume across restart and independent reader epoch rollover')


def exhaustion(engine):
    """Fix only the global member high water mark in an otherwise valid seed."""
    import zlib
    ir = compile_ir(HERE/'stored.vva', 'stored')
    top = 2**64-1
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        root = Path(d)
        grant = ['--grant', f'store={root}']
        path = root/'sealed'
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('memberspace', [f'memberspace {top-4}'])
        raw = bytearray(validate(path))
        # Empty delivery history has ten recovery words plus a zero serial.
        at = 12+11*8
        assert struct.unpack_from('<QQ', raw, at-8) == (0, 4)
        struct.pack_into('<Q', raw, at, top-1)
        struct.pack_into('<I', raw, len(raw)-4, zlib.adler32(raw[12:-4]))
        path.write_bytes(raw)
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('memberspace', ['memberspace 1'])
            c.expect('register max peer4', ['registered max 4'])
            c.expect('member max', [f'memberid max {top} 0 0'])
            c.expect('memberspace', ['memberspace 0'])
            c.expect(f'bytes max {top} 0 1', [(f'bytes max {top} 0', b'')])
            assert members(path)[1]['max'] == top
            c.expect(f'retireif max {top}', ['retired max 4'])
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('register max peer4', ['reject'])
            c.expect('member max', ['reject'])
            c.expect('memberspace', ['memberspace 0'])
            assert members(path) == (top, dict(build=1, test=2, lint=3, docs=4))
            c.expect('member docs', ['memberid docs 4 0 0'])
    print('final u64 member issued, exhausted counter persisted through retirement and restart')
