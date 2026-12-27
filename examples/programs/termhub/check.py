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
TIMEOUT = 90


def compile_ir(source, label):
    """Share only identical inputs between sequential engine runs."""
    key = hashlib.sha256(COMPILER.read_bytes())
    key.update(str(source.resolve()).encode() + b'\0')
    for path in sorted(source.parent.rglob('*.vva')):
        key.update(str(path.relative_to(source.parent)).encode() + b'\0')
        key.update(hashlib.sha256(path.read_bytes()).digest())
    ir = TARGET / f'{label}-{key.hexdigest()}.vvair'
    if not ir.exists():
        with tempfile.TemporaryDirectory(dir=TARGET) as d:
            tmp = Path(d) / 'emit.vvair'
            sp.run([COMPILER, 'ir', source, '-o', tmp], check=True, timeout=120)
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
        if line.startswith(('tx ', 'frame ', 'excerpt ', 'range ', 'bytes ', 'cast ')):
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
        p = sp.Popen(cmd, stdout=sp.PIPE, start_new_session=True)
        try:
            with listener.accept()[0] as control:
                control.settimeout(TIMEOUT)
                client = Client(control, p.stdout)
                client.group = p.pid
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
    unicode_frame = snapshot(3, '界🙂\n.\n'.encode(), 7)
    for split in range(len(unicode_frame)+1):
        c.expect('replay build', [m.start('build')])
        for part in (unicode_frame[:split], unicode_frame[split:]):
            c.expect('feed build', m.feed('build', part), part)
        c.expect('close build', [f'closed build {m.gens["build"]}'])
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
    print(f'replay {len(sample)+1} short + {len(unicode_frame)+1} multi-packet Unicode splits, truncation, limits and exit', flush=True)


def brand_local(engine):
    source = HERE/'fixtures/brand.vva'
    ir = compile_ir(source, 'brand')
    result = sp.run([COMPILER, 'run', ir, '--engine', engine, '--grant', 'out'],
                    capture_output=True, timeout=15, check=True)
    assert result.stdout == b'42\n'


def brand_foreign():
    source = HERE/'fixtures/brand.vva'
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        foreign = Path(d)/'foreign.vva'
        text = source.read_text()
        assert text.count('lookup(&a,') == 1
        foreign.write_text(text.replace('lookup(&a,', 'lookup(&b,'))
        probe = sp.run([COMPILER, 'check', foreign], capture_output=True, timeout=20)
        diagnostic = probe.stderr + probe.stdout
        assert probe.returncode and b':14:31: E_BRAND foreign arena handle' in diagnostic, diagnostic
        print('foreign rejected', diagnostic.splitlines()[0].decode(), flush=True)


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
    c.expect('send', ['syntax Payload 4093'], bytes(4089))
    c.expect('resize 0 12', ['syntax Dimension 7'])
    c.expect('token 9', ['token 9 build'])
    c.expect('send', ['queued build 1 5 0 1'], b'X')
    c.expect('detach build', [('tx build 1', packet(2)), 'closed build 1'])
    c.expect('replay build', [m.start('build')])
    c.expect('token 9', ['stale 9'])
    c.expect('token 17', ['token 17 build'])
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
    c.expect('open ../test 3 8', ['syntax Session 5'])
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


def fixtures():
    data = (HERE/'fixtures/viewer.snap').read_bytes()
    assert hashlib.sha256(data).hexdigest() == '4ac7bf206010da746be9622a0e79e17241e055d3a047abbee1e0d687aab9ee70'
    pieces = data.split(b'\n.\n')
    assert len(pieces) == 7 and not pieces[-1]
    return [p + b'\n.\n' for p in pieces[:-1]]


