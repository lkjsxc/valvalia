"""Regression controls drawn from the frozen classifier catalog."""
from hashlib import sha256

from cases import DEMO, fixed, limited, malformed
from catalog import ANSWER, encode
from routes import batches, compare, require, run
from work import replay


def classifier(commands):
    # Include two valid cases on either side of malformed records. Keep the
    # last two budget variants together to exercise record-local reset.
    inputs = fixed() + malformed() + [DEMO] + list(limited())
    results = [replay(record) for record in fixed()] + ["error"] * len(malformed())
    results.extend([replay(DEMO), *map(replay, limited())])
    require(results[-2:] == ["exhausted 165 " + ANSWER, "unique 166 " + ANSWER], "165/166")
    outputs = batches(commands, encode(inputs))
    for name in ("native", "interpreter"):
        compare("regression " + name, encode(results), outputs[name])
    reports = encode(case + "\t" + row for case, row in zip(inputs, results))
    ok = run(commands["rust"] + ["result"], reports)[0]
    compare("old mathematical classes", b"true\n" * len(inputs), ok)
    independent = outputs["rust"].decode("ascii").splitlines()
    require(len(independent) == len(inputs) == 60, "classifier control count")
    for row, answer in zip(results, independent):
        if not row.startswith("exhausted "):
            require(row.split()[0] == answer.split()[0], (row, answer))
        if row.startswith("unique "):
            require(row.split()[2] == answer.split()[1], (row, answer))
    require(len(set(independent[-2:])) == 1, "Rust budget invariance")
    print("classifier regression", len(inputs), sha256(reports).hexdigest())
    return len(inputs)


if __name__ == "__main__":
    import sys
    import validation
    from routes import routes

    stage = int(sys.argv[2])
    checks = {2: (1670, validation.check)}
    population, check = checks[stage]
    total = population + 60
    done = 0
    try:
        commands = routes(sys.argv[1])
        done += classifier(commands)
        check(commands)
        done += population
        require(done == total, "checkpoint incomplete")
    except Exception as error:
        print(f"failed expected={total} completed={done} reason", str(error)[:320])
        raise
    print(f"complete expected={total} completed={done} step={stage} routes=3 reason=matched")
