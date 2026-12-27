"""Independent wire and transcript checks. Run from the repository root."""
import argparse
from collections import defaultdict, deque
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import select
import socket
import struct
import subprocess as sp
import tempfile
import time

HERE = Path(__file__).resolve().parent
COMPILER = Path(os.environ['VALVALIA_COMPILER']).resolve()
TARGET = Path('target').resolve()
TIMEOUT = 15


def compile_ir(source, label):
    """Share only identical inputs between sequential engine runs."""
    key = hashlib.sha256(COMPILER.read_bytes())
    for path in sorted(source.parent.rglob('*.vva')):
        key.update(str(path.relative_to(source.parent)).encode() + b'\0')
        key.update(hashlib.sha256(path.read_bytes()).digest())
    ir = TARGET / f'{label}-{key.hexdigest()}.vvair'
    if not ir.exists():
        with tempfile.TemporaryDirectory(dir=TARGET) as d:
            tmp = Path(d) / 'emit.vvair'
            sp.run([COMPILER, 'ir', source, '-o', tmp], check=True, timeout=45)
            tmp.rename(ir)
    return ir


def packet(kind, data=b''):
    return struct.pack('<II', kind, len(data)) + data


def snapshot(count, text, chunk=4088):
    body = struct.pack('<IQ', count, len(text)) + text
    return b''.join(packet(0, body[i:i+chunk]) for i in range(0, len(body), chunk))


def exit_packet(status):
    return packet(4, struct.pack('<I', status))


def record(header, data=b''):
    body = header.encode() + b'\n' + data
    return struct.pack('<I', len(body)) + body


class Client:
    def __init__(self, channel, output):
        self.channel = channel
        self.output = output
        self.buf = bytearray()

    def fill(self, end):
        if not select.select([self.output], [], [], max(0, end - time.monotonic()))[0]:
            raise TimeoutError(self.buf[:120])
        part = os.read(self.output.fileno(), 65536)
        assert part, ('unexpected EOF', self.buf[:120])
        self.buf.extend(part)

    def get(self):
        end = time.monotonic() + TIMEOUT
        while b'\n' not in self.buf:
            self.fill(end)
        e = self.buf.index(10)
        line = self.buf[:e].decode()
        del self.buf[:e+1]
        if line.startswith(('tx ', 'frame ')):
            head, size = line.rsplit(' ', 1)
            n = int(size)
            while len(self.buf) < n:
                self.fill(end)
            data = bytes(self.buf[:n])
            del self.buf[:n]
            return head, data
        return line

    def run(self, command, data=b''):
        self.channel.sendall(record(command, data))
        got = []
        while (item := self.get()) != 'done':
            got.append(item)
        return got

    def expect(self, command, expected, data=b''):
        got = self.run(command, data)
        assert got == expected, (command, repr(got)[:500], repr(expected)[:500])


@contextmanager
def program(engine, ir):
    with tempfile.TemporaryDirectory(dir=TARGET) as d, socket.socket(socket.AF_UNIX) as listener:
        root = Path(d)
        path = str(root/'c')
        assert len(os.fsencode(path)) < 108
        listener.bind(path)
        listener.listen()
        listener.settimeout(TIMEOUT)
        cmd = [COMPILER, 'run', ir, '--engine', engine, '--grant', f'root={root}',
               '--grant', f'control=unix:{path}', '--grant', 'ready', '--grant', 'clock',
               '--grant', 'out']
        p = sp.Popen(cmd, stdout=sp.PIPE)
        try:
            with listener.accept()[0] as control:
                control.settimeout(TIMEOUT)
                client = Client(control, p.stdout)
                yield client, root
                control.shutdown(socket.SHUT_WR)
                p.wait(TIMEOUT)
                assert p.returncode == 0, p.returncode
                assert not client.buf and not p.stdout.read()
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            p.stdout.close()


class Model:
    def __init__(self):
        self.gens = defaultdict(int)
        self.buffers = {}
        self.history = defaultdict(lambda: deque(maxlen=4))
        self.count = defaultdict(int)
        self.total = defaultdict(int)

    def start(self, name):
        self.gens[name] += 1
        gen = self.gens[name]
        self.buffers[name, gen] = bytearray(), bytearray()
        return f'open {name} {gen}'

    def feed(self, name, data):
        gen = self.gens[name]
        raw, content = self.buffers[name, gen]
        raw.extend(data)
        result = []
        while len(raw) >= 8:
            kind, n = struct.unpack_from('<II', raw)
            if len(raw) < 8+n:
                break
            assert kind == 0 and n <= 4088
            content.extend(raw[8:8+n])
            del raw[:8+n]
            if len(content) >= 12:
                consumed, length = struct.unpack_from('<IQ', content)
                if len(content) == length+12:
                    text = bytes(content[12:])
                    assert text.decode().endswith('\n.\n')
                    self.count[name] += 1
                    self.total[name] += consumed
                    frame = f'frame {name} {gen} {self.count[name]} {consumed}', text
                    self.history[name].append(frame)
                    result.append(frame)
                    content.clear()
        return result


def replay(c):
    m = Model()
    sample = snapshot(7, (HERE/'fixtures/short.txt').read_bytes())
    for split in range(len(sample)+1):
        c.expect('replay build', [m.start('build')])
        for part in (sample[:split], sample[split:]):
            c.expect('feed build', m.feed('build', part), part)
        c.expect('close build', [f'closed build {split+1}'])
    for name in ('test', 'docs', 'lint'):
        c.expect('replay '+name, [m.start(name)])
    multi = snapshot(19, ('界🙂'*700+'\n.\n').encode(), 1001)
    for i in range(0, len(multi), 397):
        part = multi[i:i+397]
        c.expect('feed test', m.feed('test', part), part)
    tail = packet(0, b'abc') + sample[:6]
    c.expect('feed test', m.feed('test', tail), tail)
    c.expect('last test', [m.history['test'][-1]])
    c.expect('inspect test', ['state test 1 true 1 19 6 3 None'])
    c.expect('close test', ['truncated test 6 3', 'closed test 1'])
    c.expect('last test', [m.history['test'][-1]])
    c.expect('feed docs', ['fault docs packet Length 4', 'truncated docs 8 0',
                           'closed docs 1'], struct.pack('<II', 0, 4089))
    c.expect('feed lint', ['fault lint frame Size 4', 'truncated lint 0 12',
                           'closed lint 1'], packet(0, struct.pack('<IQ', 0, 131073)))
    c.expect('replay test', [m.start('test')])
    ack = exit_packet(37)
    c.expect('feed test', [*m.feed('test', sample*2), 'exit test 2 37',
                           ('tx test 2', ack), 'closed test 2'], sample*2+ack)
    c.expect('inspect test', ['state test 2 false 3 33 0 0 Some(37)'])
    c.expect('replay fifth', ['reject'])
    print(f'replay {len(sample)+1} splits, Unicode, truncation, limits and exit', flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=['interpreter', 'native'])
    parser.add_argument('--through', required=True, type=int, choices=range(1, 2))
    args = parser.parse_args()
    completed = 0
    try:
        TARGET.mkdir(exist_ok=True)
        ir = compile_ir(HERE/'main.vva', 'hub')
        with program(args.engine, ir) as (c, root):
            replay(c)
        completed += 1
    except Exception as exc:
        print(args.engine, 'expected', args.through, 'completed', completed,
              'results', completed, 'failed', str(exc)[:240], flush=True)
        raise
    assert completed == args.through
    print(args.engine, 'expected', args.through, 'completed', completed,
          'results', completed, 'complete')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('enable assertions')
    main()
