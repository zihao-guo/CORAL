libseasdpi.so: SCIP-SDP 4.4.0's solver-interface layer (sdpi, DSDP variant) compiled UNMODIFIED, plus a thin C entry, loaded by
sdpi.py through ctypes: the node SDP is solved by the very code of SCIP-SDP's own solver interface.

Sources (vendor/, copied byte for byte; sha256 of every file in SOURCES.sha256, checked by build_seasdpi.sh before compiling)
  vendor/sdpi/*            SCIP-SDP src/sdpi/{sdpi,sdpisolver_dsdp,sdpsolchecker,solveonevarsdp,lapack_interface,sdpiclock}.c and their headers
  vendor/scipsdp/*         SCIP-SDP src/scipsdp/{SdpVarfixer.c,SdpVarfixer.h,sorttpllex.c}
  vendor/dsdp/             DSDP 5.8 (Benson, Ye): include/*.h, the archive libdsdp.a as built for the SCIP-SDP baseline, dsdp-license
  vendor/LICENSE.scipsdp-apache-2.0   SCIP-SDP's Apache-2.0 license (the file headers of the vendored sources are unchanged)
  Source commit: SCIP-SDP 4.4.0, git 6dc76a717281e04a499ca61bd8a3428e3e946e7f (package/scipsdp, "Merge pull request #26 from scipopt/f-fr-sdpa-multi-lp")
  sha256(libdsdp.a) = eb3080690e5f21dd1abef6a702e678fc3db3bdef3b1cada1b574095de9b5073e (DSDP5.8 built with
    make OPTFLAGS="-O3 -fPIC -fcommon -w -std=gnu89" LAPACKBLAS="-llapack -lblas -lm" dsdplibrary; identical to the baseline's archive)
Own files: seasdpi_entry.c (creates block memory, buffer memory, a quiet message handler and the SCIP_SDPI; exports the merge of
  SdpVarfixer with the handle's block memory), seasdpi_wrapexit.c (__wrap_exit -> _exit(70)), build_seasdpi.sh.

Build:   sh build_seasdpi.sh [OUT.so]          (about 3 s; the output is reproducible: building twice gives the same sha256)
  gcc -O3 -DNDEBUG -fPIC -std=gnu99 (SCIP-SDP's own flags, LAPACKLONG off, no OPENBLAS / ARPACK define) -I$SEASDPI_CONDA/include -Ivendor/dsdp/include -Ivendor
  link: -shared, vendor/dsdp/libdsdp.a, -L$SEASDPI_CONDA/lib -lscip, /usr/lib/x86_64-linux-gnu/libopenblas.so, -lm, -Wl,-z,defs,
        -Wl,-rpath,$SEASDPI_CONDA/lib, -Wl,--wrap=exit, -Wl,--build-id=none
  SEASDPI_CONDA defaults to /home/zguo/miniconda/envs/evoscip (SCIP 10.1.0 headers and libscip.so.10.1; 25 SCIP and BMS symbols are used, no SCIP pointer).
  The RUNPATH names that directory; the library does not load if the environment is moved.  OpenBLAS is the system's 32-bit-integer
  libopenblasp-r0.3.20.so, the file the SCIP-SDP baseline used; it reads OPENBLAS_NUM_THREADS when it is mapped (the worker forces 1).
  Build host of the committed library: gcc 11.4.0 (Ubuntu 22.04); sha256(libscip.so.10.1.0) = 8aafa9356b104340ae8d4884c57b9b7f3676e7edda805f56387e9f2f5dff2065
  (SCIP 10.1.0 built from tag v10.1.0 with SoPlex 8.1.0, 2026-11-23), sha256(libopenblasp-r0.3.20.so) = 1dedc9fee9ca46eb73e1abc9d989093acbb5bf1bb474fe673af7f0591fa4b2d9.
  Command: sh build_seasdpi.sh libseasdpi.so   (run in this directory; the previous library, built the same way against libscip.so.10.0.3, had the sha256
  7827c9c4e9d8020f8f0c20b41456d8fbbbb2fcab72596f0b836c11e09e18b8c1 and does not load any more).
sha256(libseasdpi.so) = 378364e7f003b7da311a4fb912653adf35e6b2b6e2c3c2c71af8e3f9d7c80923

Process facts
  - exit(): libdsdp has ten exit(0) sites (sdpnfac.c, sdpsymb.c, internal consistency checks); --wrap=exit routes them to _exit(70).  The library has no
    undefined `exit` reference.  A worker host reports exit code 70 as a failed solve.
  - stderr: the interface prints "Tried to access solution information ... ahead of solving!" (sdpisolver_dsdp.c:2124) when a call is stopped by the time
    limit and IsAcceptable is read; SCIP-SDP prints the same.  Nothing is written to stdout.
  - the CPU clock (timing/clocktype = 1) has 0.01 s resolution: a tiny positive time limit does not always stop a small solve.  Preparation and DSDP setup
    are not interruptible.
