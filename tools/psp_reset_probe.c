#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#include <psp-cfg.h>
#include <psp-ccd.h>
#include <psp-core.h>
#include <psp-iom.h>
#include <psp-profile.h>

enum { STEP_BUDGET = 4096, FLASH_BYTES = 16 * 1024 * 1024 };
static unsigned instructions_reached;
static unsigned flash_reads;
static uint32_t first_pc;
static uint32_t last_pc;
static bool unassigned;
static unsigned io_origin;
static bool io_write;
static uint64_t io_address;
static size_t io_width;

/* Observe the original I/O path. Record metadata only. */
void bc250_note_unassigned(unsigned origin, bool write, uint64_t address, size_t width)
{
    if (unassigned)
        return;
    unassigned = true;
    io_origin = origin;
    io_write = write;
    io_address = address;
    io_width = width;
}

static void observe_instruction(PSPCORE core, PSPCORETP trace, uint32_t flags,
                                PSPADDR address, uint32_t width, const void *value, void *user)
{
    if (!instructions_reached)
        first_pc = address;
    instructions_reached++;
    last_pc = address;
}

static void observe_flash_read(SMNADDR address, const char *device, SMNADDR offset,
                               size_t width, const void *value, uint32_t flags, void *user)
{
    flash_reads++;
}

int main(int argc, char **argv)
{
    if (argc != 3)
        return EXIT_FAILURE;
    const char *options[] = {
        argv[0], "--psp-profile", "zen2-standard", "--emulation-mode", "on-chip-bl",
        "--on-chip-bl", argv[1], "--flash-rom", argv[2],
    };
    PSPEMUCFG config = {0};
    int status = PSPCfgParse(&config, sizeof(options) / sizeof(options[0]), options);
    if (status) {
        printf("BC250 configuration_status=%d\n", status);
        return EXIT_FAILURE;
    }

    PSPCCD ccd = NULL;
    PSPCORE core = NULL;
    PSPCORETP trace = NULL;
    PSPIOM io = NULL;
    PSPIOMTP flash_trace = NULL;
    status = PSPEmuCcdCreate(&ccd, 0, 0, &config);
    if (!status)
        status = PSPEmuCcdQueryCore(ccd, &core);
    if (!status)
        status = PSPEmuCoreTraceRegister(core, 0, UINT32_MAX, PSPEMU_CORE_TRACE_F_EXEC,
                                         ARMASID_ANY, observe_instruction, NULL, &trace);
    if (!status)
        status = PSPEmuCcdQueryIoMgr(ccd, &io);
    if (!status) {
        SMNADDR start = config.pPspProfile->SmnAddrFlashStart;
        status = PSPEmuIoMgrSmnTraceRegister(io, start, start + FLASH_BYTES - 1, 0,
                                           PSPEMU_IOM_TRACE_F_READ | PSPEMU_IOM_TRACE_F_AFTER,
                                           observe_flash_read, NULL, &flash_trace);
    }
    printf("BC250 core_setup_status=%d\n", status);
    if (!status) {
        unsigned steps = 0;
        const char *stop = "step_budget";
        for (; steps < STEP_BUDGET; steps++) {
            unsigned before = instructions_reached;
            status = PSPEmuCoreExecRun(core, PSPEMU_CORE_EXEC_F_DEFAULT, 1,
                                      PSPEMU_CORE_EXEC_INDEFINITE);
            if (unassigned) {
                stop = "unassigned_io";
                break;
            }
            if (status) {
                stop = "core_status";
                break;
            }
            if (instructions_reached != before + 1) {
                stop = "instruction_checkpoint_missing";
                break;
            }
            uint32_t next_pc;
            status = PSPEmuCoreQueryReg(core, PSPCOREREG_PC, &next_pc);
            if (status || next_pc < UINT32_C(0xffff0000)) {
                stop = status ? "pc_query_failed" : "leaving_rom_address_range";
                if (!status)
                    printf("BC250 next_pc=%08" PRIx32 "\n", next_pc);
                steps++;
                break;
            }
        }
        printf("BC250 stop=%s status=%d completed_steps=%u instructions_reached=%u\n",
               stop, status, steps, instructions_reached);
        if (instructions_reached)
            printf("BC250 first_pc=%08" PRIx32 " last_reached_pc=%08" PRIx32 "\n", first_pc, last_pc);
        printf("BC250 modeled_flash_reads=%u\n", flash_reads);
        if (unassigned)
            printf("BC250 io_origin=%u io_direction=%s io_address=%" PRIx64 " io_width=%zu\n",
                   io_origin, io_write ? "write" : "read", io_address, io_width);
    }
    if (flash_trace)
        PSPEmuIoMgrTpDeregister(flash_trace);
    if (trace)
        PSPEmuCoreTraceDeregister(trace);
    if (ccd)
        PSPEmuCcdDestroy(ccd);
    PSPCfgFree(&config);
    return status ? EXIT_FAILURE : EXIT_SUCCESS;
}
