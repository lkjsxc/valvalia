#!/bin/sh
# Run with a local tokio-rs/mini-redis checkout. Only the temporary copy changes.
set -eu
upstream=${1:?pass a mini-redis checkout}
output=${2:?pass a new transcript path}
pin=3d93b42bc363220f85af4fc9e1bebd35b588a4a3
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git -C "$upstream" archive "$pin" > "$tmp/source.tar"
tar -C "$tmp" -xf "$tmp/source.tar"
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-"$tmp/target"}
export CARGO_BUILD_JOBS=1
cargo test --locked --manifest-path "$tmp/Cargo.toml" --test server --test frame_validation -- --test-threads=1

# Run the unmodified server on a port chosen by the kernel.
cat > "$tmp/examples/loopback.rs" <<'RS'
#[tokio::main(flavor = "current_thread")]
async fn main() {
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    println!("{}", listener.local_addr().unwrap().port());
    mini_redis::server::run(listener, std::future::pending::<()>()).await;
}
RS
cargo build --locked --manifest-path "$tmp/Cargo.toml" --example loopback
python3 -B - "$here" "$CARGO_TARGET_DIR/debug/examples/loopback" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from check import loopback
loopback([sys.argv[2]])
PY

# Give the test access to the private purge operation without changing its body.
cp "$here/reference.rs" "$tmp/src/reference.rs"
cat >> "$tmp/src/db.rs" <<'RS'

#[cfg(test)]
#[path = "reference.rs"]
mod reference;
RS
cargo test --locked --manifest-path "$tmp/Cargo.toml" --lib expiration_reference
echo "9b5ecf18fd1f2139c41a3e2a38eecfb383afe72638dc14f23baf037ac92445bc  $tmp/expected.resp" | sha256sum -c -
(set -C; cat "$tmp/expected.resp" > "$output")
echo 'complete, 8 upstream tests, 1 loopback run, 1555 traces and 2 timer controls'
