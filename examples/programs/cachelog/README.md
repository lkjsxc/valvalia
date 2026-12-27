# Cache Log

Run from the repository root with `VALVALIA_COMPILER` set to a built valvalia.
The [checks](check.py) need Python 3, Git, tar, and Cache Carry at
`ef4307932d5a22375814a7a417f6896d7e43825e` in local history. They export that
client and its license under a temporary directory in target.

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/cachelog/check.py interpreter --through 1
nice -n 19 ionice -c 3 python3 -B examples/programs/cachelog/check.py native --through 1
mkdir -p target
root=$(mktemp -d target/cachelog.XXXXXXXX)
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/cachelog/main.vva \
  --engine native --grant listener=127.0.0.1:0 --grant clock --grant ready --grant out --grant "store=$root"
```

The writer prints its loopback port. Use disposable private roots and trusted
local clients only. No authentication. The RESP subset takes arrays of one to
three bulk strings. Names are ASCII case insensitive. GET, DEL and INCR take
one UTF-8 key of 1..64 bytes. SET adds a raw 0..4096 byte value. INCR parses
signed i64 decimal, starting missing counters at zero. DEL returns 0 or 1.
STOP is a test hook that sends OK and exits, closing all peers.

Four clients share a 32-key table. The [readiness loop](service.vva) uses
30-second deadlines per receive and reply phase, 8192 queued bytes per peer,
up to eight requests per borrowed batch and four digits per RESP length.
Framing errors close a peer after an error. A complete invalid command
returns an error and leaves later requests usable. Earlier accepted commands
stand. The [decoder](resp.vva) and [visitor](command.vva) release all borrowed
slices before [compaction](peer.vva). The implementation uses the readiness
and bulk framing conventions of the earlier mini-redis specimen at
`6a2fa9403`. Cache Log uses its own parser and table.
