# Segment Walk

Run from the repository root with rustc on PATH and VALVALIA_COMPILER set.
The program reads commands from standard input and writes a text trace to standard output.

```sh
"$VALVALIA_COMPILER" run examples/programs/segmentwalk/main.vva --engine interpreter --grant input --grant out < examples/programs/segmentwalk/fixtures/01.sw
python3 -B examples/programs/segmentwalk/check.py interpreter --through 3
python3 -B examples/programs/segmentwalk/check.py native --through 3
```

The header command prints one encoded packet, decoded fields and an x for
each rejected single-bit mutation in byte order, least significant bit first.
The 16-byte header holds version 1 and kind (one byte each), sequence and
next expected sequence (four each), window, payload length and checksum
(two each). Integers are unsigned little endian. Sum all bytes except offsets
14 and 15 modulo 65536. This detects single-bit flips but can miss swaps.

The sequence command exercises both orders near wrap. Equal and antipodal
points compare false in both directions. Distances are forward modulo 2^32.

The ring command reports consumed, written and contiguous byte counts
and the full remaining queue after each operation on seven bytes.
