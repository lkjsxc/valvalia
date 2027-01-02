"""Exercise only the mirrored offset in the reversed-roll regression."""
from pathlib import Path
import shutil
import subprocess
import sys
import check
from oracle import expected, fixture

log = fixture('reversed')
answer = expected(log)
right = 'box:B@2-4=A@4-6-'
wrong = 'box:B@1-3=A@4-6-'
fault = answer.replace(right, wrong, 1)
if answer == fault:
    raise RuntimeError('missing reversed hit')
case = sys.argv[2]
cmd = check.command(sys.argv[1])
if case == 'wrong':
    root = Path('target/reeltrace/mutant').resolve()
    root.mkdir(parents=True, exist_ok=True)
    for path in check.HERE.glob('*.vva'):
        shutil.copy(path, root)
    src = root / 'trace.vva'
    text = src.read_text()
    if text.count('self.source.high - overlap.end') != 1:
        raise RuntimeError('mutation site changed')
    src.write_text(text.replace('self.source.high - overlap.end', 'overlap.start - self.source.low'))
    cmd[2] = str(root / 'main.vva')
elif case != 'right':
    raise ValueError(case)
data = subprocess.check_output(cmd, input=(log + '.\n').encode(), timeout=60).decode()
print(data, end='')
print('oracle', answer.splitlines()[4])
if data != (answer if case == 'right' else fault):
    raise RuntimeError('unrelated failure or survivor')
print(sys.argv[1], case, 'expected 1 completed 1 results 1 missing 0',
      'matched' if data == answer else 'rejected exact offset', 'complete')
