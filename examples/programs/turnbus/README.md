# Turn Bus

Three producers offer items starting at 1. Each digit is a ready mask for one
tick. Bit 0 enables producer 0, bit 1 enables producer 1 and bit 2 enables
producer 2. Start at producer 0, scan cyclically and grant the first eligible
offer. The next scan starts just past the winner. A zero leaves the cursor
in place.

Run the [demo](demo.in) from the repository root with a built compiler.

```sh
export VALVALIA_COMPILER=${VALVALIA_COMPILER:-target/valvalia}
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/turnbus/main.vva \
    --engine interpreter --grant input --grant out < examples/programs/turnbus/demo.in
```

The lines `333`, `777` and `1070401` produce [these traces](demo.out).

```text
0/1>1 1/1>2 0/2>1
0/1>1 1/1>2 2/1>0
0/1>1 idle>1 1/1>2 idle>2 2/1>0 idle>0 0/2>1
```

Read `0/2>1` as producer 0 winning with item 2 and the next scan starting
at 1. Producer 0 still offers item 2 after sitting out five ticks in the
last line. Each line starts fresh. Use up to 32 digits from 0 through 7
per line, separated by LF. A final LF is optional. A blank line produces
a blank line. Any other byte or a 33rd digit gives `invalid` for that line.

In [main.vva](main.vva), each call to `offer` pauses the producer loop.
Three [suspended functions](../../../docs/language.md#suspended-functions)
keep their own item numbers. Only the winner gets a reply via `k.resume(())`.
Masking a producer leaves its offer pending. The simulation models grants
only, with no threads or timing assumptions.

## Check

Run [check.py](check.py) with Python 3.10 or later, once per engine.

```sh
nice -n 19 ionice -c 3 python3 examples/programs/turnbus/check.py interpreter
nice -n 19 ionice -c 3 python3 examples/programs/turnbus/check.py native
```

A rotating deque and three FIFO queues predict every output field for all
512 three-tick inputs, the demo and longer and boundary cases. Separate
prefixes reach all 24 cursor and mask combinations.

While a producer stays ready, each other winner moves the cursor closer
to it. At most two other grants can intervene. Producer 2 waits through
both on `777`. This bound comes from the scan rule. The compiler makes no
fairness guarantee. The check also runs a scratch copy that resets the
cursor to 0 after producer 0 wins. It must run and change the winners on
`333` from `0 1 0` to `0 0 0`, leaving producer 1 waiting for three grants.
