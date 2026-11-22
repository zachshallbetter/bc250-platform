#![forbid(unsafe_code)]
//! Cloud-facing simulation-only interface. Endpoints have no hardware adapter,
//! filesystem write, job execution, binary ingestion or privileged operation.

pub mod model;

use axum::{
    extract::DefaultBodyLimit,
    http::StatusCode,
    routing::{get, post},
    Json, Router,
};
use model::{
    component_catalog, simulate, Scenario, SimulationReport, SimulationRequest, VariantProfile,
    COMMUNITY_REVISION, GENCAD_SHA256, MODEL_VERSION,
};
use serde::Serialize;
use serde_json::{json, Value};

const BODY_LIMIT_BYTES: usize = 8192;

pub fn router() -> Router {
    Router::new()
        .route("/", get(root))
        .route("/healthz", get(health))
        .route("/v1/model", get(model_info))
        .route("/v1/components", get(components))
        .route("/v1/scenarios", get(scenarios))
        .route("/v1/self-test", get(self_test))
        .route("/v1/simulations", post(run_simulation))
        .layer(DefaultBodyLimit::max(BODY_LIMIT_BYTES))
}

async fn root() -> Json<Value> {
    Json(json!({
        "service": "bc250-cloud",
        "mode": "MODEL_ONLY",
        "documentation": "/v1/model",
        "healthcheck": "/healthz",
        "self_test": "/v1/self-test",
        "simulation_endpoint": "POST /v1/simulations",
        "no_hardware_access": true
    }))
}

async fn health() -> Json<Value> {
    Json(json!({"status": "ok", "service": "bc250-cloud", "mode": "simulation"}))
}

async fn model_info() -> Json<Value> {
    Json(json!({
        "schema_version": "0.1",
        "model_version": MODEL_VERSION,
        "mode": "simulation",
        "physical_board_connected": false,
        "backend": "original_synthetic_state_machine",
        "source_claims": {
            "gencad_sha256": GENCAD_SHA256,
            "community_revision": COMMUNITY_REVISION,
            "physical_board_verified": false
        },
        "limits": {"max_virtual_ticks": 32, "max_request_bytes": BODY_LIMIT_BYTES},
        "subsystems": [
            "synthetic_power_controllers",
            "synthetic_super_io_fan_and_watchdog",
            "synthetic_firmware_identity_and_variant_conflicts",
            "synthetic_gddr6_training_outcome",
            "synthetic_apu_and_platform_io_readiness"
        ],
        "not_emulated": [
            "real_cpu_gpu_execution", "physical_voltages_or_timings",
            "firmware_binaries", "BIOS_or_PSP_execution",
            "actual_gddr6_training", "true_PCI_devices", "QEMU"
        ],
        "safety": "L0 MODEL_ONLY; no physical operations, firmware or hardware APIs"
    }))
}

async fn components() -> Json<Value> {
    Json(json!({
        "schema_version": "0.1",
        "origin": "external_source",
        "physical_board_verified": false,
        "component_models": component_catalog(),
        "not_verified": [
            "installed_part_markings", "connector_orientation",
            "rail_voltage", "power_sequence", "firmware_contents"
        ]
    }))
}

async fn scenarios() -> Json<Value> {
    Json(json!({
        "schema_version": "0.1",
        "mode": "simulation",
        "scenario_names": Scenario::ALL,
        "variant_profiles": ["gencad", "community"],
        "fault_tick": "optional virtual tick (1-32), scenario-specific bounds",
        "max_ticks": "optional integer (1-32), default 12",
        "request_example": {
            "scenario": "fan_tach_loss",
            "variant_profile": "gencad",
            "fault_tick": 6,
            "max_ticks": 12
        }
    }))
}

#[derive(Serialize)]
struct ApiError {
    error: String,
    mode: &'static str,
    authorized_hardware_operations: [String; 0],
}

async fn run_simulation(
    Json(request): Json<SimulationRequest>,
) -> Result<Json<SimulationReport>, (StatusCode, Json<ApiError>)> {
    simulate(request).map(Json).map_err(|message| {
        (
            StatusCode::BAD_REQUEST,
            Json(ApiError {
                error: message,
                mode: "simulation",
                authorized_hardware_operations: [],
            }),
        )
    })
}

