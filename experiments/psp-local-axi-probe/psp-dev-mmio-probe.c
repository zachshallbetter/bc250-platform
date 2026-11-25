/** @file
 * PSP Emulator - Unassigned-MMIO probe for the Robin mask-ROM boot path.
 *
 * Drop-in device for the cachenetics/PSPEmu fork (@ 02ec67b). It installs a
 * global unassigned-MMIO handler that (1) logs every stray access with
 * address, width and value and (2) injects a configurable read-back value so
 * execution continues past reads the base emulator would answer with 0.
 *
 * Purpose: characterize the stock Boot ROM's 32-bit write to PSP-local AXI
 * 0x03210000 (PC 0xffff0098) and the read-modify-write at 0x03210010, i.e.
 * VIRT-014 rung 1. See research/firmware/PSP-LOCAL-AXI-0x03210000.md.
 *
 * This file is a derivative of the GPL-3.0 PSPEmu project and is distributed
 * under the same licence. It performs no signature-verification defeat and
 * ships no firmware; it requires an authenticated mask ROM and flash image
 * supplied by the operator on an authorized basis.
 *
 * Copyright (C) 2026 bc250-platform contributors.
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <psp-devs.h>

/** Max targeted (addr,value) injection pairs read from the environment. */
#define PSP_PROBE_MAX_INJECT 16

typedef struct PSPPROBEINJECT
{
    uint32_t    uAddr;   /**< Absolute PSP-local MMIO address. */
    uint32_t    uVal;    /**< 32-bit value to return on a read of uAddr. */
} PSPPROBEINJECT;

typedef struct PSPDEVPROBE
{
    PPSPDEV             pDev;
    /** Default value returned for any unassigned read with no targeted match. */
    uint32_t            uDefaultRead;
    /** Targeted injections, parsed once at init. */
    PSPPROBEINJECT      aInject[PSP_PROBE_MAX_INJECT];
    uint32_t            cInject;
} PSPDEVPROBE;
typedef PSPDEVPROBE *PPSPDEVPROBE;


/**
 * Parse "0xADDR=0xVAL,0xADDR=0xVAL,..." from PSP_PROBE_INJECT into the table.
 * Parse "0xVAL" from PSP_PROBE_DEFAULT as the fallback read value (default 0).
 */
static void pspDevProbeParseEnv(PPSPDEVPROBE pThis)
{
    pThis->uDefaultRead = 0;
    pThis->cInject = 0;

    const char *pszDef = getenv("PSP_PROBE_DEFAULT");
    if (pszDef)
        pThis->uDefaultRead = (uint32_t)strtoul(pszDef, NULL, 0);

    const char *pszInj = getenv("PSP_PROBE_INJECT");
    if (!pszInj)
        return;

    char *pszCopy = strdup(pszInj);
    if (!pszCopy)
        return;

    char *pszSave = NULL;
    for (char *pszTok = strtok_r(pszCopy, ",", &pszSave);
         pszTok && pThis->cInject < PSP_PROBE_MAX_INJECT;
         pszTok = strtok_r(NULL, ",", &pszSave))
    {
        char *pszEq = strchr(pszTok, '=');
        if (!pszEq)
            continue;
        *pszEq = '\0';
        pThis->aInject[pThis->cInject].uAddr = (uint32_t)strtoul(pszTok, NULL, 0);
        pThis->aInject[pThis->cInject].uVal  = (uint32_t)strtoul(pszEq + 1, NULL, 0);
        pThis->cInject++;
    }
    free(pszCopy);
}


static void pspDevProbeMmioRead(PSPADDR offMmio, size_t cbRead, void *pvVal, void *pvUser)
{
    PPSPDEVPROBE pThis = (PPSPDEVPROBE)pvUser;
    uint32_t uVal = pThis->uDefaultRead;

    for (uint32_t i = 0; i < pThis->cInject; i++)
        if (pThis->aInject[i].uAddr == (uint32_t)offMmio)
        {
            uVal = pThis->aInject[i].uVal;
            break;
        }

    /* Width-safe fill (reads are 1/2/4 bytes). */
    memset(pvVal, 0, cbRead);
    memcpy(pvVal, &uVal, cbRead < sizeof(uVal) ? cbRead : sizeof(uVal));

    fprintf(stderr, "[probe] MMIO  READ  addr=%#010x cb=%zu -> %#010x%s\n",
            (uint32_t)offMmio, cbRead, uVal,
            uVal != pThis->uDefaultRead ? "  (injected)" : "");
}


static void pspDevProbeMmioWrite(PSPADDR offMmio, size_t cbWrite, const void *pvVal, void *pvUser)
{
    (void)pvUser;
    uint32_t uVal = 0;
    memcpy(&uVal, pvVal, cbWrite < sizeof(uVal) ? cbWrite : sizeof(uVal));

    /* The target observations: the SP-derived write to +0x00 and the RMW at +0x10. */
    const char *pszTag = "";
    if ((uint32_t)offMmio == 0x03210000) pszTag = "  <-- 0x03210000 +0x00 (SP-derived write)";
    else if ((uint32_t)offMmio == 0x03210010) pszTag = "  <-- 0x03210010 +0x10 (RMW)";

    fprintf(stderr, "[probe] MMIO  WRITE addr=%#010x cb=%zu <- %#010x%s\n",
            (uint32_t)offMmio, cbWrite, uVal, pszTag);
}


static int pspDevProbeInit(PPSPDEV pDev)
{
    PPSPDEVPROBE pThis = (PPSPDEVPROBE)&pDev->abInstance[0];
    pThis->pDev = pDev;
    pspDevProbeParseEnv(pThis);

    fprintf(stderr, "[probe] installed: default-read=%#010x, %u targeted injection(s)\n",
            pThis->uDefaultRead, pThis->cInject);

    /* Catch every access the device tree does not model. Pair PC with each
     * line via the emulator's existing instruction trace (--trace), matched
     * by access order; the fork reports PC 0xffff0098 for the stock write. */
    return PSPEmuIoMgrMmioUnassignedSet(pDev->hIoMgr,
                                        pspDevProbeMmioRead,
                                        pspDevProbeMmioWrite,
                                        "mmio-probe", pThis);
}


static void pspDevProbeDestruct(PPSPDEV pDev)
{
    (void)pDev;
}


const PSPDEVREG g_DevRegMmioProbe =
{
    /** pszName */
    "mmio-probe",
    /** pszDesc */
    "Unassigned-MMIO probe (VIRT-014 rung 1)",
    /** cbInstance */
    sizeof(PSPDEVPROBE),
    /** pfnInit */
    pspDevProbeInit,
    /** pfnDestruct */
    pspDevProbeDestruct,
    /** pfnReset */
    NULL
};
