# valvalia

valvalia is a language an agent can own completely and trust without a sandbox:
one small self-reproducing binary, a checked IR that admits native code by proof
instead of by confinement, and capabilities for every effect.

The valvalia IR is the semantic boundary. An independent checker verifies types,
ownership, initialization, loans and capability use before native emission.
The Rust-shaped source language uses `.vva` files and is one IR producer.
The shared-source rule is to match Rust behavior on programs both compilers
accept. The optional Rust witness checks shared forms. Modules use `child.vva` or
`child/mod.vva`.

## Contributions

The repository does not take outside issues or pull requests. Reading, forking and reuse under Apache-2.0 are welcome.

## Repository history

The [initial commit `5a8a6f5158d923380c83af13797e454e825006aa`](https://github.com/lkjsxc/valvalia/commit/5a8a6f5158d923380c83af13797e454e825006aa) starts this repository's history.
See the [initial successor check](https://github.com/lkjsxc/valvalia/actions/runs/47792808087/attempts/1)
and the [first successor release](https://github.com/lkjsxc/valvalia/releases/tag/2026.12.07-5a8a6f515). Browse [current releases](https://github.com/lkjsxc/valvalia/releases).

## Bootstrap and use

A built toolchain for Linux x86-64 is published from `main` about once a day,
after the gate passes:

```sh
curl -fLO https://github.com/lkjsxc/valvalia/releases/latest/download/valvalia-x86_64-linux.tar.gz
tar -xzf valvalia-x86_64-linux.tar.gz
```

Or build it, on Linux x86-64, from this checkout:

```sh
sh tools/bootstrap.sh
```

This unpacks the previous compiler stored in `seed/`, builds `target/valvalia`
from the current source, and verifies that the new compiler reproduces itself
byte for byte. Bootstrap requires neither Rust nor Node.

`target/valvalia` is one static executable containing the frontend, IR checker,
native backend, independent interpreter, command line, library sources and runtime
source. Copy that file to use the toolchain elsewhere; it needs no adjacent
compiler or library files.

```sh
target/valvalia check examples/hello.vva
target/valvalia ir examples/hello.vva -o target/hello.vvair
target/valvalia build target/hello.vvair -o target/hello
target/hello
target/valvalia run examples/hello.vva
target/valvalia run examples/hello.vva --engine interpreter
target/valvalia test path/to/tests.vva
target/valvalia test tests/conformance --jobs 4
target/valvalia authority examples/http.vva
```

All six commands accept source or `.vvair` input. `check` is silent on success.
`build` writes a static Linux ELF with no libc or dynamic loader. The
default is x86-64. Use [`--target aarch64-linux`](docs/native-targets.md)
for an AArch64 cross-build. [`--target aarch64-macos`](docs/macos-arm64.md)
writes an experimental arm64 object for the Apple linker.
`run` executes `main`, falling back to `probe`. Use `--entry NAME` to select
another entry.
[Interpreter traces](docs/language.md#interpreter-capability-traces) record
one run with `--record PATH` and replay it without grants using `--replay PATH`.
Keep these files private. They can contain program inputs and outputs.

Arguments after `--` reach a World entry as exact bytes. Program streams and
exit status remain observable on both routes.

The driver prints a scalar entry's return value followed by a newline. Integers
use decimal, bool uses `true` or `false`, and char uses UTF-8. Floating-point
results use exact bits such as `f32:0x01234567` and `f64:0x0123456789abcdef`.
Unit adds no output.

`test` runs `#[test]` functions, IR test entries, or single-file expectation
cases found recursively in a directory. Native workers execute both routes and
check source/IR byte identity. Select one route with `--engine native` or
`--engine interpreter`; `--jobs` selects up to eight workers. Passing suites
produce one line; failures identify the entry and route. See the
[case format](tests/conformance/README.md). `--help` lists options; `--stats`
reports phase times, counts and peak RSS on stderr.

For expectation cases, `test DIR --also-default --inline-limit 64` runs both
the default and explicit inlining policies. A worker reads one source snapshot
per request and shares its original IR or a refusal before IR checking.
Each policy checks the IR independently and retains its own round trips,
native byte comparisons, engine observations and authenticated store key.
The worker reports the number of shared front ends as `test_shared_front`.

Source commands accept `--debug-assertions on|off` for `cfg(debug_assertions)`
and `cfg!(debug_assertions)`. The deterministic default is on; optimization and
host environment do not choose it. The same selection reaches providers, units,
test workers and checked edits, and forms part of reuse/snapshot identity.

Standalone source commands use the current directory for relative paths and
the filesystem root for absolute paths. Use `--source-dir DIR` with a
root-relative path to limit source, modules and includes to a smaller Directory.
The embedded or explicitly selected standard library has a separate mount.

Stored builds also report [accepted payload/publication bytes and disjoint store
phase durations](bench/compiler-cache-io.protocol.md) when stats are enabled.

`build --profile` adds CPU sampling and a function-address map to the executable.
Each process writes its own `OUTPUT.samples.PID` file, with a twenty-digit PID.
Use `valvalia profile SAMPLE_FILE` for a compact report of self and inclusive
function samples. Profiling needs no external profiler or symbol/debug package.

### Preview a change that affects callers

The [scheduler](examples/schedule_units/planner.vva) accepts capacities of
at least one. Save the [example JSON request](docs/structure.md#preservation-claims-in-json)
as `target/capacity.json` and run it from the checkout.

```sh
target/valvalia edit whole.vva --source-dir examples/schedule_units \
    --request target/capacity.json --dry-run
```

Try both guards in the request. It waives only graph identity for
`planner::effort_days`. Both versions compile.

| New guard | Result for existing callers |
| --- | --- |
| `capacity > 0usize` | Passes. Every positive capacity still works. |
| `capacity >= 2usize` | Refused. The old contract allowed `effort=1 capacity=1`. |

The lost input shows which promise changed. Whether a running program
reaches that call is a separate question.

## Program directories

A directory's `program.vva` is the reviewed invocation. It contains existing
source constant forms, with literal values only:

```rust
const SOURCE: &str = "main.vva";
const ENTRY: &str = "main";
const GRANTS: &[&str] = &["out", "clock", "listen=127.0.0.1:8080"];
const CASES: &[&str] = &["cases"];
```

All four constants are required; write `&[]` where there is nothing to list. The
entry's parameters name the grants. An entry can instead take full host authority
through a sole `World` parameter; its `GRANTS` list is then empty:

```rust
pub fn main(mut world: World) {
    world.stdout().write(b"hello\n");
}
```

Pass the directory to `check`, `ir`, `build`, `run`, `test`, or `authority` to
use the reviewed source, entry and grants. Ordinary module discovery follows
`SOURCE`. Source and case paths remain beneath the directory. Directory grant
values are relative to that directory unless absolute or selected by `env:NAME`.
The entry signature alone determines authority: missing and unrequested grants
are errors naming both `program.vva` and the entry's parameters. Command-line
entry, grant and source-root overrides reject instead of bypassing the review.
Checking validates the entry and grants and is silent on success. IR export
validates the same invocation before writing the checked source IR. Testing
validates the invocation, then runs the listed case files or collections under
the same reviewed Directory. Each file in `CASES` is compiled as its own root, not
as a module of `SOURCE`: `crate::` there names the case file, and a case declares
the modules it uses with `mod`. List `SOURCE` itself to run its `#[test]`
functions, including those in `#[cfg(test)] mod tests;`; an empty `CASES` runs them
too. A listed file, or an empty list, that leads to no test at all is an error. A
case's `reference:` path is relative to that Directory as well. The optional Rust
witness takes standalone case paths.
No manifest expression is executed. The default build output is
`path/to/program/program.elf`; `-o` can select another artifact path.

## Reuse across builds

Bootstrap and the gate use a local, ignored `target/store`. Explicit builds opt in:

```sh
store_key=$(sh tools/store-key.sh)
target/valvalia build examples/hello.vva -o target/hello \
    --store target/store --store-key "$store_key"
```

The store retains authenticated checker successes, relocatable function code,
complete images and closed tests using the embedded runtime. Both normal returns
and language traps reuse observations; resource and host failures rerun. Effects
still execute on every test run. Different compiler generations keep separate entries. Every entry binds the exact
compiler, target and dependencies; a changed
source file or previously absent module invalidates the affected result.
`--no-store` disables reuse. Deleting the store is always safe.

The signing key lives outside source and program Directory grants, normally under
`$XDG_STATE_HOME/valvalia` or `$HOME/.local/state/valvalia`. Keep it private:
key readers and compiler replacers have the same trust. An untrusted store writer
cannot authorize unchecked code. See [direction](docs/direction.md) for the trust
rule and [benchmarks](bench/README.md) for cold, warm and one-edit measurements.

## Language and authority

Function preconditions and postconditions use a checked total scalar and length fragment,
execute on both engines, and appear in checked interfaces and `query --kind contracts`.
See [function specifications](docs/language.md#function-specifications).

The language supports conditional initialization, local views, per-leaf returned
reference origins, custom Drop, generics, traits, arrays, slices, Box and Vec.
Patterns, guards, question-mark, closures and value-producing breaks lower to
ordinary IR. The source library provides text, iterators, formatting, ordered
maps and collection algorithms. Heap containers own their contents; stored
relationships use indices or owned values.

An entry's owned capability parameters are its authority manifest. Supply each by
name with `--grant NAME`; Directory requires `--grant NAME=PATH`, and Listener
and Connector require `--grant NAME=IPv4:PORT`. A sole World parameter declares implicit full
authority. Missing, duplicate and unknown grants are rejected before execution or
artifact publication. `build` records the grants; the executable acquires the
handles at startup. `run` supports the same grants on both execution routes.

World derives byte arguments, streams, exit status, files and directory changes,
child processes with explicit arguments and streams, a monotonic clock, and IPv4
TCP listeners and exact numeric outbound destinations. Directory confines descendant
operations beneath its root. Connector connects only to its granted destination;
Listener accepts connections as owned Files. File, Directory, Listener and Connector close
on destruction; dropping a live Child terminates and reaps it.

`valvalia authority PATH` reports the declared entry grants and conservatively
reachable effects, calls and owned cleanup from checked IR. Source and serialized
IR produce the same report. For a program directory,
[`valvalia authority DIR --format json-v1`](docs/language.md#directory-authority-reports)
adds exact configured bindings, their origins and the observed inputs.
The [HTTP example](examples/README.md) serves a granted
directory with explicit Stdout, Directory, Listener and Clock parameters, and
includes a generated-traffic harness with memory measurement and CPU profiling.

## References and development

- [IR reference](docs/ir.md): text form, operations, ownership and backend contract.
- [Language reference](docs/language.md): source forms, command behavior and capabilities.
- [Method selection](tests/selection/README.md) compares both engines with frozen Rust answers over finite grammars.
- [Matched refusal yield](docs/refusal-yield.md): seeded edits compared with Rust and certificate policy.
- [Status](docs/status.md): current milestone, measurements and known gaps.
- [Direction](docs/direction.md): the ordered development course.

The native gate bootstraps from the stored seed and runs without Rust or Node.
A hosted [check](.github/workflows/check.yml) does this once per run. Its
`bootstrap` job builds two generations from the seed and passes the second one's
SHA-256 to the native shards and the host-tool job as a job output. Each of them
[checks that digest](tools/bootstrap-shared.sh), and a digest of the source,
library and seed, before it runs the file. If the bootstrap job fails, no shard
starts and `gate` fails.
Each shard uses the time spent verifying the compiler to adjust the
[outer watchdogs for `std-cow` and `checked-units`](docs/gate-watchdogs.md).

The shards do not wait for the fixed point. Beside them, the `fixed-point` job takes
the same file by the same digests, builds the third generation with it and requires
identical bytes. `gate` fails without that proof, so a single shard's success says
nothing about the fixed point and only the whole run does.

This trusts one runner's build, and GitHub's artifact and job outputs, for every
shard. Before, each shard relied only on the build it had made itself, so a
faulty runner could mislead one shard and now it could mislead them all.
The compiler never comes from a cache, another run or a pull request. The release, the change certificate and the Rust
witness each still bootstrap on their own runner, so a published compiler never
comes from the shared file. A local `tools/check.sh` bootstraps itself.

Some unrelated gate shell fixtures still invoke Perl.
Census, reranking, probe observations and Git projection run as checked valvalia
in the native gate. The projector uses a small C host bridge for Linux file identity,
physical hardlinks and Git plumbing; building that bridge requires a C compiler.
The public probe invokes the adjacent checked projector. A required sibling job
also runs the projection controls and the production probe/projector witness,
without Node (and without invoking Perl). A release requires both jobs on the same check attempt.
The gate exercises HTTP with an explicit valvalia client.

The exact source-package inventory CLI is `tools/programs-package-manifest.sh`.
Its checked policy decodes gzip/DEFLATE and uses a narrow Linux syscall
adapter; the launcher and native package gate require a C compiler
(`gcc libc6-dev` on Debian), not zlib. These are not compiler bootstrap
requirements. Set `VALVALIA_COMPILER` to select a built compiler.

Compiler input limits are inclusive. `--input-bytes` (128 MiB) covers the
cumulative filesystem source, module, and include reads in one compilation or
unit, or the bytes of one explicit IR input. Embedded toolchain data comes from
the compiler image. `--manifest-bytes` (16 MiB) bounds each reviewed program or
unit manifest.

Built programs trap R0008 when one stack passes 256 MiB. `--stack-bytes N` selects
another [ceiling](docs/language.md#stack-ceiling).

For archive inputs, the producer accepts `--archive-bytes` (64 MiB),
`--expanded-bytes` (256 MiB), and `--inventory-blocks` (262144 blocks of 512
bytes). Limits are inclusive. Inventory counts the whole expanded tar,
including headers, member data, and padding.

```sh
VALVALIA_GATE_JOBS=4 bash tools/check.sh
```

The gate uses four workers to exercise the process pool specimens.
Individual `valvalia test --jobs 1` suites can still run with one worker.

It compares native execution with the independent interpreter, checks serialized
IR and executable identity, runs seeded source generators, mutates and reduces
IR, and verifies compiler reproduction. Semantic tests, the runner, generators,
mutator, reducer, and process tests are valvalia programs. The interpreter shares
no checker or backend implementation.

Pushes to `work/**` and pull requests into `main` get
[quick feedback](.github/workflows/development-feedback.yml) on driver roots,
harness imports, generated tables and whitespace. The
[selector](tools/ci-change-scope.py) checks the tested tree and every commit
on a short linear branch against main. Reviewed prose needs only planning and
whitespace checks. Edits to the listed HTTP docs, World test, history change
rules, llama modules or f32 fixtures run their owning native suite with the
ordinary preflight and the run's seed bootstrap. These changes have no host-tool or
Rust comparison inputs. Other changes, including compiler, runtime, proof,
policy, mixed or uncertain changes, retain full coverage. Tags and merge
groups always run the full native and host gates. Select `full`
on a manual [check](.github/workflows/check.yml) run to request both gates.

Pull requests into `main` trigger only quick feedback. A new branch push
outside `main` supersedes earlier pushes to the same branch in the check
and witness workflows. Main pushes, tags, merge groups and manual runs
have independent concurrency groups.

When several changes are ready together, run their focused checks locally
and stack the commits on current `main` before pushing one `work/**` branch.
Check the combined diff and wait for the required checks on the stack tip.
Recheck upstream and fast-forward that exact commit. If the tip fails,
isolate the failing change locally before pushing a replacement. Watch
the main push for the landing result.

On a fast-forward, `main` [verifies branch results](tools/ci-reuse.py) for
the identical commit. Reuse requires a full check and witness on the same
branch, including the bootstrap, every partition and the host tools. Each workflow must
have passed in one attempt. The main job summaries identify the source
runs and attempts. Missing, focused or inconclusive evidence runs the
full checks again. The witness remains advisory. Releases still verify
both required jobs on the main push and reproduce the compiler from seed.

Exercise selection, reuse and partitioning with
`python3 tools/ci-change-scope-test.py`, `python3 -I tools/ci-reuse-test.py`,
`bash tools/gate-plan-test.sh`, `bash tools/bootstrap-shared-test.sh` and
`bash witness/plan-test.sh` (requires jq).

Rust is an optional witness under `witness/`. `bash witness/check.sh` compares
compiler bytes and marked source cases using Rust, with a native coordinator.
Its real-program comparison uses Node. The [advisory workflow](.github/workflows/witness.yml)
shares one digest-verified compiler within the run and divides the comparisons
among eight runners. Only the producer shard builds the Cargo crate. Dispatch
the workflow manually for all comparisons on a branch.
