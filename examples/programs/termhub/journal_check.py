import struct
import tempfile
from pathlib import Path
import zlib

from check import HERE, TARGET, compile_ir, exit_packet, fixtures, record, snapshot
from sink_check import channels


def validate(path):
    raw = path.read_bytes()
    tag, n, guard = struct.unpack_from('<III', raw)
    assert tag == 0x38425548 and guard == n ^ 0xffffffff
    assert len(raw) == n + 16 <= 9*1024*1024
    assert zlib.adler32(raw[12:-4]) == int.from_bytes(raw[-4:], 'little')
    assert b'PRIVATE_KEYSTROKES' not in raw
    return raw


def journal(engine):
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        store = Path(d)
        path = store/'sealed'
        grant = ['--grant', f'store={store}']
        text = fixtures()[1]
        needle = '界X'.encode()
        def page(skip):
            return ['gap build frame 1 2', f'matches g 8 {skip} {8-skip} 0',
                    *(f'hit {k} build {i} 0 9 2 0 6 8 1 0 1'
                      for k, i in enumerate(range(3+skip, 11)))]
        with channels(engine, ir, grant) as (c, observer, root):
            c.expect('join g build', ['join g build'])
            c.expect('replay build', ['open build 1'])
            c.expect('mark g', ['mark g 1'])
            c.expect('focus build', ['focus build'])
            c.expect('send', ['queued build 1 1 0 18'], b'PRIVATE_KEYSTROKES')
            c.expect('cancel 1', ['cancel build 1 1 withdrawn'])
            for seq in range(1, 11):
                c.expect('feed build', [(f'frame build 1 {seq} {seq}', text)], snapshot(seq, text))
                raw = validate(path)
                assert raw.count(text) == min(seq, 8)
            c.expect('show build 6', ['missing build 6'])
            c.expect('archive g 3', page(3), needle)
            ack = exit_packet(8)
            c.expect('feed build', ['exit build 1 8', ('tx build 1', ack), 'closed build 1'], ack)
        pristine = validate(path)
        assert set(store.iterdir()) == {path, store/'writer', store/'standby'}
        assert validate(store/'standby') == pristine
        path.write_bytes(pristine + pristine[:19])
        with channels(engine, ir, grant) as (c, _, root):
            c.expect('members g', ['member g build 0'])
            c.expect('archive g', page(0), needle)
            c.expect('collect g', ['result build 1 1 8 10 55', 'collected g 1 1'])
            changes = c.run('changes g')
            assert changes[:2] == ['delta build 0 10 55 1 false', 'gap build frame 1 6']
            assert changes[-1] == 'result build 1 1 8 10 55'
            assert validate(path).count(text) == 8
        bad = bytearray(pristine)
        bad[bad.index(text)+1] ^= 1
        path.write_bytes(bad)
        with channels(engine, ir, grant) as (c, _, root):
            assert c.get() == 'store read 22'
        assert path.read_bytes() == bad
    print('sealed history 10 frames, 8 retained, 4 hot, wrap page, gap, torn tail and corrupt interior', flush=True)


def cursors(engine):
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as directory:
        grant = ['--grant', f'store={directory}']
        def item(i):
            return f'frame docs 1 {i} {i}', f'f{i}\n.\n'.encode()
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('follow one docs 2 0', [])
            c.expect('follow one docs 4 0', ['reject'])
            c.expect('follow two docs 7 0', [])
            c.expect('follow future docs 1 1', ['reject'])
            for i in range(14):
                c.expect(f'follow more{i} docs 0 0', [])
            c.expect('follow excess docs 0 0', ['reject'])
            c.expect('replay docs', ['open docs 1'])
            for i in range(1, 11):
                c.expect('feed docs', [item(i)], snapshot(i, item(i)[1]))
                if i == 2:
                    c.expect('pull one', [item(2), 'cursor one docs 2'])
                    c.expect('confirm one 1 2', [])
            c.expect('pull two', ['gap docs frame 1 2', item(7), 'cursor two docs 7'])
            c.expect('confirm two 2 7', [])
            c.expect('close docs', ['closed docs 1'])
        with channels(engine, ir, grant) as (c, _, _):
            c.expect('pull one', [item(3), 'cursor one docs 3'])
            for i in range(8, 11):
                c.expect('pull two', [item(i), f'cursor two docs {i}'])
                c.expect(f'confirm two 2 {i}', [])
            for _ in range(2):
                c.expect('pull two', ['cursor two docs 10'])
            c.expect('unfollow one', [])
            c.expect('pull one', ['reject'])
            c.expect('retire docs', ['retired docs 3'])
            c.expect('register new docs', ['registered new 3'])
            c.expect('pull two', ['reject'])
    print('two independent filters and cursors, gap 1..2, resume at 3 and 8, retirement', flush=True)


