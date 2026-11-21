# Console compatibility architecture decisions

## ADR-CONSOLE-001: Linux remains the host
Sony PS5 OS boot is out of scope; use independently implemented compatibility components. Reason: proprietary secure boot and system software dependencies; Linux already supports BC-250 graphics research.

## ADR-CONSOLE-002: Native GPU is a research hypothesis
BC-250's related GPU architecture warrants testing native command paths, but no title compatibility or performance is assumed. Start with passive parsing and open test fixtures. Raw GPU submission requires L2 supervised approval.

## ADR-CONSOLE-003: Upstream before fork
Compare BC5 and KytyPS5-Native ancestry, code health, licenses, supported build systems, and reproducibility before integration. Track exact commit SHAs and avoid vendoring unreviewed code.

## ADR-CONSOLE-004: GTA VI is a stretch target
Do not promise launch, playability, or distribution. Use evidence gates G0–G5; publish negative results and blockers.

## ADR-CONSOLE-005: No protected game assets
No proprietary PS5 OS, game files, keys, SDK components or dumps in Git, CI, issue bodies or published artifacts. All publicly reproducible fixtures must be original/open-source/licensed.

## ADR-CONSOLE-006: Isolate runtime research
Experimental BC-250 boot environment only; stable TV/gaming environment remains unchanged. Do not run direct graphics commands in cloud CI. Agent controller enforces permissions independently of text prompts.