"""Index each legal pair by both endpoints. No directional shift search."""
from dataclasses import dataclass


@dataclass
class Scene:
    w: int
    h: int
    d: int
    r: int
    margin: int
    left: list
    right: list

    def request(self, mode, *args):
        values = [mode, 42, self.w, self.h, self.d, self.r, self.margin, *args]
        for base in range(0, len(self.left), self.w):
            for image in (self.left, self.right):
                values.extend(image[base:base+self.w])
        return " ".join(map(str, values))

    def graph(self):
        endpoints = [[[] for _ in self.left] for _ in range(2)]
        for y in range(self.r, self.h-self.r):
            for a in range(self.r, self.w-self.r):
                for b in range(self.r, self.w-self.r):
                    if 0 <= a-b <= self.d:
                        i, j = y*self.w+a, y*self.w+b
                        endpoints[0][i].append((a-b, b))
                        endpoints[1][j].append((a-b, a))
        return [[sorted(cell) for cell in side] for side in endpoints]

    def query(self, mode, side, x, y):
        edges = self.graph()[side][y*self.w+x]
        if mode == 3:
            n = len(edges)
            reply = "".join(f"{i} {n-i} {n-i}\n" for i in range(n+1))
            return self.request(mode, side, x, y), reply
        result = "".join(f"{d} {other} {y}\n" for d, other in edges)
        return self.request(mode, side, x, y), result or "border\n"


def textured(w=7, h=5, d=4, r=1, margin=1):
    a = [(i*71 + i*i*13) % 256 for i in range(w*h)]
    b = [a[min(i+1, i//w*w+w-1)] for i in range(w*h)]
    return Scene(w, h, d, r, margin, a, b)


def points(mode):
    for p in (textured(), textured(5, 5, 4, 2), textured(4, 1, 3, 0), textured(3, 1, 0, 0)):
        for side in range(2):
            for y in range(p.h):
                for x in range(p.w):
                    yield p.query(mode, side, x, y)
