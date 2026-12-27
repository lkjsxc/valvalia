# Quiet Cut

Feed [main.vva](main.vva) up to one second of raw 8 kHz mono PCM on stdin.
Each sample is a signed 16-bit little-endian integer. Quiet Cut removes
samples from each end while their magnitude is at most 256. It widens to
32 bits before taking the magnitude, so −32768 survives. Everything between
the first and last audible samples stays byte for byte.

Stdout receives a 44-byte PCM WAV header followed by the retained frames.
Empty and entirely quiet inputs still produce the header. An odd byte count
or more than 8,000 samples gives exit status 2 and empty stdout.

## Demo

From the repository root with `VALVALIA_COMPILER` set to the compiler path,
run this synthetic pulse and inspect the resulting file.

```sh
printf '\000\001\001\001\000\000\000\200\000\377' |
  "$VALVALIA_COMPILER" run examples/programs/quietcut/main.vva \
    --engine native --grant input --grant out --grant status > pulse.wav
python3 -c 'import struct, wave
with wave.open("pulse.wav") as f:
    print(f.getnframes(), struct.unpack("<3h", f.readframes(3)))'
```

The input is `[256, 257, 0, -32768, -256]`. The demo prints
`3 (257, 0, -32768)`. The data length is 6 bytes and the RIFF size is 42.

## Check

```sh
python3 examples/programs/quietcut/check.py interpreter
python3 examples/programs/quietcut/check.py native
```

The check uses [synthetic pulses](pulses.json) and generates the large
cases in memory. Python selects the audible indices and writes the expected
file with `wave` on a seekable buffer. The check compares every byte and
the decoded frame count. It also checks both invalid inputs.

Two scratch edits test different guarantees. Treating magnitude 256 as
audible must run successfully and produce exactly the wrong five-frame WAV.
The compiler can catch a missing length fill on its own. Each length field
in the [Draft](../../../docs/language.md#values-placed-before-they-are-known)
has a hole that the program fills after writing the samples. Deleting the
data fill must produce `E_OBLIGATION` for that hole.
