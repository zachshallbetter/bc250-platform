# Ten goals after the Robin reset regression

The guarded Alpine guest has enumerated the device, read the synthetic discovery buffer, rejected known faults, and decoded one fictional IP record. The paused QEMU test verifies that reset clears both synthetic BAR5 index latches. Those runs establish the current model's behavior. Physical Robin behavior and AMDGPU initialization remain open. [Discovery and reset evidence](ROBIN-DISCOVERY-FIXTURE.md) · [G3.3 and M5](FIDELITY-GATES.md)

| # | Goal | Evidence that completes it | Status or dependency |
|---|---|---|---|
| 1 | Verify the BAR5 access contract | A paused-QEMU report records the first refusal for unsupported access widths, offsets and writes. A valid 32-bit read afterward proves the fixture state is intact. | Offline, ready |
| 2 | Compare the indexed-read traces | Replay the Python model and QEMU's accepted and rejected accesses over the same fixture. Compare ordered operations and report the first difference by offset and operation. | Offline, follows 1 |
| 3 | Check discovery transport branch boundaries | Test readiness unavailable and unusable VRAM size as distinct stops. Mark direct aperture, system-memory fallback and newer scratch-register lookup separately with their source conditions. | Offline, source and fixture work |
| 4 | Decode more than one synthetic IP entry | The guarded guest and host independently agree on the ordered identities and versions from an original multi-entry fixture. An unsupported layout yields a named stop. | Offline, follows single-record baseline |
| 5 | Pin the path from PCI match to the first unsupported driver request | A versioned source matrix identifies the applicable PCI, BAR, discovery, firmware, reset and memory branches and their prerequisites. It records the first unresolved request for each reviewed branch. | Offline source work, no driver run |
| 6 | Qualify a future AMDGPU-capable guest while keeping binding disabled | A reproducible guest manifest pins its package, kernel config, binary digests and all guards. An inventory run confirms no driver, AMDGPU module or DRM nodes. | Offline, follows 5 |
| 7 | Complete the first paired PCI comparison | A commissioned, fingerprinted board and the guarded virtual guest yield an admissible VIRT-013 report with a field-by-field match or mismatch. | Board required. PLAT/LAB supply the run; the [VIRT-022 capture adapter](parity/PAIRED-COMPARISON.md#physical-capture-adapter-virt-022) turns it into the physical record |
| 8 | Qualify physical discovery transport and firmware requests | Approved, source-linked board evidence ties readiness, size, chosen transport, runtime table digest and observed firmware requests to the same configuration. It names any unresolved transitions. | Board and separately reviewed evidence collection required |
| 9 | Reassess G3.3 and M5 | A written decision maps results to identity, BAR, discovery, firmware, first unknown request and stop criteria. Any missing prerequisite keeps M5 closed. | Follows 5–8 |
| 10 | Validate the first approved driver boundary | If the gate decision and separate authorization permit it, a bounded guest run records the last supported request and stops at the first unsupported one. A repeat run reproduces that boundary with pinned inputs. | Gated. No driver binding under the current work |

Milestones 7–10 depend on evidence outside the offline fixture lane. Ring submission, rendering, VCN and compute correctness have their own milestones and require independent output evidence.
