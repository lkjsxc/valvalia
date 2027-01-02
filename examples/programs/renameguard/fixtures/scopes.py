y = 7
def f(x):
    a = z + y
    x = x + 1
    z = x
    def g():
        return z + f(x) + missing
    return g()
def h():
    z = y
    return z + missing
y = h()
