#!/usr/bin/env python3
"""Check the exact-decimal partition certificate on tiny synthetic models."""
from pathlib import Path
import subprocess
import sys
import tempfile


def model(coefficient='1.99999999', badrow=False, unsupported=False):
    n, m = 4, 6
    pairs = [(r, c) for r in range(n) for c in range(r)]
    parts = [['VER', '1'], ['OBJSENSE', 'MIN'], ['VAR', f'{m} 1', f'F {m}'],
             ['INT', str(m), *map(str, range(m))], ['CON', f'{2*m+2*n} 1', f'L+ {2*m+2*n}'],
             ['PSDCON', '1', str(n)], ['OBJACOORD', '0']]
    a = ['ACOORD', str(6*m)]
    for i in range(m):
        a += [f'{2*i} {i} 1', f'{2*i+1} {i} -1']
    for vertex in range(n):
        for i, pair in enumerate(pairs):
            if vertex in pair:
                a += [f'{2*m+2*vertex} {i} 1', f'{2*m+2*vertex+1} {i} -1']
    if badrow:
        a[-1] = a[-1].rsplit(' ', 1)[0] + ' -2'
    parts.append(a)
    b = ['BCOORD', str(m+2*n)] + [f'{2*i+1} 1' for i in range(m)]
    b += [line for v in range(n) for line in (f'{2*m+2*v} -1', f'{2*m+2*v+1} 1')]
    parts.append(b)
    parts.append(['HCOORD', str(m)] + [f'0 {i} {r} {c} {coefficient}' for i, (r, c) in enumerate(pairs)])
    parts.append(['DCOORD', str(n*(n+1)//2)]
                 + [f'0 {r} {c} {1 if r == c else -1}' for r in range(n) for c in range(r+1)])
    if unsupported:
        parts.append(['PSDVAR', '1', '1'])
    return '\n\n'.join('\n'.join(part) for part in parts) + '\n'


checker = Path(__file__).with_name('exact_partition_check.py')
with tempfile.TemporaryDirectory() as temp:
    path = Path(temp) / 'm.cbf'
    cases = [
        ('negative', model(), 0),
        ('singular-but-feasible', model(coefficient='2'), 2),
        ('unsupported-section', model(unsupported=True), 2),
        ('unexpected-linear-row', model(badrow=True), 2),
        ('slash-coefficient', model(coefficient='199999999/100000000'), 2),
        ('underscore-coefficient', model(coefficient='1_99999999'), 2),
        ('leading-zero-coordinate', model().replace('0 0 1 0 1.99999999', '0 00 1 0 1.99999999'), 2),
    ]
    for name, text, expected in cases:
        path.write_text(text)
        p = subprocess.run([sys.executable, str(checker), str(path)], capture_output=True, text=True)
        assert p.returncode == expected, (name, p.returncode, p.stdout, p.stderr)
        print(name, 'ok')
    path.write_text(model())
    p = subprocess.run([sys.executable, '-O', str(checker), str(path)], capture_output=True, text=True)
    assert p.returncode != 0 and 'assertions' in p.stderr, (p.returncode, p.stdout, p.stderr)
    print('optimized-python rejection ok')
