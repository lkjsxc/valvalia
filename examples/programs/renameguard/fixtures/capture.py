y = 7
def outer(x):
    def inner():
        return y
    return x
