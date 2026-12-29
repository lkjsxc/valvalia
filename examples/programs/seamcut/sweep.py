"""Extra native check of every binary protection mask on the crossing."""
from itertools import product
from pathlib import Path
import subprocess
import sys
import tempfile

import oracle


def batch(program, cases, path):
    source, expected = zip(*cases)
    path.write_bytes('\0'.join(expected).encode())
    out = subprocess.run([program], input='\0'.join(source).encode(),
                         stdout=subprocess.PIPE, check=True, timeout=60).stdout
    if out != path.read_bytes():
        index = next((i for i, (a, b) in enumerate(zip(expected, out.decode().split('\0')))
                      if a != b), len(cases))
        raise ValueError(f'mask sweep mismatch at packet {index}')
    return out.decode().split('\0')


def sweep(program, work):
    image = [[0, 0, 0], [0, 1, 1], [2, 0, 1]]
    cases = []
    undo = []
    for bits in product((0, 255), repeat=9):
        mask = [list(bits[i:i+3]) for i in (0, 3, 6)]
        for method, plan in [('parallel', '2 h2 1'), ('reverse', 'h2 2 h1')]:
            stem = f'audit {method} {plan}+\n'
            data = stem+oracle.pgm(image)+oracle.pgm(mask)
            expected = oracle.edit(image, mask, plan, 'strips')
            cases.append((data, expected))
            undo.append(oracle.save(oracle.state(image, mask), (3, 3), []))
    answers = batch(program, cases, work / 'tables.expected')
    replay = []
    for output, original in zip(answers, undo, strict=True):
        archive = output[output.index('P2\n'):]
        count = archive.count('# cut ')
        replay.append((f'resume {count}\n'+archive, original))
    restored = batch(program, replay, work / 'restored.expected')
    if len(answers) != 1024 or len(restored) != 1024:
        raise ValueError('incomplete mask sweep')
    print('complete 512/512 binary masks, 1024/1024 native audits and 1024/1024 full restores')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir='target') as folder:
        sweep(Path(sys.argv[1]).resolve(), Path(folder))
