#!/usr/bin/env python3
"""Check a supplied exact-rational conic dual certificate for a CBF model."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import re
import sys


def rational(value):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError('certificate entries must be rational strings or integers, not JSON floats')
    return Fraction(value)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate certificate key {key!r}')
        result[key] = value
    return result


def validate_cbf_decimal(token):
    """Validate decimal CBF syntax without interpreting it as a rational."""
    if len(token) > 512 or not re.fullmatch(
            r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?', token):
        raise ValueError('CBF numeric token is not a supported decimal literal')
    parts = token.lower().split('e')
    if len(parts) == 2 and abs(int(parts[1])) > 1000:
        raise ValueError('CBF numeric exponent exceeds exact-check budget')
    return token


def cbf_decimal(token):
    """Parse only decimal CBF tokens, never Python-specific rational syntax."""
    return Fraction(validate_cbf_decimal(token))


def cbf_int(token):
    """Reject integer spellings that SCIP's C reader could interpret differently."""
    if not re.fullmatch(r'[+-]?(?:0|[1-9][0-9]*)', token) or len(token) > 11:
        raise ValueError('CBF integer token is not a supported decimal integer')
    value = int(token)
    if value < -2147483648 or value > 2147483647:
        raise ValueError('CBF integer token exceeds 32-bit range')
    return value


def fields_of(line, count):
    fields = line.split()
    if len(fields) != count:
        raise ValueError(f'expected {count} fields in CBF data line')
    return fields


def lines(path):
    with open(path) as stream:
        for line in stream:
            line = line.strip()
            if line and not line.startswith('#'):
                yield line


def groups(stream, section):
    total, count = map(cbf_int, fields_of(next(stream), 2))
    if total < 0 or count < 0:
        raise ValueError(f'negative {section} dimension')
    result = []
    for _ in range(count):
        kind, size = fields_of(next(stream), 2)
        size = cbf_int(size)
        if kind not in ('F', 'L+', 'L-', 'L=') or size <= 0:
            raise ValueError(f'unsupported {section} cone {kind}')
        result.extend([kind] * size)
    if len(result) != total:
        raise ValueError(f'{section} dimension mismatch')
    return result


def read_cbf(path, include_integers=False):
    stream = iter(lines(path))
    seen = set()
    varcones = rowcones = None
    blockdims = None
    objective = None
    offset = Fraction(0)
    sense = None
    rows = rhs = None
    hentries, dentries = [], []
    indices = set()
    coordinates = {name: set() for name in ('OBJACOORD', 'ACOORD', 'BCOORD', 'HCOORD', 'DCOORD')}
    for section in stream:
        if section in seen:
            raise ValueError(f'duplicate section {section}')
        seen.add(section)
        if section == 'VER':
            if next(stream) not in ('1', '2', '3'):
                raise ValueError('unsupported CBF version')
        elif section == 'OBJSENSE':
            sense = next(stream)
            if sense not in ('MIN', 'MAX'):
                raise ValueError('unsupported objective sense')
        elif section == 'VAR':
            varcones = groups(stream, section)
            objective = [Fraction(0) for _ in varcones]
        elif section == 'INT':
            count = cbf_int(next(stream))
            if count < 0:
                raise ValueError('negative integer count')
            indices = set()
            for _ in range(count):
                index = cbf_int(next(stream))
                if varcones is None or not 0 <= index < len(varcones) or index in indices:
                    raise ValueError('invalid integer index')
                indices.add(index)
        elif section == 'CON':
            rowcones = groups(stream, section)
            rows = [{} for _ in rowcones]
            rhs = [Fraction(0) for _ in rowcones]
        elif section == 'PSDCON':
            count = cbf_int(next(stream))
            if count < 0:
                raise ValueError('negative PSD block count')
            blockdims = [cbf_int(next(stream)) for _ in range(count)]
            if any(size <= 0 for size in blockdims):
                raise ValueError('nonpositive PSD block dimension')
        elif section == 'OBJBCOORD':
            offset += cbf_decimal(next(stream))
        elif section in ('OBJACOORD', 'ACOORD', 'BCOORD', 'HCOORD', 'DCOORD'):
            count = cbf_int(next(stream))
            if count < 0:
                raise ValueError('negative coordinate count')
            for _ in range(count):
                fields = fields_of(next(stream), {'OBJACOORD': 2, 'ACOORD': 3, 'BCOORD': 2,
                                                  'HCOORD': 5, 'DCOORD': 4}[section])
                if section == 'OBJACOORD':
                    j, val = cbf_int(fields[0]), cbf_decimal(fields[1])
                    if objective is None or not 0 <= j < len(objective):
                        raise ValueError('invalid objective coordinate')
                    key = (j,)
                    if key in coordinates[section]:
                        raise ValueError('duplicate objective coordinate')
                    coordinates[section].add(key)
                    objective[j] += val
                elif section == 'ACOORD':
                    i, j, val = cbf_int(fields[0]), cbf_int(fields[1]), cbf_decimal(fields[2])
                    if rows is None or varcones is None or not 0 <= i < len(rows) or not 0 <= j < len(varcones):
                        raise ValueError('invalid linear coordinate')
                    key = (i, j)
                    if key in coordinates[section]:
                        raise ValueError('duplicate linear coordinate')
                    coordinates[section].add(key)
                    rows[i][j] = rows[i].get(j, Fraction(0)) + val
                elif section == 'BCOORD':
                    i, val = cbf_int(fields[0]), cbf_decimal(fields[1])
                    if rhs is None or not 0 <= i < len(rhs):
                        raise ValueError('invalid linear constant')
                    key = (i,)
                    if key in coordinates[section]:
                        raise ValueError('duplicate linear constant')
                    coordinates[section].add(key)
                    rhs[i] += val
                elif section == 'HCOORD':
                    b, j, r, c, val = cbf_int(fields[0]), cbf_int(fields[1]), cbf_int(fields[2]), cbf_int(fields[3]), cbf_decimal(fields[4])
                    if blockdims is None or varcones is None or not 0 <= b < len(blockdims) or not 0 <= j < len(varcones) or not 0 <= r < blockdims[b] or not 0 <= c < blockdims[b]:
                        raise ValueError('invalid PSD coefficient coordinate')
                    key = (b, j, min(r, c), max(r, c))
                    if key in coordinates[section]:
                        raise ValueError('duplicate PSD coefficient coordinate')
                    coordinates[section].add(key)
                    hentries.append((b, j, r, c, val))
                else:
                    b, r, c, val = cbf_int(fields[0]), cbf_int(fields[1]), cbf_int(fields[2]), cbf_decimal(fields[3])
                    if blockdims is None or not 0 <= b < len(blockdims) or not 0 <= r < blockdims[b] or not 0 <= c < blockdims[b]:
                        raise ValueError('invalid PSD constant coordinate')
                    key = (b, min(r, c), max(r, c))
                    if key in coordinates[section]:
                        raise ValueError('duplicate PSD constant coordinate')
                    coordinates[section].add(key)
                    dentries.append((b, r, c, val))
        else:
            raise ValueError(f'unsupported CBF section {section}')
    if 'VER' not in seen or varcones is None or rowcones is None or sense is None:
        raise ValueError('VER, OBJSENSE, VAR and CON are required')
    if blockdims is None:
        blockdims = []
    for row in rows:
        for j in list(row):
            if row[j] == 0:
                del row[j]
    result = varcones, rowcones, blockdims, objective, offset, sense, rows, rhs, hentries, dentries
    return result + (indices,) if include_integers else result


