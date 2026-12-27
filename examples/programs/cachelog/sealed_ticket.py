import subprocess
from check import HERE, OK, STREAM, TIMEOUT, bulk, replicated, request, run, same, seal, u64
from compare import cas, stamped
from overlap import reject
from preflight import durable
from receipts import packet
from stalled import directory


def sealed_ticket(suite):
    root = replicated(suite)
    (root / "identity").write_bytes(seal(b"CLD\1\1" + u64(STREAM)))
    (root / "lock").touch()
    raw = request(*cas(1, (0, b"SET", b"x", b"v")))
    reply = b"*1\r\n" + OK
    image = stamped({b"x": b"v"}, 1, [(b"x", 1)], raw, reply)
    observed = bulk(packet(request(*cas(2, (1, b"SET", b"x", b"later"))), reply))
    ir = suite.emit(HERE / "confirm.vva", "confirm")
    cmd = [*suite.command(ir), "--grant", f"root={root}", "--grant", "input",
           "--grant", "out", "--grant", "status"]
    for stored, reason in [(durable(image[:-1]+bytes([image[-1]^1])), b"snapshot-checksum"),
                           (durable(image)[:-1], b"replica-checksum"), (durable(image), None)]:
        (root / "replica").write_bytes(stored)
        before = directory(root)
        res = subprocess.run(cmd, input=observed, capture_output=True, timeout=TIMEOUT)
        if reason:
            same((res.returncode, res.stdout.split()[:2]), (1, [b"REFUSED", reason]))
        else:
            same((res.returncode, res.stdout), (0, u64(1) + packet(raw, reply)))
        same(directory(root), before)
    suite.passed("36.reopen", "corrupt outer and inner checksums, newer observation cannot replace synced ticket")
    error = reject(suite, "confirm.vva", "network.vva",
                   "crate::durable::Durable::reopen(root, &observed.client)",
                   "Ok(crate::durable::Durable { cursor: observed.number, packet: observed.encode() })",
                   "E_SEAL only the defining unit may access a sealed representation through a declared member of durable::Durable in network::confirm")
    suite.passed("36.seal", error)