def history(c):
    frames = fixtures()
    m = Model()

    def feed(name, i):
        wire = snapshot(i+1, frames[i], 97)
        c.expect('feed '+name, m.feed(name, wire), wire)

    for name in ('build', 'test', 'lint'):
        c.expect('replay '+name, [m.start(name)])
    for name in ('build', 'test'):
        c.expect('join ci '+name, ['join ci '+name])
    c.expect('focus lint', ['focus lint'])
    feed('build', 0)
    feed('build', 1)
    feed('test', 2)
    needle = '界X'.encode()
    # Independently labelled physical spans and wire slice lengths.
    wrap = 'hit 0 build 2 0 9 2 0 6 8 1 0 1'
    wide = 'hit 1 test 1 0 7 1 1 0 3'
    c.expect('find ci', ['matches ci 2 0 2 0', wrap, wide], needle)
    c.expect('excerpt 0', [('excerpt 0 build 2', '界< \n|.X'.encode())])
    c.expect('next', [wrap])
    c.expect('prev', [wide])
    c.expect('forward ci', ['waiting ci'], b'ALT')
    c.expect('forward ci', ['queued lint 1 1 0 4', 'forward ci 2 9 1 7'], needle)
    c.expect('flush', [('tx lint 1', packet(0, needle)), 'committed lint 1 1 12'])
    c.expect('detach build', [('tx build 1', packet(2)), 'closed build 1'])
    c.expect('replay build', [m.start('build')])
    c.expect('hits', [wrap, wide])
    feed('build', 3)
    c.expect('latest ci', ['matches ci 1 0 1 0', 'hit 0 build 3 0 5 1 0 0 3'], b'ALT')
    c.expect('find ci', ['matches ci 2 0 2 0', wrap, wide], needle)
    for i in (4, 5, 0):
        feed('build', i)
    c.expect('hits', ['expired 0 build 2', wide])
    c.expect('next', [wide])
    c.expect('excerpt 0', ['expired 0 build 2'])
    c.expect('show build 2', ['missing build 2'])
    for frame in m.history['build']:
        c.expect('show build '+frame[0].split()[3], [frame])
    c.expect('find ci', ['matches ci 2 0 2 0', 'hit 0 build 4 0 7 1 1 0 3', wide], needle)
    c.expect('find ci 1', ['matches ci 2 1 1 0', 'hit 0 test 1 0 7 1 1 0 3'], needle)
    c.expect('find ci', ['matches ci 2 0 2 0', 'hit 0 build 5 0 3 1 0 0 2',
                         'hit 1 build 5 0 3 1 0 1 3'], b'11')
    c.expect('find ci', ['matches ci 0 0 0 0'], b'1   2')
    c.expect('find ci', ['syntax Literal 264'], b'a'*257)
    c.expect('find ci', ['syntax Utf8 8'], b'\xff')
    print('search 6 pinned snapshots, paired loans, wraps, alternate, overlap and eviction', flush=True)


def monitoring(c):
    m = Model()
    for name in ('build', 'test'):
        c.expect(f'join ci {name}', [f'join ci {name}'])
        c.expect(f'replay {name}', [m.start(name)])
    c.expect('mark ci', ['mark ci 2'])
    c.expect('watch ci all text', ['armed ci 2'], '界X'.encode())
    c.expect('watch ci all text', ['syntax Literal 18'], b'')
    c.expect('leave ci test', ['leave ci test'])
    frames = fixtures()
    for name, i, extras in [
        ('build', 0, []),
        ('build', 1, ['observed ci build 1 2 1']),
        ('build', 1, []),
        ('test', 3, []),
        ('test', 2, ['observed ci test 1 2 0', 'satisfied ci']),
    ]:
        data = snapshot(3, frames[i])
        c.expect('feed '+name, m.feed(name, data) + extras, data)
    c.expect('pending', [])
    c.expect('join ci test', ['join ci test'])
    c.expect('watch ci all exit', ['armed ci 2'])
    c.expect('close test', ['closed test 1'])
    c.expect('replay test', [m.start('test')])
    for name, gen, status, count, remaining in [('test', 2, 7, 2, 1), ('build', 1, 0, 3, 0)]:
        ack = exit_packet(status)
        c.expect('feed '+name, [f'exit {name} {gen} {status}',
            f'observed ci {name} {gen} {count} {remaining}',
            *([] if remaining else ['satisfied ci']),
            (f'tx {name} {gen}', ack), f'closed {name} {gen}'], ack)
        if remaining:
            c.expect('pending', ['waiting ci build'])
    results = ['result build 1 1 0 3 9', 'result test 1 2 7 2 6']
    c.expect('collect ci', [*results, 'collected ci 2 2'])
    delta = ['delta build 0 3 9 1 false',
             f'available build 1 1 3 {len(frames[0])}',
             f'available build 1 2 3 {len(frames[1])}',
             f'available build 1 3 3 {len(frames[1])}', results[0],
             'delta test 1 2 6 1 false',
             f'available test 1 1 3 {len(frames[3])}',
             f'available test 1 2 3 {len(frames[2])}', results[1]]
    c.expect('changes ci', delta)
    c.expect('advance ci', delta)
    c.expect('changes ci', ['delta build 0 0 0 0 false', 'delta test 0 0 0 0 false'])
    c.expect('replay test', [m.start('test')])
    c.expect('watch ci any frame', ['armed ci 2'])
    data = snapshot(1, frames[5])*5
    items = m.feed('test', data)
    c.expect('feed test', items[:1] + ['observed ci test 3 3 1', 'satisfied ci'] + items[1:], data)
    c.expect('changes ci', ['delta build 0 0 0 0 false', 'delta test 1 5 5 0 true',
                            'gap test frame 3 3',
                            *[f'available test 3 {i} 1 {len(frames[5])}' for i in range(4, 8)]])
    c.expect('watch ci any text', ['armed ci 2'], b'zzz')
    c.expect('unwatch ci', ['disarmed ci'])
    c.expect('focus test', ['focus test'])
    c.expect('send', ['queued test 3 1 0 1'], b'X')
    c.expect('writes test', ['deferred test 3 1 9', 'ledger test 0 0 0 0'])
    c.expect('cancel 1', ['cancel test 3 1 withdrawn'])
    c.expect('cancel 1', ['reject'])
    c.expect('writes test', ['ledger test 0 1 0 1', 'receipt test 3 1 withdrawn 0 9'])
    print('watches, checkpoints, exit collection, gap and withdrawal', flush=True)


