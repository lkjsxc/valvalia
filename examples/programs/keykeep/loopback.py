"""Two real TCP clients, synchronized only between scheduled turns."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import select
import signal
import socket
import subprocess
import threading

from fixtures import frame, packet


def schedule(conflict):
    # Dict entries in a single turn may run concurrently. Only independent
    # requests or reads of already live keys share a turn.
    blob = frame('SET', 'blob', b'\x00\r\n\xff' * 1250)
    yield {1: b'SET counter 10\r\n' + blob[:-3]}
    yield {2: b'GET blob\r\nINCR counter\r\n'}
    yield {1: blob[-3:] + b'WATCH blob\r\nWATCH counter\r\nMULTI\r\nINCRBY counter 5\r\nGET counter\r\n'}
    update = {2: b'INCR counter\r\n'}
    execute = {1: b'EXEC\r\nGET counter\r\n'}
    yield from ([update, execute] if conflict else [execute, update])
    yield {1: b'GET counter\r\nGET blob\r\n', 2: b'GET blob\r\nGET counter\r\n'}
    # Expiry during EXEC changes the first of the two watched versions.
    yield {2: b'EXPIRE blob 3\r\nWATCH blob\r\nWATCH counter\r\nMULTI\r\nDEL counter\r\n'}
    yield {1: b'TIME 3\r\n'}
    yield {2: b'EXEC\r\nTRACE\r\nGET counter\r\n'}
    # Deliver the final error after a half-close, then keep using the peer.
    yield {1: b'GET counter\r\nSET truncated'}
    yield {1: b''}
    yield {2: b'INCR counter\r\nGET counter\r\n'}
    yield {2: b''}


def expected(model, conflict, run, compare):
    # Differences of consecutive Rust transcripts attribute replies to one
    # client without decoding the wire format in the harness.
    script = previous = b''
    turns = []
    for group in schedule(conflict):
        turn = {}
        for client, data in group.items():
            script += packet(client, data)
            full = run([model], script, timeout=10)
            compare('sequential prefix', previous, full[:len(previous)])
            turn[client] = data, full[len(previous):]
            previous = full
        turns.append(turn)
    return turns


def exchange(sock, data, size):
    if data:
        sock.sendall(data)
    else:
        sock.shutdown(socket.SHUT_WR)
    reply = bytearray()
    while len(reply) < size:
        part = sock.recv(size - len(reply))
        if not part:
            break
        reply.extend(part)
    if not data and sock.recv(1):
        raise ValueError('extra reply at EOF')
    return bytes(reply)


def drive(port, turns, compare):
    step = threading.Barrier(2, timeout=15)

    def client(index):
        with socket.create_connection(('127.0.0.1', port), timeout=15) as sock:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            stream = bytearray()
            for number, turn in enumerate(turns):
                step.wait()
                if index in turn:
                    data, want = turn[index]
                    got = exchange(sock, data, len(want))
                    compare(f'client {index} turn {number}', want, got)
                    stream.extend(got)
            return bytes(stream)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(client, index) for index in (1, 2)]
        return [f.result() for f in futures]


def check(compiler, engine, model, work, run, compare):
    cmd = [compiler, 'run', Path(__file__).with_name('socket.vva'), '--engine', engine,
           '--grant', 'listener=127.0.0.1:0', '--grant', 'ready', '--grant', 'clock',
           '--grant', 'out', '--grant', 'threads=2']
    for conflict in (True, False):
        name = 'abort' if conflict else 'commit'
        turns = expected(model, conflict, run, compare)
        decision = next(t[1][1] for t in turns if 1 in t and t[1][0].startswith(b'EXEC'))
        if not decision.startswith(b'*-1\r\n' if conflict else b'*2\r\n'):
            raise ValueError(f'{name} did not exercise the expected EXEC outcome')
        paths = [work / f'{name}-{i}.expected' for i in (1, 2)]
        for index, path in enumerate(paths, 1):
            path.write_bytes(b''.join(t[index][1] for t in turns if index in t))
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL,
                              start_new_session=True) as proc:
            try:
                if not select.select([proc.stdout], [], [], 35)[0]:
                    raise TimeoutError('waiting for listening port')
                port = int(proc.stdout.readline(8))
                streams = drive(port, turns, compare)
                if proc.wait(timeout=10) != 0 or proc.stdout.read():
                    raise ValueError('server exit or unexpected stdout')
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
        for path, stream in zip(paths, streams):
            compare(path.name, path.read_bytes(), stream)
        print(f'{engine} loopback {name}, {len(turns)} turns, client bytes '
              f'{len(streams[0])} and {len(streams[1])}, EXEC {decision!r}')