def exact_psd(matrix):
    """Exact symmetric elimination, including semidefinite zero pivots."""
    n = len(matrix)
    a = [row[:] for row in matrix]
    for i in range(n):
        if any(a[i][j] != a[j][i] for j in range(n)):
            return False
    for k in range(n):
        pivot = a[k][k]
        if pivot < 0:
            return False
        if pivot == 0:
            if any(a[k][j] != 0 for j in range(k+1, n)):
                return False
            continue
        for i in range(k+1, n):
            for j in range(i, n):
                a[i][j] -= a[i][k] * a[j][k] / pivot
                a[j][i] = a[i][j]
    return True


def bounds_from_scalar_cones(varcones, rowcones, rows, rhs):
    bounds = []
    for cone in varcones:
        bounds.append([Fraction(0) if cone in ('L+', 'L=') else None,
                       Fraction(0) if cone in ('L-', 'L=') else None])
    for cone, coeffs, constant in zip(rowcones, rows, rhs):
        if len(coeffs) != 1 or cone == 'F':
            continue
        j, a = next(iter(coeffs.items()))
        signs = (1, -1) if cone == 'L=' else ((1,) if cone == 'L+' else (-1,))
        for sign in signs:
            aj, bj = sign*a, sign*constant
            bound = -bj / aj
            if aj > 0 and (bounds[j][0] is None or bound > bounds[j][0]):
                bounds[j][0] = bound
            elif aj < 0 and (bounds[j][1] is None or bound < bounds[j][1]):
                bounds[j][1] = bound
    if any(lo is not None and hi is not None and lo > hi for lo, hi in bounds):
        raise ValueError('contradictory scalar bounds; this tool does not certify infeasibility')
    return bounds


def strengthen_from_psd_diagonals(bounds, dims, hentries, dentries):
    """Use exact one-variable PSD diagonals, which must be nonnegative."""
    diagonals = {(b, i): ({}, Fraction(0)) for b, n in enumerate(dims) for i in range(n)}
    for b, j, r, c, value in hentries:
        if r == c:
            coeffs, constant = diagonals[b, r]
            coeffs[j] = coeffs.get(j, Fraction(0)) + value
    for b, r, c, value in dentries:
        if r == c:
            coeffs, constant = diagonals[b, r]
            diagonals[b, r] = (coeffs, constant + value)
    for coeffs, constant in diagonals.values():
        nonzero = [(j, value) for j, value in coeffs.items() if value != 0]
        if len(nonzero) != 1:
            continue
        j, value = nonzero[0]
        endpoint = -constant / value
        if value > 0 and (bounds[j][0] is None or endpoint > bounds[j][0]):
            bounds[j][0] = endpoint
        elif value < 0 and (bounds[j][1] is None or endpoint < bounds[j][1]):
            bounds[j][1] = endpoint
    if any(lo is not None and hi is not None and lo > hi for lo, hi in bounds):
        raise ValueError('contradictory necessary bounds; this tool does not certify infeasibility')
    return bounds