def interrupted_write(c, root):
    with listener(root, 'build') as sock, attach(c, sock, 'build') as peer:
        c.expect('focus build', ['focus build'])
        payload = b'a'*4088
        c.expect('send', ['queued build 1 1 0 4088'], payload)
        c.expect('send', ['queued build 1 2 0 1'], b'b')
        # One control batch. The next turn permits at most 1024 bytes before
        # close. Compare the actual prefix against both reported offsets.
        c.channel.sendall(record('flush') + record('close build'))
        events(c, 'done', 'done')
        data = drain(peer)
        n = len(data)
        assert 0 < n <= 1024 and data == packet(0, payload)[:n], n
        events(c, f'dropped build 1 1 {n} 4096', 'dropped build 1 2 0 9', 'closed build 1')
        c.expect('writes build', ['ledger build 0 0 2 2', f'receipt build 1 1 dropped {n} 4096',
                                  'receipt build 1 2 dropped 0 9'])
        print('dropped 2 pending writes, peer prefix', n, flush=True)


def boundaries(c):
    for command, fault in [
        ('', 'Verb 0'), ('back ', 'Separator 5'), ('focus', 'Arguments 5'),
        ('show test +1', 'Number 10'), ('resize 1 65536', 'Number 13'),
        ('token 18446744073709551616', 'Number 25'), ('join / docs', 'Group 5'),
        ('poll x', 'Arguments 5'), ('x'*129, 'Header 128'),
    ]:
        c.expect(command, ['syntax '+fault])
    c.expect('poll', ['syntax Payload 5'], b'a')
    c.expect('replay docs', ['open docs 1'])
    full = b'm'*131069+b'\n.\n'
    wire = snapshot(0xffffffff, full)
    model = Model()
    model.start('docs')
    for i in range(0, len(wire), 16000):
        part = wire[i:i+16000]
        c.expect('feed docs', model.feed('docs', part), part)
    c.expect('last docs', [model.history['docs'][-1]])
    c.expect('inspect docs', ['state docs 1 true 1 4294967295 0 0 None'])
    c.expect('close docs', ['closed docs 1'])
    cases = [
        (packet(0, struct.pack('<IQ', 0, 1)+b'xx'), 'frame Tail 13', 0, 12),
        (snapshot(2, b'a\xff\n.\n'), 'frame Utf8 13', 0, 17),
        (snapshot(2, b'x'), 'frame Dot 13', 0, 13),
        (packet(0, b'a')+exit_packet(23), 'frame Interrupted 1', 0, 1),
        (packet(4, b'a'), 'packet ExitLength 4', 8, 0),
        (packet(0, b'abc')+packet(1), 'packet Kind 11', 8, 3),
    ]
    for gen, (data, fault, p, f) in enumerate(cases, 2):
        c.expect('replay docs', [f'open docs {gen}'])
        c.expect('feed docs', ['fault docs '+fault, f'truncated docs {p} {f}',
                               f'closed docs {gen}'], data)
    c.expect('last docs', [model.history['docs'][-1]])
    print('boundary 128 KiB accepted, prior frame survives 6 faults, located syntax', flush=True)


