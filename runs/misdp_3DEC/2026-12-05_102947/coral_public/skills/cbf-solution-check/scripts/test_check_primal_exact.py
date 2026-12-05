#!/usr/bin/env python3
"""Exercise exact primal checks, including singular and near-boundary PSD matrices."""
from fractions import Fraction
from itertools import combinations
from pathlib import Path
import random
import subprocess
import sys
import tempfile

from check_dual_exact import exact_psd
from check_primal_exact import bareiss_psd

checker = Path(__file__).with_name('check_primal_exact.py')

model = '''VER
1
OBJSENSE
MIN
VAR
2 1
L+ 2
INT
1
0
CON
1 1
L- 1
PSDCON
1
2
OBJACOORD
2
0 1
1 2
ACOORD
2
0 0 1
0 1 1
BCOORD
1
0 -2
HCOORD
1
0 1 1 1 1
DCOORD
2
0 0 0 1
0 1 0 1
'''


def sol(x, y, obj):
    return f'solution status: feasible\nobjective value: {obj}\nx_0 {x}\nx_1 {y}\n'


cases = [
    ('singular-feasible', model, sol('1', '1', '3'), 0, 'BOUND: 3'),
    ('positive-definite', model, sol('0', '1.5', '3'), 0, 'BOUND: 3'),
    ('tiny-negative-psd', model, sol('1', '0.99999999999999999', '2.99999999999999998'), 2, 'PSD violation'),
    ('integer', model, sol('0.5', '1', '2.5'), 2, 'integrality violation'),
    ('scalar', model, sol('1', '1.1', '3.2'), 2, 'scalar cone violation'),
    ('variable-cone', model, sol('-1', '1', '1'), 2, 'variable cone violation'),
    ('objective', model, sol('1', '1', '4'), 2, 'objective mismatch'),
    ('duplicate-var', model, sol('1', '1', '3') + 'x_0 0\n', 2, 'duplicate variable'),
    ('invalid-index', model, sol('1', '1', '3') + 'x_2 0\n', 2, 'out of range'),
    ('unsupported', model + 'RANKCON\n', sol('1', '1', '3'), 2, 'unsupported CBF section'),
    ('slash', model.replace('0 1 1 1 1', '0 1 1 1 1/2'), sol('1', '1', '3'), 2, 'not a supported decimal'),
]

with tempfile.TemporaryDirectory() as directory:
    cbf = Path(directory) / 'model.cbf'
    solution = Path(directory) / 'solution.sol'
    for name, text, candidate, expected, message in cases:
        cbf.write_text(text)
        solution.write_text(candidate)
        result = subprocess.run([sys.executable, str(checker), str(cbf), str(solution)], capture_output=True, text=True)
        assert result.returncode == expected and message in result.stdout + result.stderr, (name, result.stdout, result.stderr)
        print(name, 'ok')
    cbf.write_text(model)
    solution.write_text(sol('1', '1', '4'))
    result = subprocess.run([sys.executable, str(checker), str(cbf), str(solution), '--ignore-reported-objective'], capture_output=True, text=True)
    assert result.returncode == 0 and 'BOUND: 3' in result.stdout and 'reported objective: 4' in result.stdout

# Cross-check against independently implemented rational Schur complements.
rng = random.Random(2077)
for n in range(1, 8):
    for _ in range(250):
        matrix = [[Fraction(0) for _ in range(n)] for _ in range(n)]
        for i in range(n):
            for j in range(i, n):
                matrix[i][j] = matrix[j][i] = Fraction(rng.randrange(-4, 5), rng.randrange(1, 5))
        assert bareiss_psd(matrix) == exact_psd(matrix), matrix
    for _ in range(30):
        factors = [[Fraction(rng.randrange(-2, 3), rng.randrange(1, 4)) for _ in range(n)] for _ in range(rng.randrange(n+1))]
        matrix = [[sum((v[i]*v[j] for v in factors), Fraction(0)) for j in range(n)] for i in range(n)]
        assert bareiss_psd(matrix) and exact_psd(matrix), matrix
print('random symmetric and positive-semidefinite matrix cross-checks passed')

def determinant(a):
    if len(a) == 0:
        return Fraction(1)
    return sum(((-1)**j * a[0][j] * determinant([row[:j] + row[j+1:] for row in a[1:]])
                for j in range(len(a))), Fraction(0))


# A symmetric matrix is PSD iff all of its principal minors are nonnegative.
for n in range(1, 5):
    for _ in range(150):
        a = [[Fraction(0) for _ in range(n)] for _ in range(n)]
        for i in range(n):
            for j in range(i, n):
                a[i][j] = a[j][i] = Fraction(rng.randrange(-3, 4), rng.randrange(1, 4))
        principal_psd = all(determinant([[a[i][j] for j in indices] for i in indices]) >= 0
                            for k in range(1, n+1) for indices in combinations(range(n), k))
        assert bareiss_psd(a) == principal_psd, a
print('principal-minor cross-checks passed')
