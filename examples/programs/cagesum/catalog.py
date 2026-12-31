"""Recreate the frozen, ordered round-five cases and witness identities."""
import json
import sys
from hashlib import sha256

from cases import DEMO, SEEDS, fixed, limited, malformed, nine, small
from work import replay

# No LF after the final budget record. A CR in the last malformed ordinary
# record is part of the input. Do not use universal newline conversion.
INPUTS = {
    "ordinary": "d9b4bf50ba9f425735dd4cf5a7be383e3ba180162da2dfad640a7e138604c772",
    "budget": "d76035cddfebc2ee4af8584c11164d39996894d264473d10a9aa7f9754c2227f",
}
CATALOG = "f3236837fb76c7755f5b4e0be9d50bf58f0c114645b97dc507fc5ef659a7ca3e"
ANSWER = "367521948251498367948637251896375124124986735735214896683752419572149683419863572"


def cases():
    ordinary = fixed() + [nine(seed) for seed in SEEDS] + [DEMO] + list(small())
    valid = len(ordinary)
    return {"ordinary": (ordinary + malformed(), valid), "budget": (list(limited()), 30)}


def encode(lines):
    return "".join(line + "\n" for line in lines).encode("ascii")


def input_bytes(batch, lines):
    data = encode(lines)
    if batch == "budget":
        data = data[:-1]
    if sha256(data).hexdigest() != INPUTS[batch]:
        raise ValueError(f"{batch} input drift")
    return data


def number(field):
    return int(field) if field.isdecimal() and len(field) <= 9 else None


def catalog(batches):
    rows = []
    for name, (records, valid) in batches.items():
        input_bytes(name, records)
        for index, record in enumerate(records, 1):
            ok = index <= valid
            result = replay(record).split() if ok else ["error"]
            head = (record + "  ").split(" ", 2)
            item = dict(batch=name, index=index, record=record,
                        width=number(head[0]),
                        limit=number(head[1]), result=result[0],
                        nodes=int(result[1]) if ok else None,
                        witnesses=[sha256(w.encode()).hexdigest() for w in result[2:]])
            rows.append(json.dumps(item, separators=(",", ":")))
    return encode(rows)


if __name__ == "__main__":
    batches = cases()
    if len(sys.argv) == 1:
        data = catalog(batches)
        if sha256(data).hexdigest() != CATALOG:
            raise ValueError(f"catalog drift {sha256(data).hexdigest()}")
    else:
        group = sys.argv[1]
        data = input_bytes(group, batches[group][0])
    sys.stdout.buffer.write(data)
