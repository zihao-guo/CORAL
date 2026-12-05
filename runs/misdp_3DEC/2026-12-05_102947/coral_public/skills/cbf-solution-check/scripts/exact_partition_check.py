#!/usr/bin/env python3
"""Prove infeasibility for a narrowly recognized exact-decimal partition CBF."""
import argparse
from fractions import Fraction
from pathlib import Path
import sys

from check_dual_exact import cbf_decimal, cbf_int

if not __debug__:
    raise SystemExit('this verifier requires Python assertions to be enabled')


def prove(path):
    sections = {}
    for chunk in Path(path).read_text().strip().split('\n\n'):
        lines = [x.strip() for x in chunk.splitlines() if x.strip()]
        if lines:
            assert lines[0] not in sections
            sections[lines[0]] = lines[1:]

    allowed = {'VER', 'OBJSENSE', 'VAR', 'INT', 'CON', 'PSDCON', 'OBJACOORD',
               'OBJBCOORD', 'ACOORD', 'BCOORD', 'HCOORD', 'DCOORD'}
    assert not (set(sections) - allowed)
    assert sections['VER'] in (['1'], ['2'], ['3'])
    assert sections['OBJSENSE'] in (['MIN'], ['MAX'])

    n = cbf_int(sections['PSDCON'][1])
    assert n >= 2 and sections['PSDCON'] == ['1', str(n)]
    m = n * (n-1)//2
    assert sections['VAR'] == [f'{m} 1', f'F {m}']
    ints = sections['INT']
    assert cbf_int(ints[0]) == m and [cbf_int(x) for x in ints[1:]] == list(range(m))
    assert sections['CON'] == [f'{2*m+2*n} 1', f'L+ {2*m+2*n}']

    coords = sections['HCOORD']
    assert cbf_int(coords[0]) == m and len(coords) == m+1
    pairs, pair_of_var = set(), {}
    coefficient = None
    for line in coords[1:]:
        block, var, row, col, val = line.split()
        block, var, row, col = map(cbf_int, (block, var, row, col))
        value = cbf_decimal(val)
        if coefficient is None:
            coefficient = value
        assert value == coefficient and block == 0 and 0 <= col < row < n and 0 <= var < m
        assert var not in pair_of_var and (row, col) not in pairs
        pair_of_var[var] = (row, col)
        pairs.add((row, col))
    assert len(pair_of_var) == len(pairs) == m

    data = sections['DCOORD']
    assert cbf_int(data[0]) == n*(n+1)//2 and len(data) == 1+n*(n+1)//2
    seen, offdiag = set(), None
    for line in data[1:]:
        block, row, col, val = line.split()
        block, row, col = map(cbf_int, (block, row, col))
        value = cbf_decimal(val)
        assert block == 0 and 0 <= col <= row < n and (row, col) not in seen
        if row == col:
            assert value == 1
        else:
            if offdiag is None:
                offdiag = value
            assert value == offdiag
        seen.add((row, col))

    rows = [{} for _ in range(2*m+2*n)]
    data = sections['ACOORD']
    assert cbf_int(data[0]) == len(data)-1
    for line in data[1:]:
        row, var, val = line.split()
        row, var = cbf_int(row), cbf_int(var)
        assert 0 <= row < len(rows) and 0 <= var < m and var not in rows[row]
        rows[row][var] = cbf_decimal(val)
    constants = [Fraction(0)] * len(rows)
    data = sections['BCOORD']
    assert cbf_int(data[0]) == len(data)-1
    seen = set()
    for line in data[1:]:
        row, val = line.split()
        row = cbf_int(row)
        assert 0 <= row < len(rows) and row not in seen
        constants[row] = cbf_decimal(val)
        seen.add(row)
    for var in range(m):
        assert rows[2*var] == {var: 1} and constants[2*var] == 0
        assert rows[2*var+1] == {var: -1} and constants[2*var+1] == 1
    lower, upper = -constants[2*m], constants[2*m+1]
    assert lower.denominator == upper.denominator == 1 and 0 <= lower <= upper < n
    lower, upper = int(lower), int(upper)
    for vertex in range(n):
        incident = {var for var, pair in pair_of_var.items() if vertex in pair}
        assert len(incident) == n-1
        assert rows[2*m+2*vertex] == {var: 1 for var in incident}
        assert constants[2*m+2*vertex] == -lower
        assert rows[2*m+2*vertex+1] == {var: -1 for var in incident}
        assert constants[2*m+2*vertex+1] == upper

    # In any PSD Gram representation, a high edge gives squared distance
    # 2*delta. Two high edges and the triangle inequality cannot coexist with
    # a low edge when 8*delta < 2*(1-offdiag), so high edges are transitive.
    assert coefficient is not None and offdiag is not None and coefficient > 0
    high = coefficient + offdiag
    delta = 1-high
    assert delta >= 0 and 8*delta < 2*(1-offdiag)
    minsize, maxsize = lower+1, upper+1
    qmin, qmax = (n+maxsize-1)//maxsize, n//minsize
    assert qmin <= qmax
    bounds = []
    for q in range(qmin, qmax+1):
        # z_i = 1 / size(component(i)); sum_i z_i^2 <= q/minsize.
        bound = delta * Fraction(q, minsize) + coefficient*q + offdiag*q*q
        bounds.append((q, bound))
    if not all(value < 0 for _, value in bounds):
        print('Recognized pattern, but this sufficient negative-witness test does not prove infeasibility.')
        return 2
    print(f'Exact-decimal pattern verified: n={n}, cluster sizes in [{minsize},{maxsize}].')
    print('PSD Gram geometry forces high-edge transitivity; possible component counts:', qmin, 'through', qmax)
    for q, bound in bounds:
        print(f'q={q}: exact upper bound on z^T M z is {bound} = {float(bound):.12g} < 0')
    print('INFEASIBLE in exact-decimal arithmetic, conditional on the recognized CBF semantics.')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model')
    args = parser.parse_args()
    try:
        return prove(args.model)
    except (AssertionError, KeyError, ValueError, IndexError) as exc:
        print(f'Pattern not recognized or malformed: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
