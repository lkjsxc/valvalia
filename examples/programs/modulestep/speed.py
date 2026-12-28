"""Time fixtures in isolation, using the Rust binary built by check.py."""
import os
import sys
from check import measure

measure(os.environ['VALVALIA_COMPILER'], sys.argv[1])
