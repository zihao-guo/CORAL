/* Thin C entry for libseasdpi.so.  Everything of the interface itself is SCIP-SDP's unmodified sdpi layer (vendor/sdpi/*.c,
 * vendor/scipsdp/SdpVarfixer.c); this file only builds the three SCIP objects SCIPsdpiCreate needs (block memory, buffer memory,
 * message handler), frees them again, and exposes SdpVarfixer's merge routine with the handle's block memory.
 * All SCIPsdpi* functions are exported by the library and are called directly from ctypes (worker_solve.py). */
#include <stdlib.h>
#include "scip/def.h"
#include "scip/pub_message.h"
#include "blockmemshell/memory.h"
#include "sdpi/sdpi.h"
#include "scipsdp/SdpVarfixer.h"

typedef struct
{
   SCIP_SDPI*        sdpi;
   BMS_BLKMEM*       blkmem;
   BMS_BUFMEM*       bufmem;
   SCIP_MESSAGEHDLR* messagehdlr;
} SEASDPI;

/** creates block memory + buffer memory + (quiet) message handler + the sdpi; returns SCIP_RETCODE (1 = SCIP_OKAY) */
SCIP_EXPORT
int seasdpi_create(SEASDPI** out, int quiet)
{
   SEASDPI* h = (SEASDPI*) calloc(1, sizeof(SEASDPI));
   SCIP_RETCODE rc;

   if ( h == NULL )
      return SCIP_NOMEMORY;
   /* same arguments SCIP uses for its main memory: block memory chunk size / growth factor, buffer memory array growth */
   h->blkmem = BMScreateBlockMemory(1, 10);
   h->bufmem = BMScreateBufferMemory(SCIP_DEFAULT_MEM_ARRAYGROWFAC, SCIP_DEFAULT_MEM_ARRAYGROWINIT, FALSE);
   rc = SCIPmessagehdlrCreate(&h->messagehdlr, FALSE, NULL, quiet ? TRUE : FALSE, NULL, NULL, NULL, NULL, NULL);
   if ( rc != SCIP_OKAY )
      return rc;
   rc = SCIPsdpiCreate(&h->sdpi, h->messagehdlr, h->blkmem, h->bufmem);
   if ( rc != SCIP_OKAY )
      return rc;
   *out = h;
   return SCIP_OKAY;
}

/** raw SCIP_SDPI* of a handle (the argument of all SCIPsdpi* functions) */
SCIP_EXPORT
SCIP_SDPI* seasdpi_sdpi(SEASDPI* h)
{
   return h->sdpi;
}

/** SCIPsdpVarfixerMergeArrays (cons_sdp.c:4720-4721 uses it with originsorted = FALSE) with the handle's block memory.  The origin
 *  arrays (the saved entries of the folded columns, in the order of the fold loop) are merged, multiplied by scalar, into the target
 *  arrays (the constant matrix A_0 of one block), which must have room for tlen + nsaved entries (tmem).  Both inputs are sorted in
 *  place; *tlen returns the new length.  Returns SCIP_RETCODE (1 = SCIP_OKAY). */
SCIP_EXPORT
int seasdpi_merge_const(SEASDPI* h, double epsilon, int nsaved, int* srow, int* scol, double* sval, double scalar,
   int* trow, int* tcol, double* tval, int* tlen, int tmem)
{
   return SCIPsdpVarfixerMergeArrays(h->blkmem, epsilon, srow, scol, sval, nsaved, FALSE, scalar, trow, tcol, tval, tlen, tmem);
}

/** frees sdpi, message handler, buffer and block memory; returns remaining block memory (bytes, should be 0) */
SCIP_EXPORT
long long seasdpi_free(SEASDPI** ph)
{
   SEASDPI* h = *ph;
   long long left;

   if ( SCIPsdpiFree(&h->sdpi) != SCIP_OKAY )
      return -1;
   left = BMSgetBlockMemoryUsed(h->blkmem);
   BMSdestroyBufferMemory(&h->bufmem);
   BMSdestroyBlockMemory(&h->blkmem);
   (void) SCIPmessagehdlrRelease(&h->messagehdlr);
   free(h);
   *ph = NULL;
   return left;
}
