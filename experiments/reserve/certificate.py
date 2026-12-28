"""Untrusted candidate evidence from the reserve reader, including failed exits."""

import hashlib
import re

from reader import MAX, Owner, Trace, Trap, Unit, Unknown, advise


def site(location):
    # Preserve the complete numeric caller chain, independent of line numbers.
    return "/".join(re.findall(r"f[0-9]+\.[0-9]+", location))


def inventory(ir, req, unit):
    root = unit.bind(req.name, req.param)
    todo, closure = [root], set()
    while todo:
        index = todo.pop()
        if index not in closure:
            closure.add(index)
            todo.extend(int(w[1]) for _, op, w in unit.functions[index].code if op == "call")
    rows = [[i, pc, op, *args] for i in sorted(closure)
            for pc, (_, op, args) in enumerate(unit.functions[i].code)
            if op in ("call", "borrow", "read", "assign", "struct", "binary",
                      "if", "drop", "drop-if", "return", "trap")]
    return {"ir": hashlib.sha256(ir.encode()).hexdigest(),
            "request": [req.name, req.param, "cancel_after_each", req.slots],
            "provider": [root, 0, unit.functions[root].locals[0][1], unit.pool],
            "sites": rows}


class Recording(Trace):
    def __init__(self, *args):
        super().__init__(*args)
        self.writes = []
        self.settlements = []

    def store(self, place, value):
        super().store(place, value)
        self.writes.append([site(self.site), self.root, 0, int(place[2]), value])

    def action(self, target, args, callers):
        result = super().action(target, args, callers)
        if isinstance(args[0], Owner):
            owner = args[0]
            self.settlements.append([site(owner.acquisition), site(self.site),
                                     args[2], self.cleanup[owner.ordinal][1]])
        return result


def record(path):
    trace = Recording(path.unit, path.root, path.stop, MAX)
    trace.run()
    failures = []
    for failure in path.failures:
        short = Recording(path.unit, path.root, path.stop, failure.high)
        try:
            short.run()
        except Trap as err:
            failures.append([failure.low, failure.high, site(failure.attempt.path),
                             site(short.site), str(err), *short.fields[1:],
                             [site(o.acquisition) for o in short.stack]])
        else:
            raise Unknown("lost failure on replay")
    return {"stop": path.stop, "exit": site(trace.site), "peak": trace.peak,
            "owners": [[site(o.acquisition), o.held] for o in trace.owners],
            "settlements": trace.settlements, "writes": trace.writes,
            "guards": [[site(a.path), a.live, a.need] for a in trace.attempts],
            "failures": failures}


def produce(ir, req):
    unit = Unit(ir)
    cert = inventory(ir, req, unit)
    answer = advise(unit, req.name, req.param, req.slots)
    if not answer.paths:
        raise Unknown(answer.reason)
    cert["paths"] = [record(p) for p in answer.paths]
    cert["minimum"] = answer.minimum
    return cert
