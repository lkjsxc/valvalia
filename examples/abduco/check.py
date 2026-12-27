"""Linux differential test. Run from the repository root with Python 3.11+."""
import array
import contextlib
import ctypes
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import select
import signal
import socket
import struct
import subprocess as sp
import sys
import tempfile
import termios
import time

HERE = Path(__file__).resolve().parent
PIN = {
    'abduco.c': '2dfc1d21b3471fb61f5f8e5f052158e96728e33e1bebb054f3f9357c72664702',
    'client.c': '5992c542691fca76f5c7ba0468774fce3cdd5084163ab9bc7a6212966f047827',
    'server.c': 'f523fdb2eb683b6133fcc5d38f8147736d71ed6d13e5847f2161a4c3e2c9630d',
    'debug.c': 'c7c56b71aaa6e2be06eb18a65af38c151b56630304fb3e0aa1809e64067e23b2',
    'config.def.h': 'b873fb61a59273a17114028c392f03299f1e4cb5865ce38d95b5dc6f91444e5e',
}
SIZE = (28, 91)
TIMEOUT = 15
INTRO = b'\033[?1049h\033[H'
OUTRO = b'\033[?25h\033[?1049l'
CASES = {
    'true': (['/bin/true'], 0, b''),
    'false': (['/bin/false'], 1, b''),
    'exit': (['/bin/sh', '-c', 'exit 42'], 42, b''),
    'awk': (['/usr/bin/awk', 'BEGIN {for(i=1;i<=1000;i++) print i}'], 0,
            b''.join(f'{i}\r\n'.encode() for i in range(1, 1001))),
}


def build_original(source, work):
    for name, digest in PIN.items():
        data = (source / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest, name
        (work / ('config.h' if name == 'config.def.h' else name)).write_bytes(data)
    sp.run(['cc', '-std=c99', '-D_POSIX_C_SOURCE=200809L', '-D_XOPEN_SOURCE=700',
            '-DNDEBUG', '-DVERSION="0.6"', 'abduco.c', '-lutil', '-o', 'abduco'],
           cwd=work, check=True)


def until(predicate):
    end = time.monotonic() + TIMEOUT
    while not predicate():
        if time.monotonic() >= end:
            raise TimeoutError(predicate)
        time.sleep(.01)


@contextlib.contextmanager
def terminal(size):
    master, slave = os.openpty()
    try:
        with os.fdopen(slave, 'r+b', buffering=0) as tty:
            attrs = termios.tcgetattr(tty)
            attrs[0] = termios.ICRNL
            attrs[1] = termios.OPOST | termios.ONLCR
            attrs[3] = termios.ICANON | termios.ISIG
            termios.tcsetattr(tty, termios.TCSANOW, attrs)
            termios.tcsetwinsize(tty, size)
            yield master, tty
    finally:
        os.close(master)


@dataclass
class Host:
    control: socket.socket
    master: int

    def expect(self, message):
        data = b''
        while len(data) < len(message):
            part = self.control.recv(len(message) - len(data))
            assert part, (message, data)
            data += part
        assert data == message, (message, data)

    def resize(self, size):
        self.expect(b'R' + struct.pack('<HH', *size))
        termios.tcsetwinsize(self.master, size)
        self.control.sendall(b'R')


def client(work, mode, command, host=None, stage='', wrong=False):
    size = (42, 109) if stage == 'second' else SIZE
    with terminal(size) as (master, slave):
        original = termios.tcgetattr(slave)
        p = sp.Popen([work/'abduco', mode, './room', *command], cwd=work,
                     stdin=slave, stdout=slave, stderr=slave,
                     env={'POSIXLY_CORRECT': '1', 'PATH': '/usr/bin:/bin'})
        transcript = bytearray()

        def read_to(marker):
            while marker not in transcript:
                assert select.select([master], [], [], TIMEOUT)[0], (stage, transcript)
                transcript.extend(os.read(master, 8192))

        try:
            if mode != '-n':
                read_to(INTRO)
                if host:
                    host.resize(size)
            if stage == 'first':
                read_to(b'Start\r\n')
                assert termios.tcgetattr(slave) != original
                os.write(master, b'size\n')
                read_to(b'size 28x91\r\n')
                resized = (35, 103)
                termios.tcsetwinsize(slave, resized)
                os.kill(p.pid, signal.SIGWINCH)
                if host:
                    host.resize(resized)
                read_to(b'resized 35x103\r\n')
                os.write(master, b'\x1c')
            elif stage == 'second':
                os.write(master, b'continue\n')
                if not wrong:
                    read_to(b'continue 42x109\r\n')
            p.wait(TIMEOUT)
            while select.select([master], [], [], 0)[0]:
                transcript.extend(os.read(master, 8192))
            assert termios.tcgetattr(slave) == original
            if mode != '-n':
                assert transcript.startswith(INTRO) and OUTRO in transcript
            return p.returncode, bytes(transcript)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()


@contextlib.contextmanager
def server(work, engine, mode, command, wrong):
    if not engine:
        yield None
        return
    with socket.socket(socket.AF_UNIX) as listener, terminal(SIZE) as (host_master, slave):
        listener.bind(str(work/'host'))
        listener.listen(1)
        listener.settimeout(TIMEOUT)
        p = sp.Popen([*engine, work/'host', work/'room', mode, *command], cwd=work,
                     stderr=sp.PIPE)
        try:
            host, _ = listener.accept()
            with host:
                host.settimeout(TIMEOUT)
                rights = array.array('i', [host_master, slave.fileno()])
                host.sendmsg([b'P'], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, rights)])
                slave.close()  # The child must hold the last reference for EOF.
                yield Host(host, host_master)
                p.wait(TIMEOUT)
                assert host.recv(1) == b''
                if wrong:
                    diagnostic = p.stderr.read()
                    assert p.returncode != 0 and b'session lost child' in diagnostic, diagnostic
                else:
                    assert p.returncode == 0, p.stderr.read()
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
                print(p.stderr.read().decode(), file=sys.stderr)
            p.stderr.close()


