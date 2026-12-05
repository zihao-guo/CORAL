#!/usr/bin/env python3
"""Trace external DSDP call times for a local SCIP-SDP run."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    parser.add_argument('instance', type=Path)
    parser.add_argument('--seconds', type=int, default=60)
    parser.add_argument('--dsdp-include', type=Path, required=True)
    parser.add_argument('--warmstart', action='store_true', help='enable SCIP-SDP warm starts')
    parser.add_argument('--small-reuse', type=int, help='override SCIP-SDP dsdpsmallreuse when available')
    parser.add_argument('--small-max-vars', type=int, help='override SCIP-SDP dsdpsmallmaxvars when available')
    args = parser.parse_args()
    if args.seconds <= 0:
        parser.error('--seconds must be positive')
    binary, instance = args.binary.resolve(), args.instance.resolve()
    if not binary.is_file() or not instance.is_file():
        parser.error('binary and instance must exist')
    if not (args.dsdp_include / 'dsdp5.h').is_file():
        parser.error('--dsdp-include must contain dsdp5.h')
    source = Path(__file__).with_name('dsdp_trace.c')
    with tempfile.TemporaryDirectory(prefix='dsdp-trace-') as temp:
        library = Path(temp) / 'dsdp_trace.so'
        subprocess.run(['gcc', '-O2', '-shared', '-fPIC', '-I', str(args.dsdp_include),
                        str(source), '-ldl', '-o', str(library)], check=True)
        env = dict(os.environ, OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
        env['LD_PRELOAD'] = str(library) + (' ' + env['LD_PRELOAD'] if env.get('LD_PRELOAD') else '')
        commands = [f'read {instance}', f'set limits time {args.seconds}',
                    'set parallel maxnthreads 1']
        if args.warmstart:
            commands.append('set relaxing SDP advanced warmstart TRUE')
        if args.small_reuse is not None:
            commands.append(f'set relaxing SDP advanced dsdpsmallreuse {args.small_reuse}')
        if args.small_max_vars is not None:
            commands.append(f'set relaxing SDP advanced dsdpsmallmaxvars {args.small_max_vars}')
        commands.extend(['optimize', 'display statistics', 'quit'])
        command = [str(binary)]
        for value in commands:
            command.extend(['-c', value])
        start = time.monotonic()
        result = subprocess.run(command, capture_output=True, text=True, env=env,
                                timeout=args.seconds + 35)
        for line in result.stdout.splitlines():
            if (line.startswith(('SCIP Status', 'Solving Time (sec)', 'Solving Nodes', 'Primal Bound', 'Dual Bound', 'Gap '))
                    or re.match(r'^  SDP\s*:', line) or re.match(r'^     DSDP\s*:', line)):
                print(line)
        markers = [line for line in result.stderr.splitlines() if line.startswith('PROFILE_DSDP')]
        for line in markers:
            print(line)
        print(f'process return={result.returncode}, wall={time.monotonic()-start:.2f}s')
        if result.returncode:
            print(result.stderr[-4000:], file=sys.stderr)
            raise SystemExit('solver failed during profiling')
        if not markers:
            raise SystemExit('profiling failed or no DSDP trace marker was produced')
        solve_markers = [line for line in markers if 'solve=' in line]
        if solve_markers and all(re.search(r'\bsolve=0/', line) for line in solve_markers):
            print('No DSDPSolve calls observed; the model may have been presolved or DSDP may not be interposable.')


if __name__ == '__main__':
    main()
