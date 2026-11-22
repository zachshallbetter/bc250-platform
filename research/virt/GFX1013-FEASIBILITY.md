# gfx1013 ISA feasibility: LLVM and gem5 (VIRT-006)

**Status:** an offline source study at pinned revisions, plus disassembly of original instruction streams with an installed llvm-mc. Nothing was built, run on a GPU or simulated. No firmware or vendor code was used. Ticket: [VIRT-006](https://github.com/zachshallbetter/bc250-platform/issues/103). It depends on the [Robin device contract](ROBIN-DEVICE-CONTRACT.md) (VIRT-002).

- Machine-readable matrix: [`gfx1013-feasibility.json`](gfx1013-feasibility.json), validated by [its schema](../../schemas/gfx1013-feasibility.schema.json).
- Decode fixtures and recorded output: [`gfx1013/`](gfx1013/).
- Tests: [`tests/test_gfx1013_feasibility.py`](../../tests/test_gfx1013_feasibility.py).

**Bottom line:** LLVM fully defines gfx1013 as a target: its features, encodings and assembler syntax. That is not execution: LLVM produces and decodes code, and it does not run it. gem5 has no gfx10 (RDNA) ISA at all. Its GPU models are gfx9-era Vega/CDNA, so it cannot decode gfx1013 code, let alone execute it. The recommended next step, if pursued, is a small new functional interpreter for a bounded subset, with LLVM's disassembler as the decode oracle. This study recommends against adapting gem5 and against full-system or cycle-accurate work.

## Pinned sources

| Source | Revision | Files read (SHA-256 in the matrix) |
|---|---|---|
| LLVM | `llvmorg-23.1.5` = `392dfff97d29b59d77e5cac6d4b6ef2585fe7117` | `GCNProcessors.td`, `AMDGPU.td`, `MIMGInstructions.td`, `SOPInstructions.td`, `VOP1/VOP2Instructions.td`, `FLATInstructions.td`, `IntrinsicsAMDGPU.td`, `AMDGPUUsage.rst`, `AMDGPU/AMDGPUAsmGFX1013.rst` |
| gem5 | `v26.0.0.0` = `fed0e07e930fecf1e73dce94dd44e69a5bf70c46` | Full tree listing, `src/gpu-compute/GPU.py`, `src/arch/amdgpu/vega/gpu_decoder.cc`, `configs/example/gpufs/{runfs.py, amd/AmdGPUOptions.py, system/amdgpu.py}` |
| Disassembler | Homebrew LLVM 23.1.5 `llvm-mc` (same release as the LLVM pin) | Run on the four original streams in [`decode-fixtures.json`](gfx1013/decode-fixtures.json) |

## What LLVM says about gfx1013 (code_found and documented)

- **Target.** `gfx1013` is a `ProcessorModel` with `FeatureISAVersion10_1_3` (`GCNProcessors.td:229-231`).
- **Usage table.** `AMDGPUUsage.rst:532-537` lists it as an APU with `cumode`, `wavefrontsize64` and `xnack`, absolute flat scratch, and no product names yet.
- **Difference from gfx1010.** The only difference is `FeatureGFX10_AEncoding`, "Has BVH ray tracing instructions" (`AMDGPU.td:748-751, 1944-1968`).
  - That feature gates `image_msaa_load`, `image_bvh_intersect_ray` and `image_bvh64_intersect_ray` (`MIMGInstructions.td:1912-1922`). The generated gfx1013 syntax page lists exactly these three (`AMDGPUAsmGFX1013.rst:36-45`).
  - gfx1013 lacks the dot-product instructions that gfx1011 and gfx1012 add.
  - `gfx10-1-generic` code never uses the BVH instructions (`AMDGPUUsage.rst:769-786`).
- **Shared GFX10 features.** gfx1013 shares the GFX10 base: VOP3 literals, DPP8, NSA image addressing, 16-bit and packed math, and scalar stores and atomics (`AMDGPU.td:1544-1570, 1907-1924`). It also shares the gfx101x hazard list (`AMDGPU.td:1926-1937`).
- **Wave size.** The native GFX10 wave size is 32. The `wavefrontsize64` feature switches to wave64 (`AMDGPUUsage.rst:939-942`).
- **Memory model.** The GFX10-GFX11 model applies: work-group processors (WGPs), CU or WGP wavefront mode, one LDS per WGP and a vector L0 cache per CU (`AMDGPUUsage.rst:13436-13470`).

## What gem5 offers (code_found)

- **ISA.** `GfxVersion` allows only `gfx900`, `gfx902`, `gfx908`, `gfx90a`, `gfx942` and `gfx950` (`GPU.py:47-48`). The only GPU ISA directory is `src/arch/amdgpu/vega`, and no path in the tree mentions gfx10, Navi or RDNA.
- **Full-system devices.** Vega10, MI100, MI200, MI300X and MI355X, each with a fixed PCI device ID (`runfs.py:133-142`, `system/amdgpu.py:192-215`). There is no APU or Cyan Skillfish device.
- **Wavefront size.** The default is 64 (`GPU.py:83`, `AmdGPUOptions.py:84`).
- **Invalid opcodes.** The Vega decoder calls `fatal()` on one (`gpu_decoder.cc:14029-14034`). It contains no DPP8 or NSA handling, by text search of that file.

## Decode results (llvm-mc 23.1.5)

Command: `llvm-mc --disassemble -triple=amdgcn -mcpu={gfx1013|gfx1010|gfx900} <stream>.txt`. The output is recorded in [`decode-golden.json`](gfx1013/decode-golden.json). Regenerate or check it with `python3 tools/gfx1013_decode.py --check`.

| Stream | gfx1013 | gfx1010 | gfx900 |
|---|---|---|---|
| `scalar_vector` | decodes as written | identical | different: `s_mov_b32` → `s_cmov_b64`, `v_add_nc_u32` → VOP2/interp ops |
| `memory` | decodes as written | identical | `global_load_dword` invalid |
| `bvh` | `image_bvh_intersect_ray` | invalid encoding | invalid encoding, trailing word misread |
| `unsupported` | both words reported invalid, then `s_endpgm` | same | same |

The gfx900 differences follow from opcode remapping between generations:
- gfx10 `s_mov_b32` is SOP1 0x03, while gfx9 uses 0x00 (`SOPInstructions.td:2437, 3413`);
- gfx10 `global_load_dword` is 0x0c, while gfx9 uses 0x14 (`FLATInstructions.td:3121, 2837`).

A gfx9 decoder such as gem5's therefore cannot be reused for gfx1013 code.

**Required semantics per instruction.** LLVM gives encodings, operand syntax, selection patterns and intrinsic signatures:
- `s_mov_b32` is a SOP1 move;
- `s_add_u32` is a SOP2 add that sets SCC;
- `v_mov_b32` and `v_add_nc_u32` are the per-lane move and the add without carry (`VOP2Instructions.td:2384-2385`);
- `global_load_dword` and `global_store_dword` are flat global-segment accesses (`FLATInstructions.td:1105, 1127, 2269`);
- `s_waitcnt` follows the GFX10 counter rules (`SOPInstructions.td:1690`, memory-model section);
- `image_bvh_intersect_ray` takes a node pointer, ray extent, origin, direction and inverse direction, and returns four dwords (`IntrinsicsAMDGPU.td:2924-2928`).

Exact result semantics, especially BVH traversal, need AMD's RDNA1 ISA reference, which is not pinned here. That is the main missing input.

## Feasibility recommendation

| Stage | Scope | Status | Complexity | Entry criterion |
|---|---|---|---|---|
| A | decode | done | low | Original streams decode reproducibly, with explicit invalid results (this ticket) |
| B | functional interpreter for a bounded subset (scalar, vector ALU, global memory, wave32) | not started | medium | Pinned semantics reference, plus expected results for every fixture written independently of the interpreter |
| C | adapt gem5 Vega to gfx10 | no-go | very high | Only if upstream gem5 gains a gfx10/RDNA ISA |
| D | full-system (command processor, SDMA, driver) | blocked | very high | Firmware provenance and a lawful execution plan (VIRT-004) |
| E | cycle-accurate | no-go | very high | Timing traces from a fingerprinted BC-250 |

Adapting gem5 would need a new decoder, wave32 handling, the GFX10 memory model and a new APU device. That replaces most of the gfx9 path rather than reusing it.

**Go/no-go:** start stage B only when every fixture instruction has an expected result written from a pinned semantics reference, and the interpreter returns an explicit unsupported result for everything else. Any claim of correct gfx1013 execution needs comparison with results from real hardware, which this project does not have.

## Limits

- Decoding shows how LLVM reads bytes. It is not evidence of how any device or simulator executes them. No row in the matrix claims execution correctness, and the schema forbids it.
- gem5 absence findings rest on the cited files and the full tree listing. The Ruby GPU cache protocols and other files were not read.
- The BC-250's gfx1013 identity and its 24 enabled compute units come from a community report recorded in the VIRT-002 contract, not from a board observation.
- No GPU, firmware, network service or hardware was touched. There is nothing to roll back.
