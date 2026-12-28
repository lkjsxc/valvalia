"""Optional Linux check for two simultaneous native tasks in a built image."""
import subprocess
import tempfile
import time
from pathlib import Path

from check import COMPILER, HERE, TARGET, call, triple


def observe(work):
    program = work / 'observed'
    call([COMPILER, 'build', HERE / 'main.vva', '--grant', 'input', '--grant', 'out',
          '--grant', 'threads=2', '-o', program])
    # Keep both workers busy long enough for the OS observation. No stdin
    # from a live user, no dependence on the order in which workers finish.
    case = triple('T', 'ak' * 300, 'xk' * 300, 'yk' * 300)
    (work / 'in').write_bytes((case.encode() + b'\n') * 4)
    peak = 0
    with (work / 'in').open('rb') as source, (work / 'out').open('wb') as answer:
        child = subprocess.Popen([program], stdin=source, stdout=answer)
        try:
            tasks = Path(f'/proc/{child.pid}/task')
            end = time.monotonic() + 20
            while child.poll() is None and time.monotonic() < end:
                try:
                    peak = max(peak, len(list(tasks.iterdir())))
                except FileNotFoundError:
                    break
                time.sleep(.0002)
            assert child.wait(timeout=1) == 0
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
    rows = (work / 'out').read_bytes().splitlines()
    assert len(rows) == 4 and len(set(rows)) == 1 and b' m 300 lf ' in rows[0]
    assert peak >= 2, 'no simultaneous tasks observed'
    print(f'native peak {peak} simultaneous tasks, 300 conflicts, complete 4/4')


if __name__ == '__main__':
    TARGET.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TARGET) as temp:
        observe(Path(temp))
