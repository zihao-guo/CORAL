#!/usr/bin/env python3
"""Check a SCIP original-variable solution against exact-decimal CBF data."""
import argparse
from fractions import Fraction
from math import lcm
from pathlib import Path
import re
import sys

from check_dual_exact import cbf_decimal, lines, read_cbf


def read_solution(path):
    values = {}
    objective = None
    for line in lines(path):
        if line.startswith('solution status:'):
            continue
        if line.startswith('objective value:'):
            if objective is not None:
                raise ValueError('duplicate objective')
            objective = cbf_decimal(line.split(':', 1)[1].strip())
            continue
        match = re.fullmatch(r'x_(0|[1-9][0-9]*)\s+(\S+)(?:\s+\(obj:[^\s()]+\))?', line)
        if not match:
            raise ValueError(f'unexpected solution line: {line}')
        index, value = int(match.group(1)), cbf_decimal(match.group(2))
        if index in values:
            raise ValueError('duplicate variable')
        values[index] = value
    if objective is None:
        raise ValueError('missing objective')
    return values, objective


def bareiss_psd(matrix):
    """Fraction-free symmetric elimination, including exact zero pivots."""
    n = len(matrix)
    scale = lcm(*(entry.denominator for row in matrix for entry in row))
    a = [[int(value * scale) for value in row] for row in matrix]
    previous = 1
    for k in range(n):
        pivot = a[k][k]
        if pivot < 0:
            return False
        if pivot == 0:
            if any(a[k][j] != 0 for j in range(k + 1, n)):
                return False
            continue
        for i in range(k + 1, n):
            for j in range(i, n):
                numerator = pivot * a[i][j] - a[i][k] * a[j][k]
                value, remainder = divmod(numerator, previous)
                if remainder:
                    raise ArithmeticError('non-exact Bareiss division')
                a[i][j] = a[j][i] = value
        previous = pivot
    return True


def in_cone(value, cone):
    return cone == 'F' or (cone == 'L+' and value >= 0) or (cone == 'L-' and value <= 0) or (cone == 'L=' and value == 0)


def check(model, solution, maxdim, ignore_reported_objective=False):
    cones, rowcones, dims, objective, offset, sense, rows, rhs, hentries, dentries, integers = read_cbf(model, include_integers=True)
    values, reported = read_solution(solution)
    if any(i >= len(cones) for i in values):
        raise ValueError('solution variable index out of range')
    x = [values.get(i, Fraction(0)) for i in range(len(cones))]
    for i, (value, cone) in enumerate(zip(x, cones)):
        if not in_cone(value, cone):
            raise ValueError(f'variable cone violation at {i}')
    for i in integers:
        if x[i].denominator != 1:
            raise ValueError(f'integrality violation at {i}')
    for i, (cone, row, constant) in enumerate(zip(rowcones, rows, rhs)):
        if not in_cone(constant + sum(value * x[j] for j, value in row.items()), cone):
            raise ValueError(f'scalar cone violation at {i}')
    if any(n > maxdim for n in dims):
        raise ValueError('PSD block exceeds maxdim')
    matrices = [[[Fraction(0) for _ in range(n)] for _ in range(n)] for n in dims]
    for b, r, c, value in dentries:
        matrices[b][r][c] += value
        if r != c:
            matrices[b][c][r] += value
    for b, j, r, c, value in hentries:
        matrices[b][r][c] += value * x[j]
        if r != c:
            matrices[b][c][r] += value * x[j]
    for i, matrix in enumerate(matrices):
        if not bareiss_psd(matrix):
            raise ValueError(f'PSD violation at block {i}')
    reconstructed = offset + sum(c * value for c, value in zip(objective, x))
    if reconstructed != reported and not ignore_reported_objective:
        raise ValueError(f'objective mismatch: reconstructed {reconstructed}, reported {reported}')
    return sense, reconstructed, reported


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    parser.add_argument('solution', type=Path)
    parser.add_argument('--maxdim', type=int, default=256)
    parser.add_argument('--ignore-reported-objective', action='store_true', help='use the exact reconstructed objective even if the solution header is rounded')
    args = parser.parse_args()
    if args.maxdim <= 0:
        parser.error('--maxdim must be positive')
    try:
        sense, objective, reported = check(args.model, args.solution, args.maxdim, args.ignore_reported_objective)
    except (ValueError, IndexError, StopIteration, ZeroDivisionError, ArithmeticError) as exc:
        print(f'candidate rejected: {exc}', file=sys.stderr)
        return 2
    print(f'EXACT FEASIBLE; {"UPPER" if sense == "MIN" else "LOWER"} BOUND: {objective}')
    print(f'reported objective: {reported}')
    print('This is for the supported exact-decimal source model, not necessarily SCIP\'s binary64 model.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
