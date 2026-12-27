# micrograd

At `x = 3`, `x*x+x` gives 12. Its derivative is 7. Both inputs of the
multiply point to the same node, so the backward pass must add 3 twice.
Skipping the second addition leaves the result at 12 and the derivative at 4.

This is a translation of Andrej Karpathy's [micrograd](https://github.com/karpathy/micrograd/tree/7bc720e951fe422b8f8814aa5aa1b64121d26b4c)
under the [MIT licence](LICENSE). Run from the repository root.

```sh
target/valvalia run examples/micrograd/main.vva --grant out
python3 examples/micrograd/check.py target/valvalia
```

[The tape](engine.vva) stores f64 values and operations in an arena.
Each operand already exists when its user is recorded. A reverse scan
therefore visits each active node once, after its users. Each binary
operation issues two updates. The private accumulator consumes them one
at a time. Only [the driver](main.vva) needs output authority.

[The check](check.py) runs the interpreter and native engine against
[the Python results](expected). It also makes temporary copies to test
three mistakes.

- With `linear` removed from `Pending`, a return after the first update
  compiles and gives 4. Restoring that one keyword makes the compiler
  refuse the same return with `E_OBLIGATION`.
- A multiply that creates only one update for equal handles compiles
  even with `linear`. The numerical check catches the 4 on both engines.
- A node from a separately constructed tape fails at the multiply
  with `E_BRAND`.

The two [upstream cases](https://github.com/karpathy/micrograd/blob/7bc720e951fe422b8f8814aa5aa1b64121d26b4c/test/test_engine.py)
use exact equality for sanity and absolute error below `1e-6` for
`more`. All other comparisons are exact. They cover the repeated operand,
a new root on the same tape, a diamond and a [2-2-1 network](nn.vva).
The network uses supplied weights and biases in parameter order, ReLU
in the hidden layer and a linear output. One squared-error step at rate
0.125 changes the prediction from −1 to 0.5. The check includes all nine
gradients, all nine updated parameters and all nine values after `zero_grad`.

The port uses explicit tape calls and vectors even for single outputs.
It retains nodes until the tape is dropped. It omits Python operator
dispatch, display methods, random initialization and the notebooks.
The cases cover finite real arithmetic with defined powers and divisions.

To reproduce the reference with Python 3.10 or later, point the command
at the pinned upstream checkout. [The script](reference.py) checks the
input hashes and runs the original Python package on the two test
expressions and the additional cases. It rounds the two `more` gradients
to ten decimal places because Python set order can change their low bits.
It uses micrograd directly and does not run the upstream PyTorch comparisons.

```sh
python3 -I -B examples/micrograd/reference.py /path/to/micrograd | diff -u examples/micrograd/expected -
```
