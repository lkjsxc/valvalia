# Block Tier

From the project root, set VALVALIA_COMPILER to the valvalia binary and put
rustc on PATH. Run these cumulative checks, increasing N for later stages.

```sh
N=1
nice -n 19 ionice -c 3 python3 -B examples/programs/blocktier/check.py interpreter --through "$N"
nice -n 19 ionice -c 3 python3 -B examples/programs/blocktier/check.py native --through "$N"
```

Use a **fresh empty scratch directory** as files. Images are overwritten.
Input is UTF-8, one section header then one command per line, blank lines
between sections. See fixtures/01 for 64-byte block reads and writes.
The write seed XOR byte index gives the data. IDs are zero based.

```sh
mkdir -p target/bt
"$VALVALIA_COMPILER" run examples/programs/blocktier/main.vva --engine native \
  --grant files=target/bt --grant input --grant out < examples/programs/blocktier/fixtures/01
```
