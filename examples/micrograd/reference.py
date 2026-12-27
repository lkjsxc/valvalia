"""Run with a checkout of karpathy/micrograd at 7bc720e951fe422b8f8814aa5aa1b64121d26b4c."""
import hashlib
from pathlib import Path
import sys

root = Path(sys.argv[1]).resolve()
for name, digest in [
    ("micrograd/__init__.py", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
    ("micrograd/engine.py", "95f19fa3734458d868e067d770f0773027763a2f654900bfbc1df8c5413acf84"),
    ("micrograd/nn.py", "f54453501abc4fd38ae724a8b378d6a5d23bfdd0a49c77e619b95f86ad16594d"),
    ("test/test_engine.py", "27142177f5badd0f3aa0ae1a78ae91b0017cd08d9e44a3e0f774142c0f53d531"),
]:
    if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
        raise SystemExit(f"unexpected upstream input {name}")

sys.path.insert(0, str(root))
from micrograd.engine import Value
from micrograd.nn import MLP

# The two Value calculations from test/test_engine.py.
x = Value(-4.0)
z = 2 * x + 2 + x
q = z.relu() + z * x
h = (z * z).relu()
y = h + q + q * x
y.backward()
print("sanity", y.data, x.grad)

a = Value(-4.0)
b = Value(2.0)
c = a + b
d = a * b + b**3
c += c + 1
c += 1 + c + (-a)
d += d * 2 + (b + a).relu()
d += 3 * d + (b - a).relu()
e = c - d
f = e**2
g = f / 2.0
g += 10.0 / f
g.backward()
# Set iteration may change the final bit of an accumulated gradient.
print("more", g.data, round(a.grad, 10), round(b.grad, 10))

x = Value(3.0)
y = x*x + x
y.backward()
print("shared", y.data, x.grad)
x.grad = 0
y = x + x
y.backward()
print("reuse", y.data, x.grad)

x = Value(2.0)
z = x*x
y = z*3 + z**2
y.backward()
print("diamond", y.data, z.grad, x.grad)

net = MLP(2, [2, 1])
params = net.parameters()
for p, v in zip(params, [0.5, -0.25, 0.25, -0.5, 0.25, 0.0, -0.75, 0.5, 0.125], strict=True):
    p.data = v
inputs = [2.0, -1.0]
y = net(inputs)
loss = (y - 0.5)**2
loss.backward()
print("forward", y.data, loss.data)
print("grad", *(p.grad for p in params))
for p in params:
    p.data -= 0.125 * p.grad
print("updated", *(p.data for p in params))
net.zero_grad()
print("zero", *(p.grad for p in params))
print("next", net(inputs).data)