def registry_case(c):
    names = ['build', 'test', 'lint', 'docs', 'alpha', 'gamma', 'delta', 'epsilon']
    c.expect('register build peer4', ['reject'])
    c.expect('register alpha ../tmp', ['syntax Session 15'])
    c.expect('register alpha arbitrary', ['reject'])
    for i, name in enumerate(names):
        if i >= 4:
            c.expect(f'register {name} peer{i}', [f'registered {name} {i}'])
        c.expect('replay '+name, [f'open {name} 1'])
        c.expect(f'token {9+i}', [f'token {9+i} {name}'])
        raw = name.encode()+b'\n.\n'
        c.expect('feed '+name, [(f'frame {name} 1 1 {i}', raw)], snapshot(i, raw))
        c.expect('last '+name, [(f'frame {name} 1 1 {i}', raw)])
    c.expect('register ninth peer7', ['reject'])
    c.expect('register ninth peer8', ['reject'])
    c.expect('retire alpha', ['reject'])
    c.expect('join old alpha', ['join old alpha'])
    c.expect('mark old', ['mark old 1'])
    c.expect('watch old any frame', ['armed old 1'])
    for name in ['test', 'alpha']:
        c.expect('focus '+name, ['focus '+name])
    c.expect('send', ['queued alpha 1 1 0 1'], b'X')
    c.expect('close alpha', ['closed alpha 1'])
    c.expect('retire alpha', ['cancel alpha 1 1 stale', 'focus test', 'retired alpha 4'])
    c.expect('members old', [])
    c.expect('register beta peer4', ['registered beta 4'])
    c.expect('replay beta', ['open beta 2'])
    c.expect('changes old', ['retired old'])
    c.expect('pending', ['retired old alpha'])
    c.expect('token 13', ['stale 13'])
    c.expect('token 21', ['token 21 beta'])
    c.expect('join fresh beta', ['join fresh beta'])
    c.expect('watch fresh any frame', ['armed fresh 1'])
    c.expect('send', ['queued test 1 2 0 1'], b'Y')
    c.expect('flush', [('tx test 1', packet(0, b'Y')), 'committed test 1 2 9'])
    result = c.run('feed beta', snapshot(4, b'beta\n.\n'))
    c.expect('pending', [])
    assert result[0] == ('frame beta 2 1 4', b'beta\n.\n')
    assert result[-2:] == ['observed fresh beta 2 1 0', 'satisfied fresh']
    return result[1:-2]


def watch_oracle(records):
    assert records == ['retired old alpha'], records


def registry(engine, ir):
    with program(engine, ir) as (c, _):
        good = registry_case(c)
    watch_oracle(good)
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        scratch = Path(d)
        for source in HERE.glob('*.vva'):
            text = source.read_text()
            if source.name == 'watch.vva':
                guard = 'if target.key != key {'
                assert text.count(guard) == 1
                text = text.replace(guard, 'if false {')
            (scratch/source.name).write_text(text)
        wrong = compile_ir(scratch/'main.vva', 'slot')
        with program(engine, wrong) as (c, _):
            bad = registry_case(c)
    try:
        watch_oracle(bad)
    except AssertionError:
        assert bad == ['observed old beta 2 1 0', 'satisfied old'], bad
    else:
        raise AssertionError('watch mutant survived')
    print('8 sources, old watch', good, 'slot mutant rejected', bad, 'fresh fired twice', flush=True)


def borrowed(engine):
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        scratch = Path(d)
        (scratch/'readers.vva').write_bytes((HERE/'readers.vva').read_bytes())
        twin = scratch/'main.vva'
        text = (HERE/'fixtures/subscriber.vva').read_text()
        twin.write_text(text)
        ir = compile_ir(twin, 'subscriber')
        result = sp.run([COMPILER, 'run', ir, '--engine', engine, '--grant', 'out'],
                        capture_output=True, timeout=30, check=True)
        assert result.stdout == b'42 ready 7\n'
        assert text.count('lookup(&a,') == 1
        twin.write_text(text.replace('lookup(&a,', 'lookup(&b,'))
        probe = sp.run([COMPILER, 'check', twin], capture_output=True, timeout=30)
        error = probe.stderr + probe.stdout
        assert probe.returncode and b'E_BRAND foreign arena handle' in error, error
        print('subscriber 42 ready 7, foreign rejected', error.splitlines()[0].decode(), flush=True)


