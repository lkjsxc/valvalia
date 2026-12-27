"""Forward only the hub's fixed two-line manifest. No shell or command selection."""
from pathlib import Path
import os
import subprocess
import sys

compiler, engine, ir = sys.argv[1:]
request = b'build all\nall joined join 00ff left right\n'
for line in sys.stdin.buffer:
    if line == b'finish\n':
        os.write(1, b'ENDbuild\n')
        break
    manifest = line + sys.stdin.buffer.readline()
    if manifest != request:
        sys.exit(91)
    with Path('requests').open('ab') as audit:
        audit.write(manifest)
    result = subprocess.run(
        [compiler, 'run', ir, '--engine', engine,
         '--grant', 'src='+str(Path('src').resolve()),
         '--grant', 'work='+str(Path('work').resolve()),
         '--grant', 'input', '--grant', 'out'],
        input=manifest, capture_output=True, timeout=12, check=True)
    Path('trace').write_bytes(result.stdout)
    os.write(1, b'BUILT\n')
