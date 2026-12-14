# Licensing and redistribution

The project's original work is licensed under the [Apache License 2.0](../LICENSE), chosen by the maintainer on 2026-12-13. Redistributions and derivative works must keep the [NOTICE](../NOTICE) file, which credits Zach Shallbetter as the author. The Rust Cargo packages declare `license = "Apache-2.0"` through the workspace.

## Files under other licenses

Six files derived from GPL projects keep their own SPDX headers and stay under the GPL: the four PSP emulator scripts and probe in `experiments/psp-local-axi-probe/` and `research/virt/` (GPL-3.0-or-later), and the QEMU device stub `research/virt/robin-pci/robin-pci-stub.c` (GPL-2.0-or-later). NOTICE lists them. Keep the original header on any new file adapted from GPL code, and add it to NOTICE.

## Third-party material

The Apache license covers only what this project wrote. Kernel, Mesa, ROCm, firmware and third-party tools have their own licenses. Names, hashes, offsets, short excerpts and data cited from vendor documents, community projects, BIOS setup text and firmware structures remain under their owners' terms. Track source provenance and exact upstream revisions. Do not commit proprietary BIOS/SMU blobs or third-party code merely because it was available to download.

BC-250 BIOS images stay in the git-ignored `firmware-dumps/` and are never committed; records cite them by SHA-256. Only the reviewed setup-menu exports described in [CLOUD-WORKBENCH.md](CLOUD-WORKBENCH.md#storage-policy) are committed and deployed, with the maintainer's approval.
