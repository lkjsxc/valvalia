"""Small independent terrain model. Coordinates are implicit in row-major ids."""


def adjacent(w, h, cell):
    r, c = divmod(cell, w)
    return [y*w+x for y, x in ((r-1, c), (r, c-1), (r, c+1), (r+1, c))
            if 0 <= x < w and 0 <= y < h]


def edges(w, h):
    return {i for i in range(w*h) if len(adjacent(w, h, i)) < 4}


def near(grid):
    h, w = len(grid), len(grid[0])
    outlets = edges(w, h)
    return "".join(f"{i} {'edge' if i in outlets else 'inside'} {adjacent(w, h, i)}\n"
                   for i in range(w*h))