async fn self_test() -> (StatusCode, Json<Value>) {
    let mut results = Vec::new();
    let mut passed = true;
    for scenario in Scenario::ALL {
        let request = SimulationRequest {
            scenario,
            variant_profile: VariantProfile::Gencad,
            max_ticks: None,
            fault_tick: None,
        };
        let check = simulate(request);
        let ok = match &check {
            Ok(report) => report.success && report.evidence.origin == "synthetic_model"
                && report.source_reference.physical_revision_verified == false
                && report.trace_sha256.len() == 64,
            Err(_) => false,
        };
        passed &= ok;
        results.push(json!({
            "scenario": scenario,
            "passed": ok,
            "state": check.ok().map(|r| r.final_state.system),
        }));
    }
    let negative = simulate(SimulationRequest {
        scenario: Scenario::FanTachLoss,
        variant_profile: VariantProfile::Community,
        max_ticks: Some(3),
        fault_tick: Some(6),
    });
    let negative_ok = matches!(negative, Ok(ref result) if
        !result.success && result.missing_assertions.contains(&"fault_detected")
        && result.evidence.origin == "synthetic_model"
    );
    passed &= negative_ok;
    results.push(json!({
        "scenario": "missing_injected_fault_negative",
        "passed": negative_ok
    }));
    (
        if passed { StatusCode::OK } else { StatusCode::INTERNAL_SERVER_ERROR },
        Json(json!({
            "passed": passed,
            "test_count": results.len(),
            "results": results,
            "mode": "MODEL_ONLY",
            "physical_device_accessed": false,
            "tests_cover": "deterministic original synthetic behavior, not electrical fidelity",
        })),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use axum::{body::{to_bytes, Body}, http::Request};
    use tower::ServiceExt;

    async fn json_get(path: &str) -> (StatusCode, Value) {
        let response = router().oneshot(
            Request::builder().uri(path).body(Body::empty()).unwrap()
        ).await.unwrap();
        let status = response.status();
        let bytes = to_bytes(response.into_body(), 256 * 1024).await.unwrap();
        (status, serde_json::from_slice(&bytes).unwrap())
    }

    #[tokio::test]
    async fn public_read_model_is_explicitly_synthetic() {
        let (status, body) = json_get("/v1/model").await;
        assert_eq!(status, StatusCode::OK);
        assert_eq!(body["physical_board_connected"], false);
        assert_eq!(body["mode"], "simulation");
        assert_eq!(body["source_claims"]["physical_board_verified"], false);
    }

    #[tokio::test]
    async fn in_service_self_tests_pass() {
        let (status, body) = json_get("/v1/self-test").await;
        assert_eq!(status, StatusCode::OK);
        assert_eq!(body["passed"], true);
        assert_eq!(body["test_count"], 7);
    }

    #[tokio::test]
    async fn handles_json_experiment_and_rejects_physical_targets() {
        let req = json!({"scenario": "fan_tach_loss", "variant_profile": "community", "fault_tick": 6});
        let response = router().oneshot(Request::builder()
            .method("POST").uri("/v1/simulations")
            .header("content-type", "application/json")
            .body(Body::from(req.to_string())).unwrap()).await.unwrap();
        assert_eq!(response.status(), StatusCode::OK);
        let bytes = to_bytes(response.into_body(), 256 * 1024).await.unwrap();
        let body: Value = serde_json::from_slice(&bytes).unwrap();
        assert_eq!(body["success"], true);
        assert_eq!(body["final_state"]["system"], "shutdown");
        assert_eq!(body["evidence"]["risk_level"], "L0");

        let illegal = json!({"scenario": "nominal_boot", "target_environment": "physical"});
        let response = router().oneshot(Request::builder()
            .method("POST").uri("/v1/simulations")
            .header("content-type", "application/json")
            .body(Body::from(illegal.to_string())).unwrap()).await.unwrap();
        assert!(response.status().is_client_error());
    }

    #[tokio::test]
    async fn rejects_invalid_tick_bounds_without_state_changes() {
        let req = json!({"scenario": "watchdog_timeout", "fault_tick": 1});
        let response = router().oneshot(Request::builder()
            .method("POST").uri("/v1/simulations")
            .header("content-type", "application/json")
            .body(Body::from(req.to_string())).unwrap()).await.unwrap();
        assert_eq!(response.status(), StatusCode::BAD_REQUEST);
    }

    #[tokio::test]
    async fn request_body_is_bounded() {
        let request = format!("{{\"scenario\":\"nominal_boot\",\"extra\":\"{}\"}}", "x".repeat(12_000));
        let response = router().oneshot(Request::builder()
            .method("POST").uri("/v1/simulations")
            .header("content-type", "application/json")
            .body(Body::from(request)).unwrap()).await.unwrap();
        assert_eq!(response.status(), StatusCode::PAYLOAD_TOO_LARGE);
    }
}
