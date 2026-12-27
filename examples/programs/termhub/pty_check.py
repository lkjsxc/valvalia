"""The original private PTY server owns allocation, child setup and reaping."""
import importlib.util
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

from check import COMPILER, HERE, TARGET, compile_ir, events, exact, program

PIN = '544c1a11d31dc0c5cdaca886d280626796d18d0e'


def export(directory):
    with tempfile.TemporaryFile(dir=directory) as archive:
        sp.run(['git', 'archive', PIN, 'examples/session_viewer.vva', 'examples/abduco',
                'examples/avt'], stdout=archive, check=True, timeout=10)
        archive.seek(0)
        sp.run(['tar', '-xf', '-', '-C', directory], stdin=archive, check=True, timeout=10)
    examples = directory/'examples'
    spec = importlib.util.spec_from_file_location('pinned_host', examples/'abduco/check.py')
    host = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(host)
    return host, compile_ir(examples/'session_viewer.vva', 'viewer')


class Child:
    def __init__(self, name, root, session, engine, child=None):
        self.name = name
        self.work = root/('pty-'+name)
        self.work.mkdir()
        self.count = 0
        self.gen = 0
        if name == 'build':
            (self.work/'source.py').write_text('answer = 6 * 7\n')
        self.pidfile = self.work/'pid'
        cmd = [sys.executable, '-I', '-S', session.HERE/'child.py', self.pidfile,
               sys.executable, '-I', '-S', *(child or [HERE/'fixtures/job.py', name])]
        self.server = session.server(self.work, engine, '-c', cmd, False)
        self.session = session
        self.root = root

    def __enter__(self):
        self.host = self.server.__enter__()
        try:
            self.session.until(lambda: self.pidfile.exists() and self.pidfile.read_text().strip())
            self.pid = int(self.pidfile.read_text())
            self.proc = Path('/proc', str(self.pid))
            assert self.proc.exists()
            # Each unmodified helper binds 'room' under its own directory.
            # Grant the hub the four known basenames only in its protocol.
            os.link(self.work/'room', self.root/self.name)
            return self
        except BaseException:
            self.server.__exit__(*sys.exc_info())
            raise

    def __exit__(self, *args):
        return self.server.__exit__(*args)

    def frame(self, c):
        self.count += 1
        header, text = c.get()
        label, name, gen, seq, n = header.split()
        assert (label, name, int(gen), int(seq)) == ('frame', self.name, self.gen, self.count)
        assert text.endswith(b'\n.\n')
        return int(n), text

    def attach(self, c, size):
        rows, cols = size
        self.gen += 1
        verb = 'open' if self.gen == 1 else 'reconnect'
        c.expect(f'{verb} {self.name} {rows} {cols}', [f'open {self.name} {self.gen}'])
        self.host.resize(size)
        n, data = self.frame(c)
        assert n == 0 and data.startswith(f'{cols} {rows} '.encode())
        return data

    def detach(self, c):
        c.expect('detach '+self.name, [])
        self.host.expect(b'D')
        events(c, f'closed {self.name} {self.gen}')
        assert self.proc.exists()

    def away(self):
        os.write(self.host.master, b'away\n')
        expected = len(f'AWAY{self.pid}\r\n')
        while expected > 0:
            self.host.expect(b'V')
            n = int.from_bytes(exact(self.host.control, 4), 'little')
            assert 0 < n <= expected
            expected -= n
        assert self.proc.exists()

    def verify(self, c, marker):
        records = c.run('latest '+self.name, marker.encode())
        assert len(records) == 2 and records[0] == f'matches {self.name} 1 0 1 0', records
        assert records[1].startswith(f'hit 0 {self.name} {self.count} '), records

    def send(self, c, serial, command, marker):
        data = command.encode()+b'\n'
        prefix = f'{self.name} {self.gen} {serial}'
        c.expect('send', [f'queued {prefix} 0 {len(data)}'], data)
        c.expect('flush', [])
        events(c, f'committed {prefix} {8+len(data)}')
        remaining = len(marker.encode()) + 2
        while remaining:
            n, text = self.frame(c)
            assert 0 < n <= remaining
            remaining -= n
        assert encoded(marker) in text

    def resize(self, c, serial, size):
        prefix = f'{self.name} {self.gen} {serial}'
        c.expect('resize %d %d' % size, [f'queued {prefix} 3 4'])
        c.expect('flush', [])
        events(c, f'committed {prefix} 12')
        self.host.resize(size)
        n, data = self.frame(c)
        assert n == 0 and data.startswith(f'{size[1]} {size[0]} '.encode())

    def finish(self, c, serial, status):
        self.send(c, serial, 'finish', 'END'+self.name)
        self.host.expect(b'E' + bytes([status]))
        assert not self.proc.exists()
        events(c, f'exit {self.name} {self.gen} {status}', f'closed {self.name} {self.gen}')
        # The pinned server checks ECHILD, exit echo and no extra notifications.
        print(self.name, 'pid', self.pid, 'connections', self.gen, 'frames', self.count,
              'exit', status, 'reaps 1', flush=True)


def encoded(marker):
    return ''.join('.'+ch for ch in marker).encode()


def exercise(c, build, test):
    size = (4, 20)
    assert build.pid != test.pid
    for job in (build, test):
        job.attach(c, size)
        c.expect(f'join {job.name} {job.name}', [f'join {job.name} {job.name}'])
    c.expect('focus build', ['focus build'])
    build.send(c, 1, 'build', f'BUILT{build.pid}')
    build.verify(c, f'BUILT{build.pid}')
    c.expect('focus test', ['focus test'])
    test.send(c, 2, 'test', f'TESTED{test.pid}')
    test.verify(c, f'TESTED{test.pid}')
    build.detach(c)
    build.away()
    test.resize(c, 3, (5, 21))
    test.send(c, 4, 'size', 'SIZE5x21')
    image = build.attach(c, size)
    assert encoded(f'AWAY{build.pid}') in image and encoded(f'BUILT{build.pid}') in image
    build.verify(c, f'AWAY{build.pid}')
    c.expect('back', ['focus build'])
    build.resize(c, 5, (5, 22))
    build.send(c, 6, 'size', 'SIZE5x22')
    # Re-read the PID from the resumed child, not just the initial pidfile.
    build.send(c, 7, 'resume', f'RESUMED{build.pid}')
    build.verify(c, f'RESUMED{build.pid}')
    build.finish(c, 8, 0)
    c.expect('back', ['focus test'])
    test.finish(c, 9, 7)


def ptys(engine, ir):
    with tempfile.TemporaryDirectory(dir=TARGET) as directory:
        session, viewer = export(Path(directory))
        entry = [COMPILER, 'run', viewer, '--engine', engine, '--']
        with program(engine, ir) as (c, root):
            with Child('build', root, session, entry) as build, Child('test', root, session, entry) as test:
                exercise(c, build, test)
    print('PTY build, test, detached marker, resumed PID, 2 resizes and 2 reaps', flush=True)
