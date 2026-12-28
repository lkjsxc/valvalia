"""Observe only a child built from the scan entry, outside compiler startup."""
import itertools
from pathlib import Path
import struct
import subprocess as sp
import tempfile
import time

from check import COMPILER, HERE, TARGET


def example(n):
    starts = (0, n//3)
    rows = [0 if i % 19 == 3 else 3+i%131070 for i in range(n)]
    data = struct.pack(f'<{n+2}I', *starts, *rows)
    expected = bytearray()
    for start in starts:
        values = list(itertools.accumulate(rows[start:]))
        values.append(next((i+1 for i in range(start, n) if not rows[i]), 0))
        expected.extend(struct.pack(f'<{len(values)}Q', *values))
    return data, expected


def observe(binary, root, sample=None):
    data, expected = sample or example(65536)
    with (root/'input').open('w+b') as source, (root/'result').open('w+b') as result:
        source.write(data)
        for _ in range(8):
            source.seek(0)
            result.seek(0)
            result.truncate()
            p = sp.Popen([binary], stdin=source, stdout=result)
            tasks = Path(f'/proc/{p.pid}/task')
            deadline = time.monotonic()+15
            tids = []
            try:
                while p.poll() is None and time.monotonic() < deadline:
                    try:
                        seen = [t.name for t in tasks.iterdir()]
                    except FileNotFoundError:
                        break
                    if len(seen) > 1:
                        tids = seen
                        break
                assert p.wait(15) == 0
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
            result.seek(0)
            assert result.read() == expected
            if tids:
                print('native scan child', p.pid, 'tasks', tids, flush=True)
                return
    raise AssertionError('second native task not observed')


def scans(engine):
    source = HERE/'scan.vva'
    data, expected = example(257)
    with tempfile.TemporaryDirectory(dir=TARGET) as d:
        root = Path(d)
        for width in (1, 2):
            grants = ['--grant', 'input', '--grant', 'out', '--grant', f'threads={width}']
            result = sp.run([COMPILER, 'run', source, '--engine', engine, *grants],
                            input=data, capture_output=True, timeout=100)
            assert result.returncode == 0, result.stderr
            assert result.stdout == expected
        if engine == 'native':
            binary = root/'scan'
            sp.run([COMPILER, 'build', source, *grants, '-o', binary], check=True, timeout=100)
            observe(binary, root)
        wrong = root/'overlap.vva'
        text = source.read_text()
        assert text.count('scan(table, b, right)') == 1
        wrong.write_text(text.replace('scan(table, b, right)', 'scan(table, b, left)'))
        probe = sp.run([COMPILER, 'check', wrong], capture_output=True, timeout=60)
        assert probe.returncode and b'overlap.vva:39:48: E_BORROW left.* conflicts with exclusive borrow' in probe.stderr, probe.stderr
    print('257 frames, cumulative lengths and absolute first gaps, widths 1 and 2, overlap refused')
