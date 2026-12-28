# Entity Field

Run from the repository root with Rust 2021, Python 3 and VALVALIA_COMPILER set.

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/entityfield/check.py interpreter --through 1
nice -n 19 ionice -c 3 python3 -B examples/programs/entityfield/check.py native --through 1
"$VALVALIA_COMPILER" run examples/programs/entityfield/main.vva --engine native --grant input --grant out < examples/programs/entityfield/fixtures/01.ids
```

One command per line. `reset` clears the field. `new` allocates an empty entity,
`del ID` removes it and `has ID` checks membership. Handles encode generation
times 256 plus slot. Slots start at zero, recycle last released first and
retire after generation two. Exhaustion returns `full`.