SAMPLE = ('brand-local', 'viewer-boundary', 'brand-foreign')
STAGES = (
    'replay',  # 1
    'workspace',  # 2
    'live',  # 3
    'history',  # 4
    'borrowed',  # 5
    'separate',  # 6
    'fair',  # 7
    'journal',  # 8
    'restart',  # 9
    'integration',  # 10
    'cursors',  # 11
    'ranges',  # 12
    'paging',  # 13
    'deliveries',  # 14
    'epochs',  # 15
    'gaps',  # 16
    'filters',  # 17
    'paired',  # 18
    'contention',  # 19
    'cuts',  # 20
    'limits',  # 21
    'recording',  # 22
    'reattach',  # 23
    'chunks',  # 24
    'worst',  # 25
    'inventory',  # 26
    'identity',  # 27
    'slices',  # 28
    'windows',  # 29
    'policies',  # 30
    'paused',  # 31
    'receipts',  # 32
    'scans',  # 33
    'sealed',  # 34
    'obligations',  # 35
    'compaction',  # 36
    'retirement',  # 37
    'resumed',  # 38
    'exhaustion',  # 39
    'frozen',  # 40
    'retry_export',  # 41
    'project',  # 42
    'chosen',  # 43
    'paths',  # 44
    'join',  # 45
    'late',  # 46
    'spans',  # 47
    'scale',  # 48
    'phases',  # 49
    'reduced',  # 50
    'prediction',  # 51
)


def account(expected, completed):
    missing = set(expected) - set(completed)
    extra = set(completed) - set(expected)
    if missing or extra or len(completed) != len(expected):
        raise AssertionError((missing, extra, completed))


def scope(stage, through):
    return SAMPLE + (STAGES[:through] if through else (STAGES[stage - 1],))


def inventory():
    assert len(set(SAMPLE + STAGES)) == 3 + len(STAGES)
    full = scope(None, len(STAGES))
    # Freeze the public checkpoint order independently of the selector.
    assert full == tuple("""
        brand-local viewer-boundary brand-foreign
        replay workspace live history borrowed separate fair journal restart integration
        cursors ranges paging deliveries epochs gaps filters paired contention cuts
        limits recording reattach chunks worst inventory identity slices windows policies
        paused receipts scans sealed obligations compaction retirement resumed exhaustion
        frozen
        retry_export
        project
        chosen
        paths
        join
        late
        spans
        scale
        phases
        reduced
        prediction
    """.split())
    for n, name in enumerate(STAGES, 1):
        assert scope(n, None) == SAMPLE + (name,)
        assert scope(None, n) == SAMPLE + STAGES[:n]
    try:
        account(full, full[:-1])
    except AssertionError as exc:
        assert exc.args[0][:2] == ({STAGES[-1]}, set())
    else:
        raise AssertionError('missing case counted')


