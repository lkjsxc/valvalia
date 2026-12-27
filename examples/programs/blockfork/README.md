# Block Fork

[Block Fork](main.vva) starts with four distinct zeroed four-byte blocks.
It reads a complete trace from standard input, then prints one row per
command. All state lives in memory.

Give it up to 64 valid commands, one per line.

- `write OFFSET BYTE` uses decimal offsets 0–15 and values 0–255.
- `save` replaces the single snapshot with a copy of the four live handles.
- `restore` requires a previous save. It copies those handles back and keeps
  the snapshot available for another restore.

## Demo

From the repository root, run [save, write 5 9, restore](demo.txt).

```sh
export VALVALIA_COMPILER="${VALVALIA_COMPILER:-target/valvalia}"
dir=examples/programs/blockfork
"$VALVALIA_COMPILER" run "$dir/main.vva" --engine interpreter --grant input --grant out < "$dir/demo.txt"
```

```text
00000000000000000000000000000000 00000000000000000000000000000000 15
00000000000900000000000000000000 00000000000000000000000000000000 13
00000000000000000000000000000000 00000000000000000000000000000000 15
```

The columns are live bytes in hexadecimal, saved bytes in hexadecimal
(`-` before the first save) and a decimal mask. Bit *i* is set when
`Rc::ptr_eq` finds the same block at index *i* in both copies. Before
the first save the mask is zero.

Offset 5 is in block 1. [`Rc::make_mut`](../../../docs/language.md#shared-ownership)
detaches just that shared block, clearing bit 1 and leaving 1 + 4 + 8 = 13.
Even writing a byte's existing value detaches a shared block. Restore
shares all four again.

## Check

```sh
python3 examples/programs/blockfork/check.py --engine interpreter
python3 examples/programs/blockfork/check.py --engine native
```

The [check](check.py) deep-copies the bytes and tracks separate numeric
identities for the blocks. It compares every row of the demo, a
[trace across block boundaries](edges.txt) and a 64-command trace covering
all offsets. A scratch version detaches every block on a write. It must
produce the same bytes and change only the demo's middle mask to zero.

Rust also provides `Rc`. In valvalia the [function specifications](../../../docs/language.md#function-specifications)
on `block_index` carry the offset and result bounds into checked valvalia IR
for both engines. The check adds a direct call at the start of `main` in
a scratch copy. Offset 15 must return block 3. Changing the literal to
16 must produce `E_CONTRACT` at the call before execution.
