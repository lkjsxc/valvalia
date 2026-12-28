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
  nice -n 19 ionice -c 3 python3 -B examples/programs/drvforge/check.py "$engine" --through 4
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
