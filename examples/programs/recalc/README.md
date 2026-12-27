# Recalc

From the repository root, point VALVALIA_COMPILER at a built valvalia binary.

```sh
"$VALVALIA_COMPILER" run examples/programs/recalc/main.vva --engine interpreter --grant input --grant out < examples/programs/recalc/demo.txt
python3 -B examples/programs/recalc/check.py interpreter --through 3
python3 -B examples/programs/recalc/check.py native --through 3
```

IMPORT,n reads n physical CSV records into a fresh workbook. DUMP,A1:D4
returns one address, tag (N number, T text, B blank, E error) and value per
record. CSV,A1:D4 returns the displayed rectangle. Commands are CSV too.

SET,version,A1,field changes or clears a cell and returns OK,new-version.
VISITS lists the last recalculation, CYCLES reports groups, and DEPS,A1
lists direct inputs including blanks. A failed edit leaves the version intact.

Names are STOCK (default) and PLAN. COPY,version,A1:B2,PLAN!B2 uses a frozen
source. A1 shifts on both axes, $A1 fixes its column, A$1 its row, and $A$1
both. USERS,A1 lists transitive dependants excluding A1. PATH,PLAN!B2,A1
returns a shortest precedent path with ties in sheet and row order.
