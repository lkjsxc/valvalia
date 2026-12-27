"""Run from the repository root with a built valvalia compiler."""
import argparse
from itertools import product
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
COMPILER = os.environ.get("VALVALIA_COMPILER", "target/valvalia")
SOURCE = HERE / "main.vva"
START = "AAABBC"
ALLOWED = ("AC", "AB", "AC", "BC", "BC", "C")


def feasible():
    for hosts in map("".join, product("ABC", repeat=6)):
        if all(h in allowed for h, allowed in zip(hosts, ALLOWED)):
            if all(hosts.count(h) == 2 for h in "ABC"):
                yield hosts


def oracle(placements, sizes):
    def cost(hosts):
        return sum(n for n, old, new in zip(sizes, START, hosts) if old != new)

    return sorted((cost(hosts), hosts) for hosts in placements)


def row(plan):
    cost, hosts = plan
    return f"{hosts} {cost}\n".encode()


def run(source, engine, width, data, entry="main"):
    command = [COMPILER, "run", source, "--engine", engine, "--entry", entry,
               "--grant", "input", "--grant", "out", "--grant", f"threads={width}"]
    return subprocess.run(command, input=data, stdout=subprocess.PIPE, check=True).stdout


def compare(label, actual, expected):
    if actual != expected:
        raise SystemExit(f"{label}: expected {expected!r}, got {actual!r}")


def refusal(name, reason):
    result = subprocess.run([COMPILER, "check", HERE / name], capture_output=True)
    if result.returncode != 1 or b"E_AUTHORITY " + reason not in result.stderr:
        raise SystemExit(f"{name}: expected E_AUTHORITY {reason!r}, got {result!r}")


def wrong_version(path):
    text = SOURCE.read_text()
    key = "(p.cost, p.hosts)"
    compare("ranking expression count", text.count(key), 1)
    text = text.replace(key, "(moves(&p.hosts), p.cost, p.hosts)")
    path.write_text(text + """
fn moves(hosts: &[u8; 6]) -> usize {
    let mut count = 0usize;
    for i in 0usize..6 {
        if hosts[i] != b"AAABBC"[i] { count += 1; }
    }
    count
}
""")


def check(engine):
    placements = list(feasible())
    compare("feasible placements", len(placements), 4)
    cases = [tuple(map(int, line.split())) for line in (HERE / "cases.txt").read_text().splitlines()]
    cases.extend((*sizes, 4) for sizes in product((1, 2, 999), repeat=5))
    plans = [oracle(placements, sizes) for sizes in cases]
    compare("winner coverage", {p[0][1] for p in plans}, set(placements))
    compare("demo costs", [cost for cost, _ in plans[0]], [3, 6, 7, 9])
    compare("demo winner", row(plans[0][0]), b"ABACBC 3\n")
    invalid = [b"0 1 2 3 4 5", b"1 2 3 4 5 1000", b"1 2 3 4 5", b"1 2 3 4 5 6 7",
               b"1 2 3 -4 5 6", b"1 2 x 4 5 6", b""]
    lines = [" ".join(map(str, sizes)).encode() for sizes in cases]
    data = b"\n".join(lines + invalid) + b"\n"
    refusal("worker-output.vva", b"par cannot transfer capabilities")
    refusal("worker-authority.vva", b"par arms require empty authority")

    with tempfile.TemporaryDirectory() as directory:
        wrong = Path(directory) / "main.vva"
        wrong_version(wrong)
        for width in (1, 2):
            label = f"{engine} threads={width}"
            winners = run(SOURCE, engine, width, data).splitlines(keepends=True)
            audit = run(SOURCE, engine, width, data, "audit").splitlines(keepends=True)
            for i, choices in enumerate(plans):
                case = f"{label} {cases[i]}"
                compare(case, winners[i:i+1], [row(choices[0])])
                compare(case + " placements", sorted(audit[5*i:5*i+4]), sorted(map(row, choices)))
                compare(case + " join", audit[5*i+4:5*i+5], [row(choices[0])])
            errors = [b"invalid\n"] * len(invalid)
            compare(label + " main tail", winners[len(cases):], errors)
            compare(label + " audit tail", audit[5*len(cases):], errors)
            actual = run(wrong, engine, width, lines[0] + b"\n")
            compare(label + " moves first", actual, b"AACBBC 7\n")
            print(f"{label} passed {len(cases)} cases × 4 placements and winner, "
                  f"{len(invalid)} invalid lines, moves first gave AACBBC 7 instead of ABACBC 3")
    print(f"{engine} complete: 2/2 widths and 2/2 authority refusals passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["interpreter", "native"])
    check(parser.parse_args().engine)
