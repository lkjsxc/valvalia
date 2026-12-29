"""Physical model, independent of valvalia's sheet arithmetic."""


def parts(pages, copies, limit):
    for copy in range(1, copies + 1):
        for section, first in enumerate(range(1, pages + 1, 4 * limit), 1):
            yield copy, section, list(range(first, min(first + limit * 4, pages + 1)))


def boundaries():
    data, expected = [], []
    for n in (1, 4, 5, 8, 9):
        for tray in (1, 3):
            data.append(f"sections 1 {n} 2 2 {tray}\n")
            index = 0
            for c, s, pages in parts(n, 2, 2):
                blanks = -len(pages) % 4
                size = (len(pages) + blanks) // 4
                expected.append(f"section {c} {s} {pages[0]} {len(pages)} {size} {blanks}\n")
                for depth in range(1, size + 1):
                    expected.append(f"key {index} {c} {s} {depth}\n")
                    index += 1
    return "".join(data).encode(), "".join(expected).encode()
