#![forbid(unsafe_code)]
//! BC-250-inspired discrete-event synthetic board model.
//! All state changes use invented virtual ticks and modeled component responses.
//! No real flash, bus, voltage, memory training, SMU, PSP, PCI or GPU is implemented.

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};

pub const MODEL_VERSION: &str = "synthetic-control-v0.3";
pub const GENCAD_SHA256: &str = "decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8";
pub const COMMUNITY_REVISION: &str = "f4815845a768ed259693cc75282d6dca4660ba78";

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Scenario {
    NominalBoot,
    PowerGoodTimeout,
    FanTachLoss,
    MemoryTrainingFailure,
    FlashIdentityConflict,
    WatchdogTimeout,
}

impl Scenario {
    pub const ALL: [Self; 6] = [
        Self::NominalBoot, Self::PowerGoodTimeout, Self::FanTachLoss,
        Self::MemoryTrainingFailure, Self::FlashIdentityConflict,
        Self::WatchdogTimeout,
    ];
    pub fn default_fault_tick(self) -> u8 {
        match self {
            Self::PowerGoodTimeout => 2,
            Self::FanTachLoss => 6,
            Self::WatchdogTimeout => 7,
            _ => 8,
        }
    }
    pub fn expected(self) -> &'static [&'static str] {
        match self {
            Self::NominalBoot => &["ready", "power_good", "fan_ok", "memory_trained"],
            Self::PowerGoodTimeout | Self::FanTachLoss | Self::WatchdogTimeout =>
                &["fault_detected", "safe_shutdown"],
            Self::MemoryTrainingFailure => &["fault_detected", "boot_blocked"],
            Self::FlashIdentityConflict => &["review_required", "variants_preserved"],
        }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum VariantProfile {
    #[default]
    Gencad,
    Community,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct SimulationRequest {
    pub scenario: Scenario,
    #[serde(default)]
    pub variant_profile: VariantProfile,
    #[serde(default)]
    pub max_ticks: Option<u8>,
    #[serde(default)]
    pub fault_tick: Option<u8>,
}

impl SimulationRequest {
    pub fn validate(&self) -> Result<(u8, u8), String> {
        let max = self.max_ticks.unwrap_or(12);
        let fault = self.fault_tick.unwrap_or(self.scenario.default_fault_tick());
        if !(1..=32).contains(&max) {
            return Err("max_ticks must be between 1 and 32 virtual ticks".into());
        }
        if !(1..=32).contains(&fault) {
            return Err("fault_tick must be between 1 and 32 virtual ticks".into());
        }
        if self.scenario == Scenario::FanTachLoss && fault < 3 {
            return Err("fan tach loss is only modeled after virtual tick 2".into());
        }
        if self.scenario == Scenario::WatchdogTimeout && fault < 5 {
            return Err("watchdog timeout is only modeled after virtual tick 4".into());
        }
        if self.scenario == Scenario::PowerGoodTimeout && fault < 2 {
            return Err("power-good timeout is only modeled after virtual tick 1".into());
        }
        if matches!(self.scenario, Scenario::MemoryTrainingFailure | Scenario::FlashIdentityConflict)
            && self.fault_tick.is_some()
        {
            return Err("this scenario uses a fixed startup-stage fault; fault_tick is unsupported".into());
        }
        Ok((max, fault))
    }
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct Evidence {
    pub origin: &'static str,
    pub verification: &'static str,
    pub availability: &'static str,
    pub risk_level: &'static str,
}

impl Evidence {
    fn synthetic() -> Self {
        Self {
            origin: "synthetic_model",
            verification: "unverified",
            availability: "not_assessed",
            risk_level: "L0",
        }
    }
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct SourceReference {
    pub gencad_sha256: &'static str,
    pub community_revision: &'static str,
    pub physical_revision_verified: bool,
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct ComponentClaim {
    pub designator: &'static str,
    pub role: &'static str,
    pub gencad_part: &'static str,
    pub community_part: Option<&'static str>,
    pub physical_identity_verified: bool,
}

pub fn component_catalog() -> Vec<ComponentClaim> {
    vec![
        ComponentClaim { designator: "U25", role: "AMD APU/graphics", gencad_part: "AMD Robin", community_part: None, physical_identity_verified: false },
        ComponentClaim { designator: "BIOS_A1", role: "BIOS SPI flash", gencad_part: "Macronix MX25L12872FM2I-10G", community_part: Some("Winbond 25Q168JVSQ (literal community string; possible typo)"), physical_identity_verified: false },
        ComponentClaim { designator: "SIO1_R", role: "SIO program flash", gencad_part: "Macronix MX25V4035FM2I", community_part: Some("Macronix MX25L4006E"), physical_identity_verified: false },
        ComponentClaim { designator: "UIO1", role: "fan/watchdog Super I/O", gencad_part: "Nuvoton NCT6686D(B)", community_part: None, physical_identity_verified: false },
        ComponentClaim { designator: "PUA1", role: "CORE/GFX VR controller", gencad_part: "Renesas ISL69247IRAZ-T-C51", community_part: None, physical_identity_verified: false },
        ComponentClaim { designator: "PUIO1", role: "MEMIO-labeled regulator", gencad_part: "Renesas ISL95712HRZ-T", community_part: Some("ISL95712 described as core supply PMIC"), physical_identity_verified: false },
        ComponentClaim { designator: "PUA11/12/21/22/23/24", role: "six power stages", gencad_part: "Renesas ISL99360FRZ-T", community_part: None, physical_identity_verified: false },
        ComponentClaim { designator: "U27/29/31/33/37/39/41/43", role: "eight GDDR6 packages", gencad_part: "Micron MT61K512M32KPA-14:C", community_part: None, physical_identity_verified: false },
        ComponentClaim { designator: "SU1", role: "platform I/O FCH", gencad_part: "AMD Bolton-D2H", community_part: None, physical_identity_verified: false },
        ComponentClaim { designator: "U30", role: "PCIe ethernet", gencad_part: "Realtek RTL8111H", community_part: None, physical_identity_verified: false },
        ComponentClaim { designator: "M2U2", role: "PCIe/signal mux", gencad_part: "NXP CBTL04083B", community_part: None, physical_identity_verified: false },
    ]
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct Event {
    pub tick: u8,
    pub component: &'static str,
    pub event: &'static str,
    pub detail: &'static str,
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct FinalState {
    pub system: &'static str,
    pub rails: &'static str,
    pub firmware: &'static str,
    pub fan: &'static str,
    pub memory: &'static str,
    pub apu: &'static str,
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct SimulationReport {
    pub schema_version: &'static str,
    pub model_version: &'static str,
    pub mode: &'static str,
    pub evidence: Evidence,
    pub source_reference: SourceReference,
    pub request: SimulationRequest,
    pub selected_flash_claims: BTreeMap<&'static str, &'static str>,
    pub virtual_ticks_executed: u8,
    pub events: Vec<Event>,
    pub final_state: FinalState,
    pub expected_assertions: Vec<&'static str>,
    pub observed_assertions: Vec<&'static str>,
    pub missing_assertions: Vec<&'static str>,
    pub success: bool,
    pub trace_sha256: String,
    pub limitations: [&'static str; 3],
}

fn event(events: &mut Vec<Event>, tick: u8, component: &'static str, name: &'static str, detail: &'static str) {
    events.push(Event { tick, component, event: name, detail });
}

pub fn simulate(request: SimulationRequest) -> Result<SimulationReport, String> {
    let (max_ticks, fault_tick) = request.validate()?;
    let mut state = FinalState {
        system: "starting", rails: "off", firmware: "unknown",
        fan: "unknown", memory: "unknown", apu: "unknown",
    };
    let mut events = Vec::new();
    let mut observed = BTreeSet::new();
    let mut ticks_executed = 0;
    let fault = request.scenario;

    for tick in 0..max_ticks {
        ticks_executed = tick + 1;
        match tick {
            0 => {
                state.rails = "starting";
                event(&mut events, tick, "PSU", "power_requested", "synthetic +12VA request; no voltage or current modeled");
            }
            1 => {
                if fault != Scenario::PowerGoodTimeout {
                    state.rails = "power_good";
                    observed.insert("power_good");
                    event(&mut events, tick, "PUA1", "core_gfx_pgood", "modeled ISL69247 CORE/GFX ready");
                    event(&mut events, tick, "PUIO1", "memio_pgood", "modeled ISL95712 MEMIO ready");
                } else {
                    state.rails = "waiting_power_good";
                    event(&mut events, tick, "PUA1", "power_good_pending", "synthetic timeout fault holds PGOOD low");
                }
            }
            2 if state.rails == "power_good" => {
                if fault == Scenario::FlashIdentityConflict {
                    state.firmware = "unverified_variant";
                    state.system = "review_required";
                    observed.insert("review_required");
                    observed.insert("variants_preserved");
                    event(&mut events, tick, "BIOS_A1", "identity_conflict", "GenCAD and community BIOS SPI flash part claims differ; no chip is inspected");
                    event(&mut events, tick, "SIO1_R", "identity_conflict", "GenCAD and community Super I/O SPI flash part claims differ");
                } else {
                    state.firmware = "synthetic_ready";
                    event(&mut events, tick, "BIOS_A1", "firmware_fixture_ready", "original fictional placeholder; no BIOS code executed");
                    event(&mut events, tick, "SIO1_R", "sio_fixture_ready", "original fictional placeholder; no SIO code executed");
                }
            }
            3 if state.firmware == "synthetic_ready" => {
                state.fan = "tach_modeled";
                observed.insert("fan_ok");
                event(&mut events, tick, "UIO1", "tach_modeled", "synthetic NCT6686D fan response; no RPM or PWM calibrated");
            }
            4 if state.fan == "tach_modeled" => {
                if fault == Scenario::MemoryTrainingFailure {
                    state.memory = "training_failed";
                    state.system = "review_required";
                    observed.insert("fault_detected");
                    observed.insert("boot_blocked");
                    event(&mut events, tick, "GDDR6", "training_failed", "invented failure; no real GDDR6 timing or memory contents");
                } else {
                    state.memory = "trained";
                    observed.insert("memory_trained");
                    event(&mut events, tick, "GDDR6", "training_fixture_completed", "eight claimed packages; model does not emulate DRAM");
                }
            }
            5 if state.memory == "trained" => {
                state.apu = "enumerated";
                state.system = "ready";
                observed.insert("ready");
                event(&mut events, tick, "U25", "apu_ready", "synthetic Robin APU ready; no CPU, GPU, PSP or SMU emulated");
                event(&mut events, tick, "SU1", "io_fixture_enumerated", "synthetic FCH/PCI enumeration only");
            }
            _ => {}
        }

        if fault == Scenario::PowerGoodTimeout && tick == fault_tick {
            observed.insert("fault_detected");
            observed.insert("safe_shutdown");
            state.rails = "off";
            state.system = "shutdown";
            state.apu = "stopped";
            event(&mut events, tick, "PUA1", "power_good_timeout", "virtual-tick fault; not a hardware time limit");
            event(&mut events, tick, "UIO1", "shutdown_modeled", "model-only shutdown event; no physical control");
        } else if fault == Scenario::FanTachLoss && tick == fault_tick {
            observed.insert("fault_detected");
            observed.insert("safe_shutdown");
            observed.remove("fan_ok");
            state.fan = "tach_missing";
            state.system = "shutdown";
            state.apu = "stopped";
            event(&mut events, tick, "UIO1", "tach_missing", "synthetic fan tach drop");
            event(&mut events, tick, "UIO1", "shutdown_modeled", "model-only shutdown event; no physical control");
        } else if fault == Scenario::WatchdogTimeout && tick == fault_tick {
            observed.insert("fault_detected");
            observed.insert("safe_shutdown");
            state.system = "shutdown";
            state.apu = "stopped";
            event(&mut events, tick, "UIO1", "watchdog_timeout", "invented watchdog event");
            event(&mut events, tick, "UIO1", "shutdown_modeled", "model-only shutdown event; no physical control");
        }

        if matches!(state.system, "review_required" | "shutdown") ||
            (fault == Scenario::NominalBoot && state.system == "ready") {
            break;
        }
    }
    if state.system == "starting" || (state.system == "ready" && fault != Scenario::NominalBoot) {
        // A fault may still be scheduled beyond the simulated tick budget.
        if fault != Scenario::NominalBoot {
            state.system = "incomplete";
        }
    }
    if state.system == "starting" {
        state.system = "incomplete";
    }

    let expected = request.scenario.expected().to_vec();
    let missing = expected.iter().copied().filter(|name| !observed.contains(name)).collect::<Vec<_>>();
    let observed_assertions = observed.into_iter().collect::<Vec<_>>();
    let trace_bytes = serde_json::to_vec(&events).map_err(|err| err.to_string())?;
    let trace_sha256 = format!("{:x}", Sha256::digest(&trace_bytes));
    let selected_flash_claims = match request.variant_profile {
        VariantProfile::Gencad => BTreeMap::from([
            ("BIOS_A1", "Macronix MX25L12872FM2I-10G (source claim)"),
            ("SIO1_R", "Macronix MX25V4035FM2I (source claim)"),
        ]),
        VariantProfile::Community => BTreeMap::from([
            ("BIOS_A1", "Winbond 25Q168JVSQ (literal community claim; unverified)"),
            ("SIO1_R", "Macronix MX25L4006E (source claim)"),
        ]),
    };
    Ok(SimulationReport {
        schema_version: "0.1",
        model_version: MODEL_VERSION,
        mode: "simulation",
        evidence: Evidence::synthetic(),
        source_reference: SourceReference {
            gencad_sha256: GENCAD_SHA256,
            community_revision: COMMUNITY_REVISION,
            physical_revision_verified: false,
        },
        request,
        selected_flash_claims,
        virtual_ticks_executed: ticks_executed,
        events,
        final_state: state,
        expected_assertions: expected,
        observed_assertions,
        missing_assertions: missing.clone(),
        success: missing.is_empty(),
        trace_sha256,
        limitations: [
            "Invented virtual ticks and modeled responses; no real BC-250 was connected.",
            "No CPU/GPU execution, BIOS boot, DRAM training, electrical rails or firmware is emulated.",
            "Source-level part claims do not verify installed silicon, electrical safety or firmware compatibility.",
        ],
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn request(scenario: Scenario) -> SimulationRequest {
        SimulationRequest { scenario, variant_profile: VariantProfile::Gencad, max_ticks: None, fault_tick: None }
    }

    #[test]
    fn nominal_models_all_stages_without_hardware() {
        let report = simulate(request(Scenario::NominalBoot)).unwrap();
        assert!(report.success);
        assert_eq!(report.final_state.system, "ready");
        assert!(report.events.iter().any(|e| e.component == "GDDR6"));
        assert!(report.events.iter().any(|e| e.component == "U25"));
        assert_eq!(report.evidence.origin, "synthetic_model");
        assert!(!report.source_reference.physical_revision_verified);
    }

    #[test]
    fn injected_faults_produce_distinct_failures() {
        for scenario in [Scenario::PowerGoodTimeout, Scenario::FanTachLoss, Scenario::WatchdogTimeout] {
            let report = simulate(request(scenario)).unwrap();
            assert!(report.success);
            assert_eq!(report.final_state.system, "shutdown");
            assert!(report.observed_assertions.contains(&"safe_shutdown"));
        }
        let mem = simulate(request(Scenario::MemoryTrainingFailure)).unwrap();
        assert!(mem.success);
        assert_eq!(mem.final_state.memory, "training_failed");
        assert_ne!(mem.final_state.system, "ready");
    }

    #[test]
    fn source_conflict_keeps_both_variants_and_blocks_boot() {
        let mut req = request(Scenario::FlashIdentityConflict);
        req.variant_profile = VariantProfile::Community;
        let result = simulate(req).unwrap();
        assert!(result.success);
        assert_eq!(result.final_state.system, "review_required");
        assert_eq!(result.selected_flash_claims["SIO1_R"], "Macronix MX25L4006E (source claim)");
        assert!(component_catalog().iter().any(|c| c.designator == "BIOS_A1" && c.community_part.is_some()));
    }

    #[test]
    fn virtual_timeout_is_a_falsifiable_negative_result() {
        let mut req = request(Scenario::FanTachLoss);
        req.max_ticks = Some(4);
        let report = simulate(req).unwrap();
        assert!(!report.success);
        assert!(report.missing_assertions.contains(&"fault_detected"));
        assert_ne!(report.final_state.system, "shutdown");
    }

    #[test]
    fn repeated_runs_have_identical_events_and_hashes() {
        let input = request(Scenario::NominalBoot);
        let a = simulate(input.clone()).unwrap();
        let b = simulate(input).unwrap();
        assert_eq!(a, b);
        assert_eq!(a.trace_sha256.len(), 64);
    }

    #[test]
    fn rejects_invalid_faults_and_oversized_requests() {
        let mut r = request(Scenario::WatchdogTimeout);
        r.fault_tick = Some(1);
        assert!(simulate(r).is_err());
        let mut r = request(Scenario::NominalBoot);
        r.max_ticks = Some(0);
        assert!(simulate(r).is_err());
        let mut r = request(Scenario::FlashIdentityConflict);
        r.fault_tick = Some(5);
        assert!(simulate(r).is_err());
    }
}
