# Span Grep

From the repository root, set `VALVALIA_COMPILER` to a built valvalia binary.

```sh
p=examples/programs/spangrep
{ printf 'find\naa\n'; cat "$p/demo.log"; } | "$VALVALIA_COMPILER" run "$p/main.vva" --engine native --grant input --grant out --grant threads=1
for engine in interpreter native; do
    nice -n 19 ionice -c 3 python3 -B "$p/check.py" "$engine" --through 1
done
```

Send `find` and a printable ASCII pattern as two LF-terminated lines,
then ASCII log bytes to EOF. LF alone ends a record. A final unterminated
line counts. Each selected line produces `S:line` and each nonempty match
`M:line:start:end:bytes`. Split only the four leading colons. Lines start
at 1 and half-open byte offsets start at 0 in the log, including earlier LF.
`C:count` counts selected lines. Errors use `E:operation:offset`.

The pattern accepts concatenated literal bytes, escaped metacharacters, dot,
positive and negated brackets and ascending ranges. Limit patterns to 256 bytes
and lines to 4096 bytes before LF. For multiple searches send `cases` LF,
then for each search the decimal byte length of the log and the pattern as
two LF-terminated lines followed by exactly that many log bytes. End with an
empty length line.
