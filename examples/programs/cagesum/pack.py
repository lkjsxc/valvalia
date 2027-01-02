"""Stream deterministic B1 records. The caller owns both binary files."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import resource
from time import perf_counter

from routes import require, routes, run

MAX_FRAME = 4_000_064
MAX_EVIDENCE = 2_000_000


class Pack:
    def __init__(self, command, timeout=900):
        self.command = command
        self.timeout = timeout
        self.seconds = {k: 0.0 for k in ("generate", "solve", "verify", "replay")}

    def one(self, phase, request):
        require(len(request) <= MAX_FRAME and b"\n" not in request, "request framing")
        response, elapsed = run(self.command, request + b"\n", self.timeout)
        self.seconds[phase] += elapsed
        require(response.endswith(b"\n") and response.count(b"\n") == 1, "answer framing")
        require(len(response) <= MAX_EVIDENCE + 1 and response != b"error\n", phase + " refused")
        return response[:-1]

    def generate(self, key):
        journal = self.one("generate", b"J\t" + key)
        parts = journal.split(b"~", 3)
        require(len(parts) == 4 and parts[0] == b"J1", "journal framing")
        puzzle = parts[2]
        proof = self.one("solve", b"P\t" + puzzle)
        result = self.one("verify", b"K\t2000000\t8\t81\t" + puzzle + b"\t" + proof)
        require(result == b"unique", "final proof")
        return journal, proof

    def replay(self, key, journal, proof):
        result = self.one("replay", b"L\t" + key + b"\t" + journal + b"\t" + proof)
        require(result == b"ok", "pack replay")


def seed(raw):
    require(raw.endswith(b"\n") and len(raw) <= 14, "seed framing")
    key = raw[:-1]
    parts = key.split(b"\t")
    require(len(parts) == 3, "seed fields")
    width, value, credits = parts
    require(width in (b"4", b"9") and len(value) <= 9 and value.isdigit() and
            str(int(value)).encode("ascii") == value and len(credits) == 1 and
            b"1" <= credits <= b"8", "noncanonical seed")
    return key


def transfer(command, seeds, pack, mode, timeout=900):
    """Create an empty pack, resume a matching prefix, or verify a complete pack.

    Both streams must begin at offset zero. The pack must be seekable.
    The writer flushes one LF-terminated record at a time. A partial final
    row can only be extended by the exact missing suffix of the next row.
    """
    require(mode in ("create", "resume", "replay"), "mode")
    require(pack.tell() == 0 and (mode != "create" or not pack.read(1)), "expected empty output")
    worker = Pack(command, timeout)
    checksum = sha256()
    digest = sha256()
    count = generated = replayed = 0
    frame_max = proof_max = proof_total = journal_total = 0
    proof_min = MAX_EVIDENCE
    begin = perf_counter()
    while True:
        raw = seeds.readline(15)
        if not raw:
            break
        count += 1
        require(count <= 999999999, "too many records")
        key = seed(raw)
        digest.update(raw)
        head = b"B1\t" + str(count).encode("ascii") + b"\t" + key + b"\t"
        old = pack.readline(MAX_FRAME + 1)
        require(len(old) <= MAX_FRAME, "pack row too long")
        if old.endswith(b"\n"):
            require(old.startswith(head), ("record key", count))
            evidence = old[len(head):-1].split(b"\t", 2)
            require(len(evidence) == 2 and all(0 < len(x) <= MAX_EVIDENCE for x in evidence),
                    ("record fields", count))
            journal, proof = evidence
            worker.replay(key, journal, proof)
            row = old
            replayed += 1
        else:
            require(mode != "replay", ("missing complete record", count))
            journal, proof = worker.generate(key)
            row = head + journal + b"\t" + proof + b"\n"
            require(len(row) <= MAX_FRAME and row.startswith(old), ("invalid fragment", count))
            tail = row[len(old):]
            pack.seek(pack.tell())
            require(pack.write(tail) == len(tail), "short pack write")
            pack.flush()
            generated += 1
        frame_max = max(frame_max, len(row))
        proof_min = min(proof_min, len(proof))
        proof_max = max(proof_max, len(proof))
        proof_total += len(proof)
        journal_total += len(journal)
        checksum.update(row)
    require(pack.read(1) == b"", "pack has extra data")
    return dict(records=count, generated=generated, replayed=replayed, peak_frame_bytes=frame_max,
                proof_min_bytes=proof_min if count else 0, proof_max_bytes=proof_max,
                proof_total_bytes=proof_total, journal_total_bytes=journal_total,
                seed_sha256=digest.hexdigest(), pack_sha256=checksum.hexdigest(),
                phase_seconds=worker.seconds, elapsed_seconds=perf_counter()-begin)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("build", type=Path)
    p.add_argument("route", choices=["native", "interpreter", "rust"])
    p.add_argument("mode", choices=["create", "resume", "replay"])
    p.add_argument("seeds", type=Path)
    p.add_argument("pack", type=Path)
    p.add_argument("--timeout", type=int, default=900, help="seconds per command")
    args = p.parse_args()
    require(args.timeout > 0, "positive timeout required")
    command = routes(args.build, announce=False)[args.route]
    access = {"create": "x+b", "resume": "r+b", "replay": "rb"}
    with args.seeds.open("rb") as seeds, args.pack.open(access[args.mode]) as output:
        report = transfer(command, seeds, output, args.mode, args.timeout)
    report["driver_peak_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    report["child_peak_kib"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
