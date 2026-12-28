# Drv Forge

The text path example takes alternating valid Nix names and UTF-8 contents.
It prints one /nix/store path per pair. It uses valvalia's embedded
std::sha256, XOR folding and Nix base-32. See the
[store path specification](https://nix.dev/manual/nix/2.24/protocols/store-path)
and [Nix's compression loop](https://github.com/NixOS/nix/blob/2.24.11/src/libutil/hash.cc).

Run from the repository root with VALVALIA_COMPILER pointing at valvalia.
Docker and Python 3 are needed only for comparison. The container has no
network, host mounts or added privileges.

```sh
docker pull nixos/nix:2.24.11
"$VALVALIA_COMPILER" run examples/programs/drvforge/main.vva --entry texts --engine native --grant args --grant out -- foo abc
for engine in interpreter native; do
  nice -n 19 ionice -c 3 python3 -B examples/programs/drvforge/check.py "$engine" --through 9
done
```

Stage 2 compares five [ATerms](https://nix.dev/manual/nix/latest/protocols/derivation-aterm)
with the files in Nix's store. Stage 3 adds a second output to
exercise output masking. Output tuples and environment fields are sorted.
[Derivation serialization](https://github.com/NixOS/nix/blob/2.24.11/src/libstore/derivations.cc)
escapes quotes, backslashes, tabs, newlines and carriage returns.

The main entry writes files with their computed store basenames into an
empty directory. It grants no access to the actual store. The comparison
checks every basename and every byte, including all output paths.

```sh
mkdir -p target/drvs
"$VALVALIA_COMPILER" run examples/programs/drvforge/main.vva --engine native --grant args --grant files=target/drvs -- 3
```

Stage 4 starts a separate container, installs the generated hello file
with nix-store --register-validity, runs nix-store --realise on its path,
and reads the result. Only use this trusted registration step for the
known fixtures in a disposable container. The Nix sandbox and substitutes
are disabled there. The image supplies /bin/sh.

Stage 5 builds a chain of three. Context.use_output appends the selected
path and records the input in both sorted maps. One map is keyed by drv
path for serialization and references, the other by unmasked dependency
hash for hashing. The control file shows what happens if only that
substitution is omitted when computing the leaf output. Raw shell literals
are trusted. The type tracks output interpolation, not arbitrary shell code.

Stage 6 fetches a local file URL with the image's curl and a flat SHA-256
pin. A second fixed output uses the recursive hash of a non-executable
regular file. See the [NAR format](https://nix.dev/manual/nix/latest/protocols/nix-archive).
A third recipe consumes the recursive output. Only SHA-256 and these two
ingestion modes are represented.

Stage 7 checks twins.vva, then six individual edits from mistakes.py.
The checker runs before either execution route. The corresponding
mistakes.nix expressions all parse. Missing output, invalid store path,
a SHA-512 digest in a SHA-256 slot and a repeated output fail during Nix
evaluation. An unknown platform and a discarded string context reach the
builder selection or execution phase. Output names are a closed schema
(out, or out and dev). The hash check covers the digest's size and type.
It cannot tell whether 32 arbitrary bytes describe the intended file.

Stage 8 adds palette.vva. Package definitions implement Package and can
pass a typed Recipe transformation to configure. A bootstrap recipe
makes an executable shell wrapper, then nine recipes use its output as
their builder. The wrapper still uses the image's /bin/sh. The test checks
the bytes of all ten outputs, including the overridden red pigment.

Stage 9 also compares the complete JSON values from nix derivation show
for each of the ten paths, once after nix-instantiate on palette.nix and
once after registration of the generated files. No path normalization,
whitespace adjustment or environment fields are skipped.
