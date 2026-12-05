/* Diagnostic for simple sequential solves: count LP rows matching the
 * objective vector and DSDP setup calls using reuse cap 2.  Such a row is
 * consistent with an objective cutoff but could also be an ordinary LP row;
 * compare identical cutoff-on/off models and inspect the input.  The global
 * scratch state makes this unsuitable for concurrent or nested DSDP objects. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <math.h>
#include <stdio.h>
#include "dsdp5.h"

static int nvars;
static double objective[4097];
static long setups, cap2, lp_calls, objective_rows, unsupported;

int DSDPCreate(int n, DSDP* dsdp)
{
   static int (*next)(int, DSDP*);
   int i;
   if (!next) next = dlsym(RTLD_NEXT, "DSDPCreate");
   if (!next) return -1;
   nvars = n;
   for (i = 0; i <= n && i < 4097; ++i) objective[i] = 0.0;
   return next(n, dsdp);
}

int DSDPSetDualObjective(DSDP dsdp, int index, double value)
{
   static int (*next)(DSDP, int, double);
   if (!next) next = dlsym(RTLD_NEXT, "DSDPSetDualObjective");
   if (!next) return -1;
   if (0 <= index && index < 4097) objective[index] = value;
   return next(dsdp, index, value);
}

int LPConeSetData2(LPCone cone, int rows, const int beg[], const int indices[], const double values[])
{
   static int (*next)(LPCone, int, const int[], const int[], const double[]);
   int row, col, p;
   if (!next) next = dlsym(RTLD_NEXT, "LPConeSetData2");
   if (!next) return -1;
   ++lp_calls;
   if (nvars >= 4097 || nvars < 0)
      ++unsupported;
   else
      for (row = 0; row < rows; ++row)
      {
         int matches = 1, nonzero = 0;
         for (col = 0; col < nvars; ++col)
         {
            double value = 0.0;
            for (p = beg[col]; p < beg[col+1]; ++p)
               if (indices[p] == row) value += values[p];
            if (fabs(value + objective[col+1]) > 1e-8) matches = 0;
            nonzero |= value != 0.0;
         }
         objective_rows += matches && nonzero;
      }
   return next(cone, rows, beg, indices, values);
}

int DSDPSetup(DSDP dsdp)
{
   static int (*next)(DSDP);
   int reuse = -1;
   if (!next) next = dlsym(RTLD_NEXT, "DSDPSetup");
   if (!next) return -1;
   if (!DSDPGetReuseMatrix(dsdp, &reuse) && reuse == 2) ++cap2;
   ++setups;
   return next(dsdp);
}

__attribute__((destructor)) static void report(void)
{
   fprintf(stderr, "CUTOFF_TRACE setups=%ld cap2=%ld lp_calls=%ld objective_rows=%ld unsupported=%ld\n",
      setups, cap2, lp_calls, objective_rows, unsupported);
}
