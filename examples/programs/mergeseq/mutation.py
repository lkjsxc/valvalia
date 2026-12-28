"""Change only tie ordering in a disposable copy and require the exact symptom."""
import os
from pathlib import Path
import shutil
import sys
import tempfile

from check import HERE, ROOT, compare, run
from model import predict

engine = sys.argv[1]
fixture = '\n'.join((HERE / '04.log').read_text().splitlines()[:9]) + '\n'
expected = ''.join(row + '\n' for row in predict(fixture))
assert expected.endswith('2 [ab] 25027\n3 [ab] 25027\n')
with tempfile.TemporaryDirectory(dir=ROOT / 'target') as tmp:
    for path in HERE.glob('*.vva'):
        shutil.copy(path, tmp)
    src = Path(tmp) / 'arena.vva'
    original = src.read_text()
    predicate = 'self.nodes[i].entry.key > key'
    assert original.count(predicate) == 1
    cmd = [os.environ['VALVALIA_COMPILER'], 'run', Path(tmp) / 'main.vva',
           '--engine', engine, '--grant', 'input', '--grant', 'out']
    compare(engine, expected, run(cmd, fixture))
    src.write_text(original.replace(predicate, predicate + ' && self.nodes[i].entry.key.path[0] != key.path[0]'))
    broken = run(cmd, fixture)
    compare('mutant symptom', expected.replace('3 [ab] 25027', '3 [ba] 25283'), broken)
    try:
        compare(engine, expected, broken)
    except SystemExit as diff:
        print(engine, 'correct passed, mutant rejected', diff)
    else:
        raise AssertionError('mutant survived')
