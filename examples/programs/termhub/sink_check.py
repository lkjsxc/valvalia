import socket
import struct
import subprocess as sp
import tempfile
import time
from contextlib import contextmanager, ExitStack
from pathlib import Path

from check import (COMPILER, HERE, TARGET, TIMEOUT, Client, attach, compile_ir, drain,
                   events, exact, exit_packet, listener, snapshot)


class Framed(Client):
    def fill(self, end):
        self.output.settimeout(max(0.01, end - time.monotonic()))
        n, = struct.unpack('<I', exact(self.output, 4))
        assert 0 < n <= 262140
        self.buf.extend(exact(self.output, n))


@contextmanager
def channels(engine, ir, extra=(), crash=False):
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=TARGET)))
        cmd = [COMPILER, 'run', ir, '--engine', engine, '--grant', f'root={root}',
               '--grant', 'ready', '--grant', 'clock', *extra]
        socks = []
        for name in ['control', 'reply', 'observer']:
            assert len(bytes(root/name)) < 108
            socks.append(stack.enter_context(listener(root, name)))
            cmd.extend(['--grant', f'{name}=unix:{root/name}'])
        p = sp.Popen(cmd)
        try:
            control, reply, observer = (stack.enter_context(s.accept()[0]) for s in socks)
            for s in (control, reply, observer):
                s.settimeout(TIMEOUT)
            c = Framed(control, reply)
            yield c, observer, root
            if crash:
                assert p.poll() is None
                p.kill()
                p.wait(TIMEOUT)
                assert p.returncode == -9
                return
            control.shutdown(socket.SHUT_WR)
            p.wait(TIMEOUT)
            assert p.returncode == 0 and not c.buf and not drain(reply)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()


def separate(engine):
    ir = compile_ir(HERE/'channels.vva', 'channels')
    with channels(engine, ir) as (c, observer, root):
        with listener(root, 'build') as a, listener(root, 'test') as b:
            with attach(c, a, 'build') as first, attach(c, b, 'test') as second:
                mirror = Framed(None, observer)
                events(mirror, 'open build 1', 'done', 'open test 1', 'done')
                text = bytes(range(32, 127))*120 + b'\n.\n'
                first.sendall(snapshot(99, text))
                frame = ('frame build 1 1 99', text)
                events(c, frame)
                n, = struct.unpack('<I', exact(observer, 4))
                payload = f'frame build 1 1 99 {len(text)}\n'.encode() + text
                assert n == len(payload) and exact(observer, 17) == payload[:17]
                # Re-read a complete record over three write turns. Then leave
                # the observer mid-record until its bounded queue overflows.
                assert exact(observer, n-17) == payload[17:]
                c.expect('last build', [frame])
                assert exact(observer, 7) == struct.pack('<I', n+5) + b'fra'
                for _ in range(64):
                    c.expect('last build', [frame])
                marker = b'responsive\n.\n'
                second.sendall(snapshot(12, marker) + exit_packet(17))
                events(c, ('frame test 1 1 12', marker), 'exit test 1 17', 'closed test 1')
                assert drain(second) == exit_packet(17)
                tail = drain(observer)
                unit = struct.pack('<I', n+5) + payload + b'done\n'
                assert len(tail) < 65*len(unit)-7 and tail == (unit*65)[7:7+len(tail)]
                first.shutdown(socket.SHUT_WR)
                events(c, 'closed build 1')
                assert not drain(first)
    print('observer stopped mid-record, exact prefix', len(tail)+7,
          'then EOF, reply 65 full repeats and second exit 17', flush=True)
