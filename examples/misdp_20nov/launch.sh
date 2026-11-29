#!/bin/bash
# CORAL run run_20nov_1: SEA-SCIP 20Nov_lean sea_plugin program, gpt-6.1-terra (OpenRouter, reasoning effort medium), T = 600 s.
set -euo pipefail
cd /home/yiding/Documents/scip/zihao/CORAL
source /home/yiding/Documents/scip/zihao/.openrouter.env
export PATH=/home/yiding/anaconda3/envs/coral/bin:$PATH
exec taskset -c 0-24,44-63 coral start -c examples/misdp_20nov/task.yaml run.session=local
