#!/bin/sh
# Builds libseasdpi.so from SCIP-SDP 4.4.0's UNMODIFIED solver-interface layer (DSDP variant), vendored under vendor/ (sha256 manifest
# SOURCES.sha256), plus the vendored libdsdp.a, the conda env's libscip (BMS*, SCIPmessagePrint*, SCIPsort*) and the system OpenBLAS.
# Compile flags are those of SCIP-SDP's own build (package/scipsdp/build_dsdp/src/CMakeFiles/libscipsdp.dir/flags.make):
#   -O3 -DNDEBUG -fPIC -std=gnu99, LAPACKLONG off (cmake -DLAPACKLONG=off), no OPENBLAS / ARPACK define.
# The library is linked with -Wl,--wrap=exit; seasdpi_wrapexit.c maps exit() inside libdsdp to _exit(70).
#
# usage: build_seasdpi.sh [OUTPUT.so]      default output: ./libseasdpi.so
# environment: SEASDPI_CONDA (default /home/zguo/miniconda/envs/evoscip: its libscip and SCIP headers), CC (default gcc)
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
CONDA=${SEASDPI_CONDA:-/home/zguo/miniconda/envs/evoscip}
CC=${CC:-gcc}
OUT=${1:-$HERE/libseasdpi.so}
case $OUT in /*) ;; *) OUT=$PWD/$OUT ;; esac
V=$HERE/vendor
OBJ=$(mktemp -d)
trap 'rm -rf "$OBJ"' EXIT

# 1. the vendored sources must be the recorded, unmodified ones
( cd "$V" && sha256sum --quiet -c "$HERE/SOURCES.sha256" )

# 2. compile (SCIP headers from the conda env).  The output must not depend on where the checkout lives (__FILE__ of the SCIP-SDP assertion and
#    error macros, the file symbols of the symbol table): compile from the native directory with relative source paths, and map the absolute
#    prefix away besides (no -g, so no debug paths either).
cd "$HERE"
CFLAGS="-O3 -DNDEBUG -fPIC -std=gnu99 -I$CONDA/include -Ivendor/dsdp/include -Ivendor -ffile-prefix-map=$HERE=. -fmacro-prefix-map=$HERE=."
for f in sdpi/sdpi sdpi/sdpisolver_dsdp sdpi/sdpsolchecker sdpi/solveonevarsdp sdpi/lapack_interface sdpi/sdpiclock scipsdp/SdpVarfixer; do
  $CC $CFLAGS -c "vendor/$f.c" -o "$OBJ/$(basename $f).o"; done
$CC $CFLAGS -c seasdpi_entry.c -o "$OBJ/seasdpi_entry.o"
$CC -O2 -fPIC -ffile-prefix-map="$HERE=." -c seasdpi_wrapexit.c -o "$OBJ/seasdpi_wrapexit.o"

# 3. link: static DSDP archive, conda libscip, system OpenBLAS (as SCIP-SDP's baseline binary), libm
$CC -shared -o "$OUT" "$OBJ"/sdpi.o "$OBJ"/sdpisolver_dsdp.o "$OBJ"/sdpsolchecker.o "$OBJ"/solveonevarsdp.o \
    "$OBJ"/lapack_interface.o "$OBJ"/sdpiclock.o "$OBJ"/SdpVarfixer.o "$OBJ"/seasdpi_entry.o "$OBJ"/seasdpi_wrapexit.o \
    vendor/dsdp/libdsdp.a -L"$CONDA/lib" -lscip /usr/lib/x86_64-linux-gnu/libopenblas.so -lm \
    -Wl,-z,defs -Wl,-rpath,"$CONDA/lib" -Wl,--wrap=exit -Wl,--build-id=none
sha256sum "$OUT"
echo built "$OUT"
