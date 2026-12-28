# Can a sealed operation promise which owner it returns?

Run from the repository root on Linux x86-64 with Python 3.10+ and the
valvalia compiler at `427460cfcd06fa8efc0d024409890a09c0bb3448`.

```sh
python3 -B experiments/sealed-cleanup/check.py target/valvalia
```

The replay needs a writable, executable `target/`. It prints its private
scratch directory, compiler and input hashes, build counters, unit identities,
ELF hashes, traces and verdicts. It removes the disposable store key on exit.
Expect 20 completed pairs of engine runs and 50 results including header and
stale checks. A missing record, unfamiliar encoding, unsupported body or
unexpected result stops the replay with a nonzero exit.

## Request under test

An external reviewer asks whether `Frame::take` transfers exactly the data
owner from argument 1 of `Frame::make` (zero based). The Frame destructor
may touch only key. For an intact Frame, structural cleanup must follow
key, data, tail. For a consumed Frame it must follow key, tail before the
caller receives data. The provider must meet this request even for a client
that never calls `take`. Changing the digit emitted through key is allowed.

[owner.vva](owner.vva) seals the two records. Only the constructor and
consuming method are public operations, alongside the two destructor
registrations. Each Piece carries an affine Stdout marker. The method
replaces a full slot with Empty, moves its old payload and drops a complete
Frame. No destructor runs on a hole. The ordinary checker enforces the
representation boundary. The request above lives in [advice.py](advice.py).

[app.vva](app.vva) drops an intact Frame, then consumes a second Frame.
The separator `|` marks the boundary before caller disposal. For example,
`124|3` means the destructor wrote 1, key and tail wrote 2 and 4, then
the caller dropped data and it wrote 3. [unused.vva](unused.vva) imports
the same operations and exercises only the first path. Each Stdout parameter
receives an explicit entry grant. The distinct digits identify disposal sites.
The reviewer checks the origins of the actual operands separately.

## Evidence

[check.py](check.py) changes one provider expression or declaration per case.
For both clients it builds each version from an empty store and from a copy of
that client's baseline store. Both use `build-units --no-library` with
[units.vva](units.vva). The warm build must reuse the client. Both builds
must produce identical ELF bytes, current interfaces and expected stdout.
The unchanged client can get refreshed import metadata even on reuse.

[records.py](records.py) reads only the interface and review body records
for these builds. It reconstructs the VVAUNIT7 link projection, checks
body digests and renders the admitted VVAIRB10 subset as two text IR files.
The compiler owns store authentication. The observer assumes untouched
compiler output in that private directory. It makes no admission decisions.

The interpreter rechecks the pair with `run app.vvair --unit-provider
owner.vvair --engine interpreter --entry app::main --no-store` and the
same grants. Each stale control separately checks and tries that provider
with the original frozen client IR. A raw provider is available only to
`check` and the interpreter. An incompatible raw pair fails before execution.
The native result always comes from the ordinary unit build.

| Provider | Intact | After take | Frozen client | Full header alone | Body advice |
|---|---|---|---|---|---|
| Original | `1234\|` | `124\|3` | accepted | unknown | accepted |
| Drop reads data | `2234\|` | `124\|3` | accepted | unknown | refused |
| Swap data and tail declarations | `1243\|` | `124\|3` | refused | refused | refused |
| Take tail | `1234\|` | `123\|4` | accepted | unknown | refused |
| Change only key cleanup | `2234\|` | `224\|3` | accepted | unknown | accepted |

The raw stale refusal concerns exact type agreement. Both fresh and warm
source builds pass in every row. All five versions have one provider link
identity. The stored full header reveals the private reorder, whose field
types are equal. It carries no owned result origin or destructor footprint.
A body digest distinguishes implementations without specifying that promise.

The observer follows local, header and import indices, seal members, Drop
registrations, effects, constructor moves, the replacement loan, payload
transfer, residual drop and disposal by the caller. This is evidence for
these closed bodies on normal returns. It cannot certify arbitrary helpers,
aliases, trap cleanup or a persistent right for future clients.
