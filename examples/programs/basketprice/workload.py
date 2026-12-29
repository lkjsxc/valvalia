"""Scripts shared by the speed run and the smaller cumulative check."""


def workload(kind, mode, batches=12):
    lines = [mode]
    if kind == "contested":
        lines += ["product apple 100", "product pear 80", "product tea 120",
                  "pair A apple pear 75 1", "pair B tea apple 65 2",
                  "single C apple 30 2", "single D tea 40 3", "pair E pear tea 55 2"]
        baskets = [["apple", "pear", "tea"] * 2 for _ in range(4)]
    else:
        baskets = [[f"p{i}{j}" for j in range(6)] for i in range(4)]
        lines += [f"product {code} 100" for lane in baskets for code in lane]
        lines += [f"pair A{i} p{i}0 p{i}1 50" for i in range(4)]
        lines.append("single B p02 40")
    for lane, codes in enumerate(baskets, 1):
        lines += [f"scan {lane} {code}" for code in codes]
    for i in range(batches):
        lines += ["batch 2 1 4 3"] + [f"cancel {4*i+j}" for j in range(4, 0, -1)]
    return "\n".join(lines + ["stats", ""])
