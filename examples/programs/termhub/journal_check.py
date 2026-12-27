import struct
import tempfile
from pathlib import Path
import zlib

from check import HERE, TARGET, compile_ir, exit_packet, fixtures, packet, snapshot
from sink_check import channels, exact


def validate(path):
    raw = path.read_bytes()
    tag, n, guard = struct.unpack_from('<III', raw)
    assert tag == 0x31425548 and guard == n ^ 0xffffffff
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
        assert set(store.iterdir()) == {path}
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
