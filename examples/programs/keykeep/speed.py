"""A deterministic rotation of eight operation mixes, one client per mix."""
import hashlib
import os
import subprocess
import time

from fixtures import frame, packet


def batches():
    for cycle in range(25):
        # Alternate values and keys across cycles without growing the working set.
        value = str(cycle).encode()
        key = b't' + str(cycle % 4).encode()
        groups = [
            ('strings', b'SET ' + key + b' ' + value + b'\r\nGET ' + key + b'\r\n'),
            ('counters', b'INCR count\r\nDECR count\r\n'),
            ('expiry', b'EXPIRE count 20\r\nTTL count\r\n'),
            ('list', b'LPUSH q item\r\nRPOP q\r\n'),
            ('hash', b'HINCRBY h f 1\r\nHGET h f\r\n'),
            ('sorted', b'ZADD z ' + value + b' m\r\nZRANK z m\r\n'),
            ('binary', frame('SET', 'b', b'\0\xff' + value) + frame('GET', 'b')),
            ('transaction', b'MULTI\r\nINCR tx\r\nGET tx\r\nEXEC\r\n'),
        ]
        for index, (label, unit) in enumerate(groups):
            repetitions = 250 if label == 'transaction' else 500
            yield label, packet(index + 1, unit * repetitions)


def measure(command, model, work, run, compare):
    labels, packets = zip(*batches())
    script = b''.join(packets)
    if len(labels) != 200:
        raise ValueError('expected 200 packets')
    expected = work / 'speed.expected'
    expected.write_bytes(run([model], script))
    timed = command.copy()
    timed[2] = command[2].with_name('timed.vva')
    timed.extend(['--grant', 'clock', '--grant', 'err'])
    print(f'200000 commands, script SHA256 {hashlib.sha256(script).hexdigest()}, '
          f'expected {expected.stat().st_size} bytes', flush=True)
    start = time.monotonic()
    result = subprocess.run(timed, input=script, capture_output=True,
                            timeout=int(os.getenv('KEYKEEP_SPEED_TIMEOUT', '10800')))
    elapsed = time.monotonic() - start
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors='replace'))
    compare('mixed commands', expected.read_bytes(), result.stdout)
    nanos = [int(line) for line in result.stderr.splitlines()]
    if len(nanos) != len(labels) or min(nanos) <= 0:
        raise ValueError('incomplete packet times')
    totals = {}
    for label, duration in zip(labels, nanos):
        totals[label] = totals.get(label, 0) + duration
    print(f'{command[4]} mixed feed {sum(nanos)/1e9:.6f}s, wall {elapsed:.6f}s, '
          f'{len(result.stdout)} reply bytes, SHA256 {hashlib.sha256(result.stdout).hexdigest()}')
    for label, duration in sorted(totals.items(), key=lambda item: -item[1]):
        print(f'{command[4]} {label} 25000 commands {duration/1e9:.6f}s')
    print(f'{command[4]} speed 200000/200000 complete', flush=True)
