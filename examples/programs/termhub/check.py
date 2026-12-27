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


def brand(engine):
    source = HERE/'fixtures/brand.vva'
    ir = compile_ir(source, 'brand')
    result = sp.run([COMPILER, 'run', ir, '--engine', engine, '--grant', 'out'],
                    capture_output=True, timeout=15, check=True)
    assert result.stdout == b'42\n'
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        foreign = Path(d)/'foreign.vva'
        text = source.read_text()
        assert text.count('lookup(&a,') == 1
        foreign.write_text(text.replace('lookup(&a,', 'lookup(&b,'))
        probe = sp.run([COMPILER, 'check', foreign], capture_output=True, timeout=20)
        diagnostic = probe.stderr + probe.stdout
        assert probe.returncode and b':14:31: E_BRAND foreign arena handle' in diagnostic, diagnostic
        print('arena 42, foreign rejected', diagnostic.splitlines()[0].decode(), flush=True)


def resize(rows, cols):
    return packet(3, struct.pack('<HH', rows, cols))


def setup(rows=3, cols=8):
    return packet(1, bytes(4)) + resize(rows, cols)


def workspace(c):
    m = Model()
    for name in ('build', 'test'):
        tx = 'tx '+name+' 1'
        c.expect('simulate '+name+' 3 8', [m.start(name), (tx, packet(1, bytes(4))),
                                           (tx, resize(3, 8))])
        c.expect('join ci '+name, ['join ci '+name])
    c.expect('members ci', ['member ci build 0', 'member ci test 1'])
    c.expect('subscribe ci 5', ['subscribe ci 5'])
    c.expect('focus build', ['focus build'])
    c.expect('send', ['queued build 1 1 0 1'], b'A')
    c.expect('focus test', ['focus test'])
    c.expect('resize 7 12', ['queued test 1 2 3 4'])
    c.expect('send', ['queued test 1 3 0 2'], b'B\n')
    c.expect('back', ['focus build'])
    c.expect('send', ['queued build 1 4 0 1'], b'C')
    c.expect('flush', [
        ('tx build 1', packet(0, b'A')), 'committed build 1 1 9',
        ('tx build 1', packet(0, b'C')), 'committed build 1 4 9',
        ('tx test 1', resize(7, 12)), 'committed test 1 2 12',
        ('tx test 1', packet(0, b'B\n')), 'committed test 1 3 10'])
    c.expect('send', ['reject'], bytes(4089))
    c.expect('resize 0 12', ['reject'])
    c.expect('token 5', ['token 5 build'])
    c.expect('send', ['queued build 1 5 0 1'], b'X')
    c.expect('detach build', [('tx build 1', packet(2)), 'closed build 1'])
    c.expect('replay build', [m.start('build')])
    c.expect('token 5', ['stale 5'])
    c.expect('token 9', ['token 9 build'])
    c.expect('flush', ['cancel build 1 5 stale'])
    c.expect('feed build', ['fault build packet Kind 0', 'truncated build 8 0',
                            'closed build 2'], packet(9))
    c.expect('send', ['reject'], b'Z')
    for n in (4, 5, 8):
        data = snapshot(n, b'ok\n.\n')
        expected = m.feed('test', data)
        if n == 5:
            expected.append('notice ci test 2 5 5')
        c.expect('feed test', expected, data)
        if n == 5:
            c.expect('leave ci test', ['leave ci test'])
    c.expect('unsubscribe ci', ['unsubscribe ci'])
    c.expect('inspect test', ['state test 1 true 3 17 0 0 None'])
    c.expect('close test', ['closed test 1'])
    print('workspace focus, 4 commits, stale cancellation, failure isolation, notices', flush=True)


def exact(sock, n):
    result = bytearray()
    while len(result) < n:
        chunk = sock.recv(n-len(result))
        assert chunk, (len(result), n)
        result.extend(chunk)
    return bytes(result)


def drain(sock):
    chunks = []
    while part := sock.recv(8192):
        chunks.append(part)
    return b''.join(chunks)


@contextmanager
def listener(root, name):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(TIMEOUT)
        sock.bind(str(root/name))
        sock.listen(2)
        yield sock


@contextmanager
def attach(c, sock, name, gen=1):
    verb = 'open' if gen == 1 else 'reconnect'
    c.expect(f'{verb} {name} 3 8', [f'open {name} {gen}'])
    with sock.accept()[0] as stream:
        stream.settimeout(TIMEOUT)
        assert exact(stream, len(setup())) == setup()
        yield stream


def events(c, *expected):
    for want in expected:
        got = c.get()
        assert got == want, (repr(got)[:200], repr(want)[:200])