def decode_range(data):
    assert data[:4] == b'THR1'
    pos = 4
    result = []
    while pos < len(data):
        kind, low, high = struct.unpack_from('<BQQ', data, pos)
        pos += 17
        if kind == 0:
            result.append(('gap', low, high))
        else:
            assert kind == 1
            count, n = struct.unpack_from('<II', data, pos)
            pos += 8
            assert pos+n <= len(data)
            result.append(('frame', low, high, count, data[pos:pos+n]))
            pos += n
    assert pos == len(data)
    return result


def ranges(engine):
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as directory:
        grant = ['--grant', f'store={directory}']
        frames = []
        with channels(engine, ir, grant) as (c, _, _):
            for gen in (1, 2):
                c.expect('replay lint', [f'open lint {gen}'])
                for _ in range(5):
                    seq = len(frames)+1
                    text = f'line {seq}\x00界\n.\n'.encode()
                    frames.append(('frame', seq, gen, seq*7, text))
                    c.expect('feed lint', [(f'frame lint {gen} {seq} {seq*7}', text)],
                             snapshot(seq*7, text))
                c.expect('close lint', [f'closed lint {gen}'])
        with channels(engine, ir, grant) as (c, _, _):
            for invalid in ('0 10', '5 4', '1 11'):
                c.expect('range lint '+invalid, ['reject'])
            for lo, hi, next_seq, expected in (
                (1, 2, 0, [('gap', 1, 2)]),
                (2, 6, 0, [('gap', 2, 2), *frames[2:6]]),
                (1, 10, 7, [('gap', 1, 2), *frames[2:6]]),
                (7, 10, 0, frames[6:]), (10, 10, 0, frames[-1:]),
            ):
                [(header, data)] = c.run(f'range lint {lo} {hi}')
                assert header == f'range lint {lo} {next_seq}'
                assert decode_range(data) == expected
    print('5 independently decoded ranges, 2 generations, gap-only, mixed, continuation, 3 refusals', flush=True)


def paging(engine):
    ir = compile_ir(HERE/'stored.vva', 'stored')
    with tempfile.TemporaryDirectory(dir=TARGET) as directory:
        grant = ['--grant', f'store={directory}']
        path = Path(directory)/'sealed'
        with channels(engine, ir, grant) as (c, _, _):
            for name in ('build', 'test'):
                c.expect('replay '+name, [f'open {name} 1'])
                for start, end in ((1, 8), (8, 10), (10, 15)):
                    expected = []
                    stream = bytearray()
                    for seq in range(start, end):
                        text = f'{name}_{seq}\n.\n'.encode()
                        expected.append((f'frame {name} 1 {seq} {seq}', text))
                        stream += snapshot(seq, text)
                    c.expect('feed '+name, expected, stream)
                c.expect('close '+name, [f'closed {name} 1'])
            for name in ('build', 'test'):
                [(head, data)] = c.run('range '+name+' 1 10')
                assert head == f'range {name} 1 0'
                assert decode_range(data) == [
                    ('gap', 1, 6),
                    *(('frame', i, 1, i, f'{name}_{i}\n.\n'.encode()) for i in range(7, 11))]
            damaged = bytearray(validate(path))
            damaged[damaged.index(b'test_7')] ^= 1
            path.write_bytes(damaged)
            c.channel.sendall(record('range test 7 7'))
            assert c.get() == 'store page 22'
        assert path.read_bytes() == damaged
    print('disk paging, 2 sessions, 28 frames, two mixed ranges, live checksum fault', flush=True)
