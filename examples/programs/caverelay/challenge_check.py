from oracle import Board
from plan_check import exhaustive
from season_check import compare, decode, trace


def challenges(run, root):
    # Specify the expected boards independently rather than deriving them
    # from the generator's seed arithmetic.
    cases = [
        (0, "M 5 1 4 0 1 4 0 00210 10000"),
        (6, "M 5 1 4 0 2 4 0 00210 10000"),
        (10, "M 6 1 5 3 3 5 0 200010 000100"),
        (35, "M 7 1 6 4 5 6 0 2444010 0000100"),
    ]
    for seed, mission in cases:
        board = Board(mission)
        horizon = board.limit
        def solve(d):
            wild = "?" * d
            return exhaustive(f"plan 1 - - {d} 1024 4096 {wild} {wild}", board)[0]
        full = solve(horizon)
        shorter = solve(horizon - 1)
        assert shorter.startswith("none ")
        if seed == 0:
            assert full.startswith("none ")
            expected = ["rejected 0"]
        else:
            _, a, b, *_ = full.split()
            final, rows = trace(board, decode(a, b))
            assert final.status == 1 and final.time == horizon
            expected = [f"challenge {seed} {shorter}", mission, f"R {a} {b}", *rows]
        compare(run(root, [f"challenge {seed} 4096"]), expected)
    compare(run(root, ["challenge 6 0", "challenge 36 512"]), ["cut 0", "E challenge 1 number"])
    print("challenges 3 witnessed, 1 infeasible, 1 cutoff, 1 outside domain")
