import itertools

import oracle


def binary():
    commands = ["ask pit 1 1", "open 1 1", "ask pit 1 1", "close 1 1", "ask pit 1 1"]
    for values in itertools.product([0, 255], repeat=9):
        grid = [list(values[i:i+3]) for i in (0, 3, 6)]
        for area in (1, 4):
            yield grid, area, commands


def wider():
    grid = [[9]*7, [9, 0, 1, 2, 0, 0, 9], [9, 3, 0, 8, 1, 2, 9], [9]*7]
    yield grid, 4, ["open 0 2", "close 1 4", "open 1 4", "open 1 4", "ask left 1 1",
                    "open 2 2", "close 1 4", "close 2 2", "close 2 2", "ask rim 0 0"]


def cases(request):
    for grid, area, commands in itertools.chain(binary(), wider()):
        text = oracle.history(grid, area, commands)
        yield request("edit", grid, area, commands), text, False
