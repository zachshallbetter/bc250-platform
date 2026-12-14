"""Boot chain: the stages from power-on to the BIOS, as the PSP boot model records them.

Each stage comes from research/firmware/psp-boot-chain.json with the processor
that runs it, and an arrow from each stage to its recorded successors. The
model's ordering is unverified on a board (ordering_observed_on_board).
"""

import json
import sys

from projections import request, result

MODEL = "research/firmware/psp-boot-chain.json"

PROCESSORS = {"psp": "PSP (security processor)", "smu": "SMU (power management)", "x86": "x86 cores"}


def main():
    if not request.subject_exists(MODEL):
        result(entities=[], relationships=[], schema="dag/v0")
        return
    with open(f"{request.root}/{MODEL}", encoding="utf-8") as handle:
        model = json.load(handle)
    stages = {stage["id"]: stage for stage in model["stages"]}

    entities = {}
    relationships = {}
    for stage_id, stage in stages.items():
        processor = PROCESSORS.get(stage["processor"])
        if processor is None:
            print(f"boot-chain: unknown processor {stage['processor']!r} on {stage_id}", file=sys.stderr)
            sys.exit(1)
        entities[stage_id] = {
            "kind": stage["processor"],
            "label": stage["label"],
            "data": {"subtitle": processor, "status": stage["status"]},
            "evidence": [{"kind": "file", "source": MODEL}],
        }
        for successor in stage["successors"]:
            if successor not in stages:
                print(f"boot-chain: {stage_id} names unknown successor {successor!r}", file=sys.stderr)
                sys.exit(1)
            relationships[f"precedes:{stage_id}->{successor}"] = {
                "kind": "precedes", "from": stage_id, "to": successor,
            }

    result(entities=entities, relationships=relationships, schema="dag/v0")


main()
