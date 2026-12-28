#!/bin/sh
# Run the same five task bodies under Rust's scoped threads. The Rust adapter
# has no linear obligation. The negative cases belong to valvalia's own gate.
set -eu
cd "$(dirname "$0")/.."
mkdir -p target
work=$(mktemp -d target/task-witness.XXXXXX)
count=0
finish() {
    status=$?
    rm -rf -- "$work"
    if [ "$status" = 0 ] && [ "$count" = 5 ]; then
        echo "task witness complete ($count/5)"
    else
        echo "task witness failed ($count/5, exit $status)" >&2
        exit 1
    fi
}
trap finish EXIT
trap 'exit 1' HUP INT TERM
cat > "$work/twins.rs" <<'RS'
mod task {
    pub struct Join<T>(T);
    impl<T> Join<T> {
        pub fn join(self) -> T { self.0 }
    }

    pub fn spawn<T: Send, U, F: FnOnce() -> T + Send, G: FnOnce() -> U>(
        worker: F, local: G,
    ) -> (Join<T>, U) {
        std::thread::scope(|scope| {
            let child = scope.spawn(worker);
            let here = local();
            (Join(child.join().unwrap()), here)
        })
    }

    pub fn update<S: Sync, T: Send, U, F: FnOnce(&S) -> T + Send, G: FnOnce(&S) -> U>(
        state: &mut S, worker: F, local: G, commit: impl FnOnce(&mut S, T, U),
    ) {
        let (first, second) = std::thread::scope(|scope| {
            let snapshot = &*state;
            let child = scope.spawn(move || worker(snapshot));
            let here = local(snapshot);
            (child.join().unwrap(), here)
        });
        commit(state, first, second);
    }
}
RS
cases='owned shared update nested transfer'
for name in $cases; do
    file=tests/conformance/task/$name.vva
    echo "mod $name {"
    sed -e 's/^use std::task;$/use super::task;/' \
        -e 's/^fn main(threads: Threads)/pub fn run()/' "$file"
    echo '}'
done >> "$work/twins.rs"
echo 'fn main() {' >> "$work/twins.rs"
for name in $cases; do
    value=$(sed -n 's|^// expect: value \([0-9][0-9]*\)$|\1|p' "tests/conformance/task/$name.vva")
    test -n "$value"
    echo "assert_eq!($name::run(), $value); println!(\"$name $value\");"
done >> "$work/twins.rs"
echo '}' >> "$work/twins.rs"
"${RUSTC:-rustc}" --edition=2021 "$work/twins.rs" -o "$work/twins"
"$work/twins" > "$work/results"
cat "$work/results"
count=$(wc -l < "$work/results")
