#!/usr/bin/env python3
"""Exercise automatically generated exact PSD-ray certificates."""
from fractions import Fraction
import math
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_dual_exact import check
from conic_outer_candidate import generate


def model(maximize=False):
    # M(x) = [[x,1],[1,1]] >= 0 iff x >= 1; bound x <= 2.
    return f'''VER
1

OBJSENSE
{'MAX' if maximize else 'MIN'}

VAR
1 1
F 1

CON
1 1
L+ 1

PSDCON
1
2

OBJACOORD
1
0 {-1 if maximize else 1}

ACOORD
1
0 0 -1

BCOORD
1
0 2

HCOORD
1
0 0 0 0 1

DCOORD
2
0 1 0 1
0 1 1 1
'''


def unbounded_initial_model():
    # The true SDP bounds x to [-1,1], but the initial scalar/diagonal LP is unbounded.
    return '''VER
1

OBJSENSE
MIN

VAR
1 1
F 1

CON
0 0

PSDCON
1
2

OBJACOORD
1
0 -1

HCOORD
1
0 0 1 0 1

DCOORD
2
0 0 0 1
0 1 1 1
'''


with tempfile.TemporaryDirectory() as temp:
    path = Path(temp) / 'model.cbf'
    for maximize in (False, True):
        path.write_text(model(maximize))
        cert, sense, bound, _, cuts, _ = generate(path, 16, 10., 30, 24, 1e-7)
        assert cuts > 0, cuts
        assert check(path, cert, 16) == (sense, bound)
        assert (Fraction(99, 100) <= bound <= 1 if not maximize else -1 <= bound <= Fraction(-99, 100)), bound
        print('PSD-ray', sense, 'bound', float(bound), 'cuts', cuts)
    path.write_text(model())
    cert, sense, bound, _, cuts, _ = generate(path, 16, 10., 0, 24, 1e-7)
    assert sense == 'MIN' and bound == 0 and cuts == 0, (sense, bound, cuts)
    print('zero-cut diagonal bound ok')

    path.write_text(unbounded_initial_model())
    cert, sense, bound, _, cuts, _ = generate(path, 16, 10., 30, 24, 1e-7)
    assert sense == 'MIN' and bound == -1 and cuts >= 2, (sense, bound, cuts)
    assert check(path, cert, 16) == (sense, bound)
    print('unbounded initial relaxation repaired by exact PSD rays')
    try:
        generate(path, 16, 10., 0, 24, 1e-7)
    except ValueError as exc:
        assert 'did not solve' in str(exc), exc
    else:
        raise AssertionError('zero-cut unbounded relaxation must not produce an invented bound')
    print('zero-cut unbounded-relaxation rejection ok')

    example = Path('instances/example_small_cbf.cbf')
    if example.is_file():
        cert, sense, bound, _, cuts, _ = generate(example, 16, 10., 30, 24, 1e-7)
        assert sense == 'MIN' and -9 < bound <= -8 and math.ceil(bound) == -8, (bound, cuts)
        assert check(example, cert, 16) == (sense, bound)
        print('repository example exact integer lower bound -8, cuts', cuts)
