"""Check rejection causes, edits, ledger reconstruction and preview parity."""
from campaign_check import LEVELS, states


def receipt(batch, orders, a, b, *, plates=(0, 0), gain=(0, 0), cave=(0, 0)):
    before = batch.board
    after, mask = before.advance(orders)
    assert mask == (a == 0) + 2 * (b == 0)
    values = (*orders, a, b, *plates, *gain, *cave)
    record = "A " + " ".join(map(str, values)) + " " + after.record()
    batch.add(f"A {orders[0]} {orders[1]}", record)
    batch.add("S", before.record())
    batch.tick(*orders)
    batch.add(f"Y {after.time}", record)


def explanations(batch):
    batch.start("M 5 1 8 0 4 1 4 04002 00001")
    receipt(batch, (2, 4), 15, 15)
    receipt(batch, (2, 0), 16, 0)
    receipt(batch, (1, 11), 2, 12)
    receipt(batch, (5, 6), 7, 8)
    receipt(batch, (0, 2), 0, 0, cave=(1, 0))
    receipt(batch, (2, 4), 4, 4)
    receipt(batch, (7, 7), 10, 10)
    batch.add("Z", "Z 1 0 0 0 0 0 0 0 6 / 1 1 0 0 0 0 0 0 5 / 1 0")
    batch.add("Y 0", "E Y 1 history")
    batch.add("Y 8", "E Y 1 history")
    batch.start("M 4 1 6 0 4 2 2 0402 0100")
    receipt(batch, (2, 4), 14, 14)
    receipt(batch, (9, 11), 0, 17)
    receipt(batch, (9, 11), 13, 13)
    batch.start("M 5 1 4 0 1 3 2 05602 00001")
    receipt(batch, (2, 4), 0, 5, plates=(0, 1))
    receipt(batch, (4, 4), 1, 0, plates=(1, 1))
    batch.start("M 4 1 6 0 4 3 2 0012 1100")
    receipt(batch, (5, 4), 0, 3)
    receipt(batch, (5, 4), 6, 3)
    receipt(batch, (2, 4), 0, 3)
    receipt(batch, (6, 4), 9, 3)
    batch.start("M 3 1 3 0 4 1 10 032 001")
    receipt(batch, (7, 0), 0, 0, gain=(0, 1))
    receipt(batch, (7, 0), 11, 0)
    batch.start("M 4 1 4 0 4 1 4 0402 0100")
    receipt(batch, (2, 2), 0, 0, cave=(1, 1))
    batch.add("Z", "Z 0 1 0 0 0 0 0 0 0 / 0 1 0 0 0 0 0 0 0 / 1 1")
    batch.add("A 0 0", "E A 0 terminal")
    batch.add("X 1 9 2", states("M 4 1 4 0 4 1 4 0402 0100", "9", "2")[-1].record())
    batch.add("P", "R 9 2")

    batch.start(LEVELS[0])
    won = states(LEVELS[0], "526400000", "000452226")[-1]
    batch.add("W 5264 0004", states(LEVELS[0], "5264", "0004")[-1].record())
    batch.add("W 00000 52226", won.record())
    batch.add("Z", "Z 5 2 0 0 0 1 1 0 0 / 3 4 0 0 0 1 0 1 0 / 0 0")
    batch.add("X 1 0 0", states(LEVELS[0], "026400000", "000452226")[-1].record())
    batch.add("X 1 5 0", won.record())
    batch.add("X 0 0 0", "E X 1 history")

    mission = "M 2 1 4 0 0 1 0 20 10"
    batch.start(mission)
    batch.add("W - -", "E W 1 length")
    batch.add("W 560 000", "E W 1 past-end")
    batch.add("P", "R - -")
    batch.add("W 500 000", states(mission, "500", "000")[-1].record())
    batch.add("X 2 6 0", "E X 1 past-end")
    batch.add("P", "R 500 000")
