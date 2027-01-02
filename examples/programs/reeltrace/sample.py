"""Sample only the native executable child of valvalia run on Linux."""
import argparse
from collections import Counter
import os
from pathlib import Path
import signal
import subprocess
import time

from check import WORK, command
from oracle import expected, fixture


def observe(grant, workload, output):
    histogram = Counter()
    deadline = time.monotonic() + 45
    with workload.open('rb') as source, output.open('wb') as sink:
        with subprocess.Popen(command('native', grant), stdin=source, stdout=sink,
                              start_new_session=True) as process:
            children = Path(f'/proc/{process.pid}/task/{process.pid}/children')
            try:
                while process.poll() is None:
                    if time.monotonic() >= deadline:
                        raise TimeoutError('native sampling deadline')
                    try:
                        for child in children.read_text().split():
                            tasks = os.listdir(f'/proc/{child}/task')
                            if tasks:
                                histogram[len(tasks)] += 1
                    except (FileNotFoundError, ProcessLookupError):
                        pass  # A task exited between samples.
                    time.sleep(0.0001)
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
            if process.returncode:
                raise RuntimeError(f'compiler or child exited {process.returncode}')
    if not histogram:
        raise RuntimeError('native child was never observed')
    return histogram


def sample(grant):
    log = fixture('rounds')
    copies = 256
    request = (log + '.\n').encode() * copies
    answer = expected(log).encode() * copies
    if not request or len(request) > 1_000_000 or not answer or len(answer) > 4_000_000:
        raise ValueError('workload size')
    WORK.mkdir(parents=True, exist_ok=True)
    workload = WORK / 'sample.txt'
    output = WORK / 'sample.out'
    workload.write_bytes(request)
    histogram = observe(grant, workload, output)
    if output.read_bytes() != answer:
        raise ValueError('different result on repeated workload')
    print(f'native grant={grant} slots=2 observed={sorted(histogram)} '
          f'samples={dict(histogram)} expected {copies} completed {copies} '
          f'missing 0 results {len(log.splitlines())*copies} complete')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('grant', type=int, choices=(1, 2, 4))
    sample(parser.parse_args().grant)
