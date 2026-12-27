"""Drive one Linux PTY through three clients and compare the session with Rust avt."""
import codecs
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import sys
import tempfile

EXAMPLES = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXAMPLES))
from abduco import check as session
sys.path.insert(0, str(EXAMPLES / 'avt'))
import check_screen as avt

CONTENT, ATTACH, DETACH, RESIZE, EXIT = range(5)
MAX = 4088


def send(sock, kind, data=b''):
    sock.sendall(struct.pack('<II', kind, len(data)) + data)


def read(sock, n):
    data = bytearray()
    while len(data) < n:
        part = sock.recv(n - len(data))
        assert part, (n, data)
        data.extend(part)
    return bytes(data)


def packet(sock, kind):
    tag, size = struct.unpack('<II', read(sock, 8))
    assert tag == kind and 0 < size <= MAX, (tag, size)
    return read(sock, size)


def frame(sock):
    body = packet(sock, CONTENT)
    consumed, length = struct.unpack('<IQ', body[:12])
    data = bytearray(body[12:])
    while len(data) < length:
        data.extend(packet(sock, CONTENT))
    assert len(data) == length and data.endswith(b'\n.\n')
    return consumed, bytes(data[:-3])


def connect(sock, work):
    sock.settimeout(session.TIMEOUT)
    sock.connect(str(work/'room'))
    send(sock, ATTACH, bytes(4))


def acknowledge(sock, code):
    status = packet(sock, EXIT)
    assert status == struct.pack('<I', code)
    send(sock, EXIT, status)


def detached(work, engine, rust):
    # EOF and the final replacement happen before the first connection.
    work.mkdir()
    command = [sys.executable, '-I', '-S', '-c', r"import os; os.write(1, b'done\xe2\x82')"]
    with session.server(work, engine, '-n', command, False) as host:
        total = 0
        while total < 6:
            host.expect(b'V')
            total += int.from_bytes(read(host.control, 4), 'little')
        assert total == 6
        host.expect(b'E\x00')
        with socket.socket(socket.AF_UNIX) as sock:
            connect(sock, work)
            send(sock, RESIZE, struct.pack('<HH', 3, 8))
            host.resize((3, 8))
            n, snapshot = frame(sock)
            assert n == 0
            acknowledge(sock, 0)
    expected = avt.frames(avt.run([rust], 'done\ufffd'.encode() + b'\xff8x3\xfc'), range(2))
    avt.compare('detached EOF', expected[-1], snapshot)


def exercise(work, engine, rust, wrong):
    work.mkdir()
    command = [sys.executable, '-I', '-S', session.HERE/'child.py', work/'pid',
               sys.executable, '-I', '-S', session.HERE/'viewer_child.py']
    decoder = codecs.getincrementaldecoder('utf8')('replace')
    records, observed = [], []

    def record(action, data):
        records.append(action)
        observed.append(data)

    def resize(sock, cols, rows):
        send(sock, RESIZE, struct.pack('<HH', rows, cols))
        host.resize((rows, cols))
        n, snapshot = frame(sock)
        assert n == 0
        record(f'{cols}x{rows}'.encode() + b'\xfc', snapshot)

    def attach(sock, cols, rows):
        connect(sock, work)
        resize(sock, cols, rows)

    def detach(sock):
        send(sock, DETACH)
        host.expect(b'D')
        assert child.exists()

    # PTY reads can split anywhere. Replay their actual boundaries and the
    # expected output bytes in Rust, retaining the decoder between clients.
    def output(sock, data):
        while data:
            if sock is None:
                host.expect(b'V')
                n, snapshot = int.from_bytes(read(host.control, 4), 'little'), None
            else:
                n, snapshot = frame(sock)
            assert 0 < n <= len(data), (n, data)
            record(decoder.decode(data[:n]).encode() + b'\xff', snapshot)
            data = data[n:]

    with session.server(work, engine, '-c', command, False) as host:
        with socket.socket(socket.AF_UNIX) as sock:
            attach(sock, 8, 3)
            output(sock, b'one\r\ntwo\r\nthree\r\nfour\r\nfive\r\nabcdef\x1b[31')
            child = Path('/proc', (work/'pid').read_text().strip())
            detach(sock)
        os.write(host.master, b'away\n')
        output(None, b';1mR\x1b[4')
        resume = len(records)
        with socket.socket(socket.AF_UNIX) as sock:
            attach(sock, 5, 4)
            send(sock, CONTENT, b'underline\n')
            output(sock, b'mU\xf0\x9f')
            detach(sock)
        os.write(host.master, b'next\n')
        output(None, b'\x99')
        with socket.socket(socket.AF_UNIX) as sock:
            attach(sock, 7, 3)
            send(sock, CONTENT, b'finish\n')
            output(sock, b'\x82Z\x1b[0m')
            resize(sock, 80, 26)
            assert len(observed[-1]) > MAX
            send(sock, CONTENT, b'size\n')
            output(sock, b'26x80')
            assert child.exists()
            send(sock, CONTENT, b'exit\n')
            output(sock, b'\xff!\xe2\x82')
            host.expect(b'E\x25')
            assert not child.exists()
            n, snapshot = frame(sock)
            assert n == 0
            record(decoder.decode(b'', final=True).encode() + b'\xff', snapshot)
            acknowledge(sock, 37)

    expected = avt.frames(avt.run([rust], b''.join(records)), records)
    for i, (action, a, b) in enumerate(zip(records, expected, observed, strict=True)):
        if wrong and i == resume:
            fresh, = avt.frames(avt.run([rust], action), [action])
            assert fresh != a
            avt.compare('reset on reattach', fresh, b)
            return 'rejected reset on first reattach'
        if b is not None:
            avt.compare(f'frame {i} after {action!r}', a, b)
    return f'{len(records) - observed.count(None)} frames matched Rust across three clients'


def check(compiler, repo, archive, tmp):
    rust = avt.reference(repo, archive, tmp)
    for wrong in (False, True):
        work = tmp / ('reset' if wrong else 'session')
        work.mkdir()
        source = EXAMPLES/'session_viewer.vva'
        if wrong:
            (work/'abduco').mkdir()
            shutil.copy(session.HERE/'session.vva', work/'abduco')
            (work/'avt').mkdir()
            for module in ('ansi', 'buffer', 'width', 'terminal', 'snapshot'):
                shutil.copy(avt.HERE/f'{module}.vva', work/'avt')
            text = source.read_text()
            at = 'self.term.resize(cols, rows);'
            assert text.count(at) == 1
            source = work/'session_viewer.vva'
            source.write_text(text.replace(at, 'self.term = Terminal::new(8, 3, 4); '
                                           'self.suffix.clear(); ' + at))
        ir = work/'server.vvair'
        subprocess.run([compiler, 'ir', source, '-o', ir], check=True)
        subprocess.run([compiler, 'build', ir, '-o', work/'server'], check=True)
        for name, engine in [('native', [work/'server']),
                             ('interpreter', [compiler, 'run', ir, '--engine', 'interpreter', '--'])]:
            if not wrong:
                detached(work/(name + '-detached'), engine, rust)
                print(name, 'detached EOF matched Rust', flush=True)
            print(name, exercise(work/name, engine, rust, wrong), flush=True)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('enable Python assertions')
    if len(sys.argv) != 4:
        raise SystemExit('usage: python3 check_viewer.py VALVALIA AVT_GIT_TREE UNICODE_WIDTH_CRATE')
    with tempfile.TemporaryDirectory() as directory:
        check(*[Path(arg).resolve() for arg in sys.argv[1:]], Path(directory))
    print('complete, one child and one reap in each of six sessions')