def run(work, engine, mode, name, wrong=False):
    actions, code, output = CASES.get(name, ([], 37, b''))
    command = [sys.executable, '-I', '-S', HERE/'child.py', work/'pid', *actions]
    detached = mode == '-n'
    seen = []

    def dead():
        return not Path('/proc', (work/'pid').read_text().strip()).exists()

    def reaped():
        if host:
            host.expect(b'E' + bytes([code]))
        else:
            until(lambda: (work/'room').stat().st_mode & 0o010)
        assert dead()

    with server(work, engine, mode, command, wrong) as host:
        create = [] if engine else command
        if mode == '-n':
            if not engine:
                assert client(work, mode, create) == (0, b'')
            reaped()
            mode, create = '-a', []
        elif engine:
            mode = '-a'
        if name == 'resume':
            seen.append(client(work, mode, create, host, 'first'))
            assert seen[0][0] == 0 and b'detached' in seen[0][1]
            if host:
                host.expect(b'D')
            else:
                until(lambda: not (work/'room').stat().st_mode & 0o100)
            assert dead() == wrong
            seen.append(client(work, '-a', [], host, 'second', wrong))
        else:
            seen.append(client(work, mode, create, host))
            assert seen[-1][1].split(OUTRO)[0] == INTRO + (b'' if detached else output)
        if host and not wrong and not detached:
            reaped()
        if not wrong:
            assert seen[-1][0] == code and dead(), seen
    if not engine:
        # This test process adopts only the original double-forked server.
        def collect():
            pid, status = os.waitpid(-1, os.WNOHANG)
            if pid:
                assert os.waitstatus_to_exitcode(status) == 0
            return pid
        until(collect)
    for path in ('room', 'pid', 'host'):
        (work/path).unlink(missing_ok=True)
    return seen


def main(compiler, source, work):
    build_original(source, work)
    cases = [(mode, name) for name in CASES for mode in ('-c', '-n')] + [('-c', 'resume')]
    reference = {}
    for mode, name in cases:
        reference[mode, name] = run(work, [], mode, name)
    print('abduco 9/9, resumed session', reference['-c', 'resume'], flush=True)
    for wrong in (False, True):
        text = (HERE/'session.vva').read_text()
        if wrong:
            at = '    resize(session, &bytes[..4]);'
            assert text.count(at) == 1
            text = text.replace(at, at + '\n    let _client_child = session.child.take();')
        (work/'server.vva').write_text(text)
        sp.run([compiler, 'ir', work/'server.vva', '-o', work/'server.vvair'], check=True)
        sp.run([compiler, 'build', work/'server.vvair', '-o', work/'server'], check=True)
        for route in ('native', 'interpreter'):
            engine = ([work/'server'] if route == 'native' else
                      [compiler, 'run', work/'server.vvair', '--engine', route, '--'])
            for mode, name in (cases[-1:] if wrong else cases):
                got = run(work, engine, mode, name, wrong)
                expected = reference[mode, name]
                if wrong:
                    assert got[0] == expected[0] and got[1] != expected[1]
                    assert b'continue' not in got[1][1] and got[1][0] != 37, got
                else:
                    assert got == expected, (name, got, expected)
            print(route, 'wrong owner rejected' if wrong else '9/9', flush=True)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('enable Python assertions')
    # Adopt the original double-forked server so every session can be reaped here.
    assert ctypes.CDLL(None).prctl(36, 1, 0, 0, 0) == 0
    try:
        with tempfile.TemporaryDirectory() as directory:
            main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]), Path(directory))
        print('18 matching sessions and 2 rejected wrong owners, complete')
    finally:
        # On failure the adopted server may still be waiting for another client.
        while children := Path('/proc/thread-self/children').read_text().split():
            for child in children:
                os.kill(int(child), signal.SIGKILL)
                os.waitpid(int(child), 0)
