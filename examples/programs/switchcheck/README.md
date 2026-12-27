# Switch Check

Can a customer tell that quote and buy changed at different times?

Deploy quote first and try `QB` before buy changes. The new quote locks 9,
but the old buy charges 7. A single switch before both requests gives
`[9, 9]`. A switch between them gives `[7, 7]` because the new buy honors
the old quote. Switching after both also gives `[7, 7]`. Every run ends
sold, yet none of those reply lists explains `[9, 7]`.

## Run from the repository root

Set `VALVALIA_COMPILER` to a valvalia executable. This Bash loop checks
each engine separately with Python 3 and shows the two summaries.

```bash
set -euo pipefail
dir=examples/programs/switchcheck
for engine in interpreter native; do
    nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$dir/main.vva" \
        --engine "$engine" --grant out | nice -n 19 ionice -c 3 python3 "$dir/check.py"
done
```

Each run includes these lines.

```text
summary buy-first 351 0
shortest buy-first none
summary quote-first 351 23
shortest quote-first "QB" 0 2 [9, 7]
complete: 702/702 cases checked
```

Run just the compiler command with `engine=native` to see all the rows.
For example, `case quote-first "QB" 0 2 [9, 7] fail` gives the deployment
order, requests, two switch gaps, replies and verdict. Gap 0 precedes the
first request. Gap 2 follows the second.

## What gets checked

[The session](main.vva) calls a request trait and collects prices.
`suspend` lets the driver resume a copy of the same session for each
schedule. One order starts open and survives both changes. The first
`Q` locks its endpoint price (old 7, new 9). Further quotes repeat it.
The first `B` sells at 7 on old buy or at the locked price, defaulting
to 9, on new buy. After sale both operations return 0.

For every word of length zero through four, the driver tries every pair
of gaps in order, including equal gaps. A case fails when no simultaneous
switch in that closed interval gives the same replies. The first failure
is shortest because words are visited by length.

[The independent check](check.py) splits the word at its first buy and
computes the replies from the initial run of quotes and the sale position.
It checks [fixed examples](fixtures.txt), all rows, counts and shortest
results. To reproduce a missed failure, replace the endpoint gap assignment
in a scratch copy with `let (quote_gap, buy_gap) = (first, first);` and
run it through the same check. Both endpoints now change together. The
program reports zero failures and the check rejects the missing `[9, 7]` case.

The search covers one order and at most four requests. It makes no claim
about longer sessions or other deployment protocols.
