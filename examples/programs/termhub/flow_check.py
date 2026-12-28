"""Count every length prefix and compare bytes accepted before sink eviction."""
import struct

from check import HERE, compile_ir, drain, record, snapshot
from sink_check import channels


def frame(records):
    body = bytearray()
    for line in records:
        if isinstance(line, tuple):
            header, data = line
            body += f'{header} {len(data)}\n'.encode() + data
        else:
            body += line.encode()+b'\n'
    body += b'done\n'
    return struct.pack('<I', len(body)) + body


def overflow(engine, ir):
    with channels(engine, ir) as (c, observer, _):
        log = []

        def expect(cmd, records, data=b''):
            c.expect(cmd, records, data)
            log.append(frame(records))

        expect('replay docs', ['open docs 1'])
        for n in range(16):
            expect(f'follow r{n} docs 0 0', [])
        expect('follow excess docs 0 0', ['reject'])
        for i in range(1, 7):
            text = bytes([i, 0, 27, 127])*3500 + b'\n.\n'
            row = (f'frame docs 1 {i} {i}', text)
            expect('feed docs', [row], snapshot(i, text))
            if i == 1:
                expect('pull r0', [row, 'cursor r0 docs 1'])
            expect('pull r1', [row, f'cursor r1 docs {i}'])
            expect(f'confirm r1 2 {i}', [])
        expect('position r0', ['position r0 1 0 0 1'])
        expect('position r1', ['position r1 2 6 6 0'])
        for _ in range(16):
            expect('last docs', [row])
        first, second = c.run('flows')
        assert first.startswith('flow 1 true ')
        label, token, active, *numbers = second.split()
        assert (label, token, active) == ('flow', '2', 'false')
        turns, sent, queued, refused = map(int, numbers)
        observed = drain(observer)
        assert 0 < sent == len(observed) <= 4096*turns
        assert b''.join(log)[:sent] == observed
        accepted = 0
        for message in log:
            if accepted == sent+queued:
                assert len(message) == refused
                break
            accepted += len(message)
        else:
            raise AssertionError('queue boundary absent')
        assert queued <= 262144 < queued+refused
        assert c.run('flows')[1] == second
        print('16 readers, observer eligible', turns, 'sent', sent, 'queued', queued,
              'refused', refused, flush=True)


def limits(engine):
    ir = compile_ir(HERE/'channels.vva', 'channels')
    overflow(engine, ir)
    with channels(engine, ir) as (c, observer, _):
        c.expect('budget 2000', [])
        c.expect('replay docs', ['open docs 1'])
        c.expect('follow r docs 0 0', [])
        text = b'\0'*14000+b'\n.\n'
        row = ('frame docs 1 1 1', text)
        c.expect('feed docs', [row], snapshot(1, text))
        for _ in range(8):
            c.expect('pull r', [row, 'cursor r docs 1'])
        # Wait beyond the observer deadline without draining its socket.
        import time
        time.sleep(2.2)
        flow = c.run('flows')[1].split()
        assert flow[:3] == ['flow', '2', 'false'] and int(flow[-2]) > 0 and flow[-1] == '0', flow
        assert len(drain(observer)) == int(flow[4])
        c.expect('position r', ['position r 1 0 0 1'])
        c.expect('budget 250', [])
        partial = record('confirm r 1 1')[:-1]
        c.channel.sendall(partial)
        assert c.get() == f'timeout control read {len(partial)}'
    print('observer expired below capacity, partial confirmation timed out before parsing', flush=True)