def run_case(name, engine):
    if name == 'brand-local':
        brand_local(engine)
    elif name == 'viewer-boundary':
        fixtures()
    elif name == 'brand-foreign':
        brand_foreign()
    elif name == 'replay':
        ir = compile_ir(HERE/'main.vva', 'hub')
        with program(engine, ir) as (c, root):
            replay(c)
        with program(engine, ir) as (c, root):
            boundaries(c)
    elif name == 'workspace':
        ir = compile_ir(HERE/'main.vva', 'hub')
        with program(engine, ir) as (c, root):
            workspace(c)
    elif name == 'live':
        ir = compile_ir(HERE/'main.vva', 'hub')
        with program(engine, ir) as (c, root):
            live(c, root)
        mutation(engine, ir)
    elif name == 'history':
        ir = compile_ir(HERE/'main.vva', 'hub')
        from pty_check import ptys
        with program(engine, ir) as (c, root):
            history(c)
        with program(engine, ir) as (c, root):
            monitoring(c)
        with program(engine, ir) as (c, root):
            interrupted_write(c, root)
        ptys(engine, ir)
    elif name == 'borrowed':
        ir = compile_ir(HERE/'main.vva', 'hub')
        borrowed(engine)
        registry(engine, ir)
    elif name == 'separate':
        from sink_check import separate
        separate(engine)
    elif name == 'fair':
        ir = compile_ir(HERE/'main.vva', 'hub')
        from fair_check import fair
        fair(engine, ir)
    elif name == 'journal':
        from journal_check import journal
        journal(engine)
    elif name == 'restart':
        from restart_check import restart
        restart(engine)
    elif name == 'integration':
        ir = compile_ir(HERE/'main.vva', 'hub')
        from mill_check import integration
        integration(engine, ir)
    elif name == 'cursors':
        from journal_check import cursors
        cursors(engine)
    elif name == 'ranges':
        from journal_check import ranges
        ranges(engine)
    elif name == 'paging':
        from journal_check import paging
        paging(engine)
    elif name == 'deliveries':
        from delivery_check import deliveries
        deliveries(engine)
    elif name == 'epochs':
        from delivery_check import epochs
        epochs(engine)
    elif name == 'gaps':
        from delivery_check import gaps
        gaps(engine)
    elif name == 'filters':
        from delivery_check import filters
        filters(engine)
    elif name == 'paired':
        from delivery_check import paired
        paired(engine)
    elif name == 'contention':
        from recovery_check import contention
        contention(engine)
    elif name == 'cuts':
        from recovery_check import cuts
        cuts(engine)
    elif name == 'limits':
        from flow_check import limits
        limits(engine)
    elif name == 'recording':
        from cast_check import recording
        recording(engine)
    elif name == 'reattach':
        from mill_check import reattach
        reattach(engine)
    elif name == 'chunks':
        from delivery_check import chunks
        chunks(engine)
    elif name == 'worst':
        from fair_check import worst
        worst(engine)
    elif name == 'inventory':
        inventory()
    elif name == 'identity':
        from byte_check import identity
        identity(engine)
    elif name == 'slices':
        from byte_check import slices
        slices(engine)
    elif name == 'windows':
        from window_check import windows
        windows(engine)
    elif name == 'policies':
        from byte_check import policies
        policies(engine)
    elif name == 'paused':
        from byte_check import paused
        paused(engine)
    elif name == 'receipts':
        from byte_check import receipts
        receipts(engine)
    elif name == 'scans':
        from scan_check import scans
        scans(engine)
    elif name == 'sealed':
        from byte_check import sealed
        sealed(engine)
    elif name == 'obligations':
        from byte_check import obligations
        obligations(engine)
    elif name == 'compaction':
        from byte_check import compaction
        compaction(engine)
    elif name == 'retirement':
        from retire_check import retirement
        retirement(engine)
    elif name == 'resumed':
        from byte_check import resumed
        resumed(engine)
    elif name == 'exhaustion':
        from byte_check import exhaustion
        exhaustion(engine)
    elif name == 'frozen':
        from freeze_check import frozen
        frozen(engine)
    elif name == 'retry_export':
        from freeze_check import retry_export
        retry_export(engine)
    elif name == 'project':
        from specimen_check import project
        project(engine)
    elif name == 'chosen':
        from specimen_check import chosen
        chosen(engine)
    elif name == 'paths':
        from specimen_check import paths
        paths(engine)
    elif name == 'join':
        from specimen_check import join
        join(engine)
    elif name == 'late':
        from specimen_check import late
        late(engine)
    elif name == 'spans':
        from specimen_check import spans
        spans(engine)
    elif name == 'scale':
        from specimen_check import scale
        scale(engine)
    elif name == 'phases':
        from specimen_check import phases
        phases(engine)
    elif name == 'reduced':
        from specimen_check import reduced
        reduced(engine)
    elif name == 'prediction':
        from specimen_check import prediction
        prediction(engine)
    else:
        raise AssertionError(name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', choices=['interpreter', 'native'])
    mode = parser.add_mutually_exclusive_group(required=True)
    for flag in ('--stage', '--through'):
        mode.add_argument(flag, type=int, choices=range(1, len(STAGES) + 1))
    args = parser.parse_args()
    expected = scope(args.stage, args.through)
    completed = []
    try:
        TARGET.mkdir(exist_ok=True)
        for name in expected:
            run_case(name, args.engine)
            completed.append(name)
        account(expected, completed)
    except Exception as exc:
        print(args.engine, 'expected', expected, 'completed', completed,
              'results', len(completed), 'failed', repr(exc)[:240], flush=True)
        raise
    print(args.engine, 'expected', expected, 'completed', completed,
          'results', len(completed), 'complete')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('enable assertions')
    main()
