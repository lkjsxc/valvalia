#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
compiler=${VALVALIA_COMPILER:-target/valvalia}
mkdir -p target
"$compiler" runtime-ir > target/unit-native-runtime.vvair
"$compiler" build src/unit_native_main.vva --library-dir library --no-store -o target/unit-native-contracts
target/unit-native-contracts
