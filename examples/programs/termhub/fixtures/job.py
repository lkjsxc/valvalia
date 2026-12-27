"""A trusted, line-driven build or test child for the pinned PTY fixture."""
import os
from pathlib import Path
import py_compile
import runpy
import sys
import termios

role = sys.argv[1]
artifact = Path.cwd().parent / 'result.pyc'


def emit(message):
    os.write(1, f'{message}\n'.encode())


for line in sys.stdin:
    command = line.strip()
    if command == 'build' and role == 'build':
        py_compile.compile('source.py', cfile=str(artifact), doraise=True)
        emit(f'BUILT{os.getpid()}')
    elif command == 'test' and role == 'test':
        assert runpy.run_path(str(artifact))['answer'] == 42
        emit(f'TESTED{os.getpid()}')
    elif command == 'away':
        emit(f'AWAY{os.getpid()}')
    elif command == 'resume':
        emit(f'RESUMED{os.getpid()}')
    elif command == 'size':
        rows, cols = termios.tcgetwinsize(0)
        emit(f'SIZE{rows}x{cols}')
    elif command == 'finish':
        emit('END' + role)
        # Distinguish status routing from test success.
        sys.exit(0 if role == 'build' else 7)
    else:
        sys.exit(99)
