#!/usr/bin/env python3
"""Check numerical monotone repair against an analytic 2x2 example."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

checker = Path(__file__).with_name('repair_monotone.py')
model = '''VER
1

OBJSENSE
MIN

VAR
2 1
F 2

INT
1
1

CON
3 1
L+ 3

PSDCON
1
2

OBJACOORD
1
0 1

ACOORD
3
0 0 1
1 1 1
2 1 -1

BCOORD
1
2 1

HCOORD
1
0 0 0 0 1

DCOORD
2
0 1 0 1
0 1 1 1
'''
with tempfile.TemporaryDirectory() as directory:
    modelpath = Path(directory) / 'model.cbf'
    solution = Path(directory) / 'solution.sol'
    modelpath.write_text(model)
    solution.write_text('solution status: unknown\nobjective value: 0.999\nx_0 0.999\n')
    result = subprocess.run([sys.executable, str(checker), str(modelpath), str(solution), '0'],
                            capture_output=True, text=True)
    assert result.returncode == 0, (result.stdout, result.stderr)
    match = re.search(r'adjusted objective=([-+0-9.eE]+)', result.stdout)
    assert match and abs(float(match.group(1)) - 1.000000002) < 1e-8, result.stdout
    assert 'row violation=0' in result.stdout and 'integrality violation=0' in result.stdout
    result = subprocess.run([sys.executable, str(checker), str(modelpath), str(solution), '0', '--direction', '-1'],
                            capture_output=True, text=True)
    assert result.returncode != 0 and 'not numerically PSD-monotone' in result.stderr, (result.stdout, result.stderr)
    result = subprocess.run([sys.executable, str(checker), str(modelpath), str(solution), '1'],
                            capture_output=True, text=True)
    assert result.returncode != 0 and 'continuous' in result.stderr, (result.stdout, result.stderr)
print('monotone PSD repair and rejection controls passed')
