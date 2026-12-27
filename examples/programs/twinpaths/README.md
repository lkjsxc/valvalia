# Twin Paths

Compare two flat directories without changing either one. Run from the repository
root with `valvalia` on PATH, or set `VALVALIA_COMPILER` to the compiler path.

```sh
p=examples/programs/twinpaths
"${VALVALIA_COMPILER:-valvalia}" run "$p/main.vva" --engine interpreter \
  --grant left="$p/left" --grant right="$p/right" --grant out
```

```text
rename a c
remove b
modify note.txt
add new
```

Both `a` and `b` match `c` byte for byte. Only `a` gets it because names
are paired in ASCII order within each group of equal files. Common names
always take priority. They disappear from the plan if unchanged and produce
`modify` otherwise. Records come in old-name order followed by additions in
new-name order. Empty output means no differences.

Each directory may contain up to 64 regular files of at most 16 KiB each.
Names are 1–64 bytes drawn from `A-Z a-z 0-9 . - _` (no spaces). Hidden
files count. Both scans must succeed before any plan is printed. An invalid
entry, exceeded limit or scan error produces only `reject left` or
`reject right` on stdout. The entry has no exit-status grant, so check
the output for rejection. Keep both trees stable during the scan. Each file
is read through one handle, with a one-byte overflow probe. The library
lists a whole directory before the program can check its entry count.

## Check the authority and the matching rule

```sh
"${VALVALIA_COMPILER:-valvalia}" authority "$p/main.vva"
python3 "$p/check.py" interpreter
python3 "$p/check.py" native
```

The checked entry takes two `ReadDirectory` grants and `Stdout`. The
[read-only file operations](../../../docs/language.md#world-and-capabilities) give
helpers only a `ReadFile` when opening a file. The authority report covers
reachable calls, including cleanup. Neither root grants a way to write or
rename a file.

The check creates private trees, groups names by their full Python byte
strings and compares the complete output. It checks that input names,
contents and metadata (excluding access times) survive each run, checks
the authority report and omits each directory grant in turn. A scratch
copy that allows destination reuse must run and print both
`rename a c` and `rename b c` for a two-to-one match.