def check(model, certificate, maxdim):
    varcones, rowcones, dims, objective, offset, sense, rows, rhs, hentries, dentries = read_cbf(model)
    if not isinstance(certificate, dict) or set(certificate) not in ({'psd', 'rows'}, {'psd_factors', 'rows'}):
        raise ValueError('certificate must contain "rows" and exactly one of "psd" or "psd_factors"')
    factored = 'psd_factors' in certificate
    blocks = certificate['psd_factors' if factored else 'psd']
    if not isinstance(blocks, list) or len(blocks) != len(dims):
        raise ValueError('PSD multiplier block count mismatch')
    matrices = []
    for n, block in zip(dims, blocks):
        if n > maxdim:
            raise ValueError('PSD multiplier dimension mismatch or maxdim exceeded')
        if factored:
            if not isinstance(block, dict) or set(block) != {'vectors', 'weights'}:
                raise ValueError('factored PSD block must contain vectors and weights')
            vectors, weights = block['vectors'], block['weights']
            if not isinstance(vectors, list) or not isinstance(weights, list) or len(vectors) != len(weights) or len(vectors) > 4096:
                raise ValueError('PSD factor/weight count mismatch or limit exceeded')
            matrix = [[Fraction(0) for _ in range(n)] for _ in range(n)]
            for vector, weight in zip(vectors, weights):
                if not isinstance(vector, list) or len(vector) != n:
                    raise ValueError('PSD factor vector dimension mismatch')
                v = [rational(value) for value in vector]
                w = rational(weight)
                if w < 0:
                    raise ValueError('PSD factor weight must be nonnegative')
                for i in range(n):
                    for j in range(i, n):
                        matrix[i][j] += w*v[i]*v[j]
                        if i != j:
                            matrix[j][i] = matrix[i][j]
        else:
            if not isinstance(block, list) or len(block) != n or any(not isinstance(row, list) or len(row) != n for row in block):
                raise ValueError('PSD multiplier must be a square dense matrix')
            matrix = [[rational(x) for x in row] for row in block]
            if not exact_psd(matrix):
                raise ValueError('PSD multiplier is not symmetric positive semidefinite')
        matrices.append(matrix)
    if not isinstance(certificate['rows'], list) or len(certificate['rows']) != len(rows):
        raise ValueError('scalar multiplier count mismatch')
    multipliers = [rational(x) for x in certificate['rows']]
    for cone, lam in zip(rowcones, multipliers):
        if (cone == 'L+' and lam < 0) or (cone == 'L-' and lam > 0) or (cone == 'F' and lam != 0):
            raise ValueError(f'invalid multiplier sign for {cone} row')

    # Normalize MAX to MIN by negating the objective. For any feasible x:
    # sum_j <H_j,X> x_j + <D,X> >= 0 and lambda_i*(A_i x+b_i) >= 0.
    sign = 1 if sense == 'MIN' else -1
    residual = [sign*c for c in objective]
    bound = sign*offset
    for b, j, r, c, value in hentries:
        residual[j] -= value * matrices[b][r][c] * (1 if r == c else 2)
    for b, r, c, value in dentries:
        bound -= value * matrices[b][r][c] * (1 if r == c else 2)
    for lam, row, constant in zip(multipliers, rows, rhs):
        bound -= lam * constant
        for j, value in row.items():
            residual[j] -= lam * value

    bounds = bounds_from_scalar_cones(varcones, rowcones, rows, rhs)
    bounds = strengthen_from_psd_diagonals(bounds, dims, hentries, dentries)
    for j, (r, (lo, hi)) in enumerate(zip(residual, bounds)):
        if r > 0:
            if lo is None:
                raise ValueError(f'variable {j} has positive residual but no finite lower bound')
            bound += r*lo
        elif r < 0:
            if hi is None:
                raise ValueError(f'variable {j} has negative residual but no finite upper bound')
            bound += r*hi
    return sense, bound if sense == 'MIN' else -bound


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    parser.add_argument('certificate', type=Path)
    parser.add_argument('--maxdim', type=int, default=256)
    args = parser.parse_args()
    if args.maxdim <= 0:
        parser.error('--maxdim must be positive')
    try:
        with args.certificate.open() as stream:
            certificate = json.load(stream, object_pairs_hook=unique_object)
        sense, bound = check(args.model, certificate, args.maxdim)
    except (ValueError, IndexError, KeyError, StopIteration, ZeroDivisionError, json.JSONDecodeError) as exc:
        print(f'certificate rejected: {exc}', file=sys.stderr)
        return 2
    print(f'EXACT {"LOWER" if sense == "MIN" else "UPPER"} BOUND: {bound}')
    print('The bound applies to the recognized exact-decimal source model and supplied certificate;')
    print('it is not automatically a bound for SCIP\'s binary64 model after rounding or coefficient removal.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
