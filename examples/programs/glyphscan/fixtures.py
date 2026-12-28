"""Original outlines in eighths of an em. No external fonts."""
from struct import pack


def rect(x, y, w, h, reverse=False):
    corners = [(x+w,y), (x+w,y+h), (x,y+h)]
    if reverse:
        corners.reverse()
    return bytes([0,x,y] + [v for p in corners for v in (1,*p)] + [3])


def font():
    shapes = [
        (4, b""),
        (6, rect(0,0,5,3)+rect(1,1,3,1,True)),
        (7, bytes([0,0,6,2,3,0,6,6,1,0,6,3])),
        (5, rect(0,0,3,3)+rect(2,1,2,3)),
        (5, bytes([0,0,0,2,2,2,4,4,2,4,4,4,4,3])),
        (5, bytes([0,0,0,1,4,4,1,0,4,3])),
    ]
    cmap = bytes([32,0,65,2,66,3,68,4,79,1,86,5])
    glyphs = b"".join(pack("<BH", a, len(s))+s for a,s in shapes)
    pairs = bytes([5,2,15,1,5,17,2,5,14])
    base = 10 + len(cmap)
    return b"GS1" + pack("<BHHH", len(shapes), 10, base, base+len(glyphs)) + cmap + glyphs + pairs


def cases():
    data = font()
    yield data
    yield data[:9]
    for offset, value in [(0,0),(4,9),(6,11),(8,255),(11,8),(12,32),
                          (22,0),(23,255),(28,1),(29,33),(-3,9),(-1,50)]:
        bad = bytearray(data)
        bad[offset] = value
        yield bytes(bad)


def envelope():
    return b"".join(pack("<H",len(d))+d for d in cases())


def cover():
    """Independent unit squares, union, subtraction and half-plane."""
    from fractions import Fraction
    for idx, w in [(0,4), (1,6), (3,5), (4,5), (5,5)]:
        for y in range(6):
            for x in range(w):
                a = Fraction(0)
                if idx == 1:
                    a = Fraction(x < 5 and y < 3) - Fraction(y == 1 and 1 <= x < 4)
                if idx == 3:
                    a = Fraction((x < 3 and y < 3) or (2 <= x < 4 and 1 <= y < 4))
                if idx == 5 and y < 4:
                    a = min(1, max(0, Fraction(2*(y-x)+1, 2)))
                yield int(a*255+Fraction(1,2))


def page():
    data = font()
    blocks = [
        (-2, -1, 37, 8, 9, 3, 3, 3, 232, b"AV O B V A V"),
        (5, 14, 36, 11, 12, 2, 2, 99, 211, b"OAV B"),
        (2, 24, 43, 14, 14, 0, 1, 17, 255, b"BVO"),
    ]
    result = b"GP1" + pack("<HHBBH", 43, 33, 245, len(blocks), len(data)) + data
    for *fields, text in blocks:
        result += pack("<hhH6BH", *fields, len(text)) + text
    return result


if __name__ == "__main__":
    import sys
    sys.stdout.buffer.write(page())


def dot_batch(count, split=False):
    shape = rect(0, 0, 1, 1)
    return (pack("<IB", count, split) + b"GS1" + pack("<BHHH", 1, 10, 12, 15+len(shape))
            + bytes([46, 0]) + pack("<BH", 2, len(shape)) + shape)
