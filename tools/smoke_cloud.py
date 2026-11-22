"""Cloud API contract smoke test; uses only Python stdlib.

Usage: python tools/smoke_cloud.py https://your-simulation-host.example
No hardware, credentials or firmware accessed.
"""
import json
import sys
import urllib.error
import urllib.request


def fetch(base, path, payload=None):
    encoded = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(
        base.rstrip("/") + path,
        data=encoded,
        headers={"Content-Type": "application/json"} if encoded is not None else {},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def smoke(base):
    health, h = fetch(base, "/healthz")
    assert health == 200 and h["mode"] == "simulation"
    code, model = fetch(base, "/v1/model")
    assert code == 200 and model["physical_board_connected"] is False
    code, cases = fetch(base, "/v1/self-test")
    assert code == 200 and cases["passed"] and cases["test_count"] == 7
    code, components = fetch(base, "/v1/components")
    assert code == 200 and len(components["component_models"]) >= 11
    code, good = fetch(base, "/v1/simulations", {"scenario": "nominal_boot"})
    assert code == 200 and good["success"] and good["final_state"]["system"] == "ready"
    assert good["evidence"]["origin"] == "synthetic_model"
    code, faulty = fetch(base, "/v1/simulations", {
        "scenario": "fan_tach_loss", "max_ticks": 3, "fault_tick": 6
    })
    assert code == 200 and not faulty["success"] and faulty["missing_assertions"]
    code, rejected = fetch(base, "/v1/simulations", {
        "scenario": "nominal_boot", "target_environment": "physical"
    })
    assert 400 <= code < 500
    digest = good["trace_sha256"]
    code, repeated = fetch(base, "/v1/simulations", {"scenario": "nominal_boot"})
    assert code == 200 and digest == repeated["trace_sha256"]
    print("PASS: 8 API checks; MODEL_ONLY; no hardware accessed")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].startswith(("http://", "https://")):
        raise SystemExit("usage: python tools/smoke_cloud.py https://sim.example")
    raise SystemExit(smoke(sys.argv[1]))
