#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <time.h>
#include "dsdp5.h"

static double setup_time, solve_time, x_time, y0_time;
static long setup_calls, solve_calls, x_calls, y0_calls;
static long reuse2_calls, reuse4_calls, reuse7_calls, reuse10_calls, reuseother_calls;

static double now(void)
{
   struct timespec t;
   clock_gettime(CLOCK_MONOTONIC, &t);
   return t.tv_sec + 1e-9 * t.tv_nsec;
}

int DSDPSetup(DSDP dsdp)
{
   static int (*next)(DSDP);
   double start = now();
   int rc;
   int limit = -1;
   int (*getreuse)(DSDP, int*);
   if ( !next ) next = dlsym(RTLD_NEXT, "DSDPSetup");
   if ( !next ) return -1;
   getreuse = dlsym(RTLD_NEXT, "DSDPGetReuseMatrix");
   if ( getreuse && !getreuse(dsdp, &limit) )
   {
      if ( limit == 2 ) reuse2_calls++;
      else if ( limit == 4 ) reuse4_calls++;
      else if ( limit == 7 ) reuse7_calls++;
      else if ( limit == 10 ) reuse10_calls++;
      else reuseother_calls++;
   }
   rc = next(dsdp);
   setup_time += now() - start;
   setup_calls++;
   return rc;
}

int DSDPSolve(DSDP dsdp)
{
   static int (*next)(DSDP);
   double start = now();
   int rc;
   if ( !next ) next = dlsym(RTLD_NEXT, "DSDPSolve");
   if ( !next ) return -1;
   rc = next(dsdp);
   solve_time += now() - start;
   solve_calls++;
   return rc;
}

int DSDPComputeX(DSDP dsdp)
{
   static int (*next)(DSDP);
   double start = now();
   int rc;
   if ( !next ) next = dlsym(RTLD_NEXT, "DSDPComputeX");
   if ( !next ) return -1;
   rc = next(dsdp);
   x_time += now() - start;
   x_calls++;
   return rc;
}

int DSDPSetY0(DSDP dsdp, int index, double value)
{
   static int (*next)(DSDP, int, double);
   double start = now();
   int rc;
   if ( !next ) next = dlsym(RTLD_NEXT, "DSDPSetY0");
   if ( !next ) return -1;
   rc = next(dsdp, index, value);
   y0_time += now() - start;
   y0_calls++;
   return rc;
}

__attribute__((destructor)) static void report(void)
{
   fprintf(stderr, "PROFILE_DSDP setup=%ld/%.6f solve=%ld/%.6f computeX=%ld/%.6f setY0=%ld/%.6f\n",
      setup_calls, setup_time, solve_calls, solve_time, x_calls, x_time, y0_calls, y0_time);
   fprintf(stderr, "PROFILE_DSDP reuse_counts 2=%ld 4=%ld 7=%ld 10=%ld other=%ld\n",
      reuse2_calls, reuse4_calls, reuse7_calls, reuse10_calls, reuseother_calls);
}
