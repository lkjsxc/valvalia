"""Run the same pair of schedules at widths 1 and 2, and observe native tasks."""
import os
from pathlib import Path
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent


def observe(binary, log, expected, tmp):
    # Only observe our own child. Repeating the two schedules gives even a
    # short-lived worker time to show up in the kernel's task directory.
    repeats = 64
    with tempfile.TemporaryFile(dir=tmp) as src, tempfile.TemporaryFile(dir=tmp) as dst:
        src.write(log.encode() * repeats)
        src.seek(0)
        with subprocess.Popen([binary], stdin=src, stdout=dst) as child:
            tasks = Path('/proc') / str(child.pid) / 'task'
            limit = time.monotonic() + 30
            seen = 0
            try:
                while child.poll() is None:
                    if time.monotonic() > limit:
                        raise TimeoutError('thread observation')
                    try:
                        seen = max(seen, len(os.listdir(tasks)))
                    except FileNotFoundError:
                        break
                    if seen >= 2:
                        break
                    time.sleep(0.0001)
                if child.wait(timeout=30) != 0:
                    raise RuntimeError('native thread observation failed')
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
        dst.seek(0)
        if dst.read() != expected.encode() * repeats:
            raise AssertionError('observed execution changed replay')
    if seen < 2:
        raise AssertionError('no simultaneous native tasks observed')
    print(f'observed {seen} Linux tasks in native exchange, {2 * repeats} schedules', flush=True)


def check(compiler, engine, tmp):
    log = (HERE / '13.log').read_text()
    expected = (HERE / '13.out').read_text()
    # Exercise a partial final batch after a full 256-frame batch.
    boundary = ('reset\nins 0 0 u\ncut 1\n' + 'send 1 0\n' * 257
                + 'heal\nqueue 1\nignored 1\nshow 1\n')
    answer = ('op 0 0:1 +u 536870912.1.1\nreleased 0 waiting\n'
              'ignored 256\n1 [u] 117\n')
    program = HERE / 'exchange.vva'
    grants = ['--grant', 'input', '--grant', 'out']
    for width in (1, 2):
        cmd = [compiler, 'run', program, '--engine', engine, *grants, '--grant', f'threads={width}']
        rows = subprocess.run(cmd, input=log + boundary, text=True, stdout=subprocess.PIPE,
                              check=True, timeout=50).stdout
        if rows != expected + answer:
            raise AssertionError(f'exchange width {width} mismatch\n{rows}')
        print(f'{engine} width {width} matched sequential replay under both schedules', flush=True)
    if engine == 'native':
        binary = Path(tmp) / 'exchange'
        subprocess.run([compiler, 'build', program, *grants, '--grant', 'threads=2', '-o', binary],
                       timeout=50, check=True)
        observe(binary, log, expected, tmp)
