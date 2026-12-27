"""Run the tiny script against the two private peers and emit checked records."""
import sys
from oracle import demo, exercise

if __name__ == "__main__":
    if not __debug__ or sys.argv[1:] not in (["native"], ["interpreter"]):
        raise SystemExit("usage: python3 -B demo.py interpreter|native")
    sys.stdout.buffer.write(exercise(demo(), sys.argv[1]))
