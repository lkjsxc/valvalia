# Duty Roster

At the repository root with a valvalia executable and its adjacent library, Python 3 and rustc in PATH for comparisons:

```sh
mkdir -p target
export VALVALIA_COMPILER=/path/to/valvalia
p=examples/programs/dutyroster
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out < "$p/fixtures/01.in"
python3 -B "$p/check.py" interpreter --through 1
python3 -B "$p/check.py" native --through 1
```

One command per line. Input fits 262144 bytes, lines fit 256 bytes of printable ASCII with spaces or tabs. A syntax error shows the one-based row and byte column of the field. Times are signed UTC minutes from midnight on day zero, with exclusive ends. Use `shift DAY HH:MM OFFSET DURATION` to translate a local start. Days run from 0 to 36524, offsets from -720 to +720 minutes east of UTC and durations from 1 to 10080 elapsed minutes.
