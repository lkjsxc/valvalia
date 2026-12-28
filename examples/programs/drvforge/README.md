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
"$VALVALIA_COMPILER" run examples/programs/drvforge/main.vva --engine native --grant args --grant out -- foo abc
for engine in interpreter native; do
  nice -n 19 ionice -c 3 python3 -B examples/programs/drvforge/check.py "$engine" --through 1
done
```
