from contextlib import ExitStack
from pathlib import Path
import subprocess as sp
import tempfile

from check import (COMPILER, HERE, TARGET, attach, drain, events, exact, exit_packet,
                   listener, packet, program, snapshot, compile_ir)


def rotations(engine):
    expected = bytearray()
    for mask in range(256):
        for cursor in range(8):
            ordered = list(range(cursor, 8)) + list(range(cursor))
            grants = [i for i in ordered if mask & (1 << i)][:2]
            next_slot = (grants[-1]+1) % 8 if grants else cursor
            expected.extend([next_slot, len(grants), *grants])
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        source = Path(d)/'masks.vva'
        source.write_bytes((HERE/'fixtures/masks.vva').read_bytes())
        (source.parent/'rotation.vva').write_bytes((HERE/'rotation.vva').read_bytes())
        ir = compile_ir(source, 'masks')
        for width in [1, 2]:
            cmd = [COMPILER, 'run', ir, '--engine', engine, '--grant', 'out',
                   '--grant', f'threads={width}']
            result = sp.run(cmd, capture_output=True, timeout=60, check=True)
            assert result.stdout == expected
    print('2048 ready masks and starts, widths 1 and 2, max bypass 7 grants', flush=True)


def fair(engine, ir):
    rotations(engine)
    with program(engine, ir) as (c, root), ExitStack() as stack:
        peers = {}
        for name in ('build', 'test', 'lint', 'docs'):
            sock = stack.enter_context(listener(root, name))
            peers[name] = stack.enter_context(attach(c, sock, name))
        receipts = []
        sent = {}
        for serial, name in enumerate(('build', 'test', 'lint'), 1):
            c.expect(f'focus {name}', [f'focus {name}'])
            data = bytes([serial]) * 4088
            c.expect('send', [f'queued {name} 1 {serial} 0 4088'], data)
            sent[name] = packet(0, data)
            receipts.append(f'committed {name} 1 {serial} 4096')
        c.expect('send', ['queued lint 1 4 0 1'], b'x')
        c.expect('cancel 4', ['cancel lint 1 4 withdrawn'])
        c.expect('flush', [])
        for name, data in sent.items():
            assert exact(peers[name], len(data)) == data
        assert sorted(c.get() for _ in receipts) == sorted(receipts)
        # Every frame crosses a read turn. A fourth descriptor never
        # finishes its first header and must not consume further grants.
        c.expect('budget 10000', [])
        peers['docs'].sendall(b'abc')
        c.expect('poll', ['poll'])
        c.expect('inspect docs', ['state docs 1 true 0 0 3 0 None'])
        before = c.run('service docs')
        pending = {}
        for serial, name in enumerate(sent, 1):
            text = name.encode()*1100 + b'\n.\n'
            pending[name] = [(f'frame {name} 1 {i} {i}', text) for i in range(1, 4)]
            pending[name] += [f'exit {name} 1 {serial}', f'closed {name} 1']
            peers[name].sendall(b''.join(snapshot(i, text) for i in range(1, 4))
                                + exit_packet(serial))
        for _ in range(15):
            record = c.get()
            name = (record[0] if isinstance(record, tuple) else record).split()[1]
            assert record == pending[name].pop(0)
        for serial, name in enumerate(sent, 1):
            assert not pending[name] and drain(peers[name]) == exit_packet(serial)
            stat, peer, granted, skipped = c.run('service '+name)[0].split()
            assert (stat, peer) == ('service', name)
            assert int(granted) >= 8 and int(skipped) <= 7 * int(granted)
        assert c.run('service docs') == before
        events(c, 'timeout docs read', 'truncated docs 3 0', 'closed docs 1')
        assert not drain(peers['docs'])
    print('3 busy streams, 9 frames, 3 complete writes, 1 withdrawal, stalled header expired', flush=True)


def worst(engine):
    import os
    import signal
    import time
    from check import TIMEOUT
    ir = compile_ir(HERE/'main.vva', 'hub')
    with program(engine, ir) as (c, root), ExitStack() as stack:
        names = ['build', 'test', 'lint']
        peers = []
        before = []
        for name in names:
            sock = stack.enter_context(listener(root, name))
            peers.append(stack.enter_context(attach(c, sock, name)))
            before.append(list(map(int, c.run('wait '+name)[0].split()[2:])))
        # This hub alone is in its own process group. Queue three complete
        # backlogs before any descriptor can consume its first read grant.
        text = b'busy'*3000 + b'\n.\n'
        message = snapshot(3, text)
        os.killpg(c.group, signal.SIGSTOP)
        try:
            end = time.monotonic() + TIMEOUT
            while True:
                pid, status = os.waitpid(c.group, os.WUNTRACED | os.WNOHANG)
                if pid:
                    assert os.WIFSTOPPED(status)
                    break
                assert time.monotonic() < end
                time.sleep(.01)
            for peer in peers:
                peer.sendall(message*2)
        finally:
            os.killpg(c.group, signal.SIGCONT)
        counts = dict.fromkeys(names, 0)
        for _ in range(6):
            header, data = c.get()
            name = header.split()[1]
            counts[name] += 1
            assert data == text and header == f'frame {name} 1 {counts[name]} 3'
        assert set(counts.values()) == {2}
        seen = []
        for i, name in enumerate(names):
            due, grants, pending, peak = map(int, c.run('wait '+name)[0].split()[2:])
            turns = grants - before[i][1]
            missed = due - before[i][0] - turns
            assert turns == (2*len(message)+4095)//4096
            assert pending == 0 and peak == 1 and missed in (2, 3)
            seen.append((turns, missed, peak))
            c.expect('service '+name, [f'service {name} {grants} {due-grants}'])
        assert sorted(seen) == [(6, 2, 1), (6, 3, 1), (6, 3, 1)], seen
        for name, peer in zip(names, peers):
            peer.shutdown(1)
            events(c, f'closed {name} 1')
    print('3 queued sessions, (grants, skipped eligible, worst consecutive)', seen, flush=True)
