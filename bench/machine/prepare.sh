#!/bin/sh
set -eu
mkdir -p target/machine
cp bench/machine/driver.vva bench/machine/add.vva target/machine/
sed -n '/Index of the first maximum./,$p' examples/llama/math.vva >target/machine/math.vva
gzip -dc seed/valvalia.gz >target/machine/compiler
cd target/machine
chmod +x compiler
for fixture in add driver; do
    ./compiler ir "$fixture.vva" --no-library -o "$fixture.vvair"
done
sha256sum *.vva *.vvair compiler