def live(c, root):
    c.expect('open ../test 3 8', ['reject'])
    c.expect('open docs 3 8', ['io docs connect 0 2'])
    with listener(root, 'build') as a, listener(root, 'test') as b:
        with attach(c, a, 'build') as slow, attach(c, b, 'test') as peer:
            slow.sendall(b'\0\0\0')
            c.expect('poll', ['poll'])
            c.expect('inspect build', ['state build 1 true 0 0 3 0 None'])
            # A partial control header must not block either.
            command = record('poll')
            c.channel.sendall(command[:2])
            data = b'live\n.\n'
            peer.sendall(snapshot(9, data) + exit_packet(23))
            peer.shutdown(socket.SHUT_WR)
            events(c, ('frame test 1 1 9', data), 'exit test 1 23', 'closed test 1')
            assert drain(peer) == exit_packet(23)
            c.channel.sendall(command[2:])
            events(c, 'poll', 'done')
            c.expect('focus build', ['focus build'])
            payload = bytes(range(256))*15 + bytes(248)
            c.expect('send', ['queued build 1 1 0 4088'], payload)
            c.expect('flush', [])
            assert exact(slow, 4096) == packet(0, payload)
            events(c, 'committed build 1 1 4096')
            slow.shutdown(socket.SHUT_WR)
            events(c, 'truncated build 3 0', 'closed build 1')
            assert drain(slow) == b''
        with attach(c, a, 'build', 2) as peer:
            # HUP with multiple read turns outstanding must drain to EOF.
            text = b'a'*9000+b'\n.\n'
            peer.sendall(snapshot(12, text) + b'\0')
            peer.shutdown(socket.SHUT_WR)
            events(c, ('frame build 2 1 12', text), 'truncated build 1 0', 'closed build 2')
            assert drain(peer) == b''
    print('live stalled peer and control, exit echo, 4096-byte write and final drain', flush=True)


def generation_fixture(c, root):
    with listener(root, 'build') as sock:
        with attach(c, sock, 'build') as first:
            c.expect('focus build', ['focus build'])
            c.expect('send', ['queued build 1 1 0 1'], b'X')
            c.expect('detach build', [])
            assert exact(first, 8) == packet(2)
            first.shutdown(socket.SHUT_WR)
            events(c, 'closed build 1')
            assert drain(first) == b''
        with attach(c, sock, 'build', 2) as second:
            observed = c.run('flush')
            observed += c.run('send', b'Y')
            observed += c.run('flush')
            while 'committed build 2 2 9' not in observed:
                observed.append(c.get())
            c.expect('close build', [])
            events(c, 'closed build 2')
            transcript = drain(second)
    return transcript, observed


def generation_oracle(result):
    transcript, records = result
    assert transcript == packet(0, b'Y') and records == [
        'cancel build 1 1 stale', 'queued build 2 2 0 1', 'committed build 2 2 9'
    ], result


def mutation(engine, ir):
    with program(engine, ir) as (c, root):
        good = generation_fixture(c, root)
    generation_oracle(good)
    print('generation pass', good, flush=True)
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        scratch = Path(d)
        guard = ' || event.generation != link.generation'
        for source in HERE.glob('*.vva'):
            text = source.read_text()
            if source.name == 'queue.vva':
                assert text.count(guard) == 1
                text = text.replace(guard, '')
            (scratch/source.name).write_text(text)
        wrong = compile_ir(scratch/'main.vva', 'mutant')
        with program(engine, wrong) as (c, root):
            bad = generation_fixture(c, root)
    try:
        generation_oracle(bad)
    except AssertionError:
        assert bad == (packet(0, b'X') + packet(0, b'Y'), [
            'committed build 2 1 9', 'queued build 2 2 0 1', 'committed build 2 2 9'
        ]), bad
        print('generation mutant rejected', bad, flush=True)
    else:
        raise AssertionError('foreign send accepted')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=['interpreter', 'native'])
    parser.add_argument('--through', required=True, type=int, choices=range(1, 4))
    args = parser.parse_args()
    completed = 0
    try:
        TARGET.mkdir(exist_ok=True)
        ir = compile_ir(HERE/'main.vva', 'hub')
        with program(args.engine, ir) as (c, root):
            replay(c)
        completed += 1
        if args.through >= 2:
            brand(args.engine)
            with program(args.engine, ir) as (c, root):
                workspace(c)
            completed += 1
        if args.through >= 3:
            with program(args.engine, ir) as (c, root):
                live(c, root)
            mutation(args.engine, ir)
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
