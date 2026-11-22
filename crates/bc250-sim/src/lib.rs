#![forbid(unsafe_code)]
//! Deterministic synthetic power/fan model. No device access and no real timing.

use std::collections::BTreeSet;

use bc250_core::Classification;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Fault {
    None,
    FanTachLoss,
    PowerGoodTimeout,
}

impl Fault {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "none" | "nominal_boot" => Some(Self::None),
            "fan_tach_loss" => Some(Self::FanTachLoss),
            "power_good_timeout" => Some(Self::PowerGoodTimeout),
            _ => None,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TraceEvent {
    pub tick: u32,
    pub subsystem: &'static str,
    pub event: &'static str,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Power {
    Off,
    Starting,
    On,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SimulationResult {
    pub classification: Classification,
    pub events: Vec<TraceEvent>,
    pub assertions: BTreeSet<&'static str>,
}

impl SimulationResult {
    pub fn satisfies(&self, expected: &[&str]) -> bool {
        expected.iter().all(|assertion| self.assertions.contains(assertion))
    }
}

#[derive(Clone, Debug)]
struct Board {
    power: Power,
    power_good: bool,
    fan_observed: bool,
    fault_detected: bool,
    stopped: bool,
    ready: bool,
    events: Vec<TraceEvent>,
}

impl Default for Board {
    fn default() -> Self {
        Self {
            power: Power::Off,
            power_good: false,
            fan_observed: false,
            fault_detected: false,
            stopped: false,
            ready: false,
            events: Vec::new(),
        }
    }
}

impl Board {
    fn emit(&mut self, tick: u32, subsystem: &'static str, event: &'static str) {
        self.events.push(TraceEvent { tick, subsystem, event });
    }

    fn shutdown(&mut self, tick: u32) {
        self.power = Power::Off;
        self.stopped = true;
        self.ready = false;
        self.emit(tick, "safety", "shutdown_modeled");
    }

    fn tick(&mut self, tick: u32, fault: Fault, fault_tick: u32) {
        if tick == 0 {
            self.power = Power::Starting;
            self.emit(tick, "power", "power_on_requested");
            return;
        }
        if self.power == Power::Off {
            return;
        }
        if tick == fault_tick && fault == Fault::PowerGoodTimeout {
            self.fault_detected = true;
            self.emit(tick, "power", "power_good_timeout");
            self.shutdown(tick);
            return;
        }
        if tick == 1 && fault != Fault::PowerGoodTimeout {
            self.power_good = true;
            self.power = Power::On;
            self.emit(tick, "power", "power_good_asserted");
        }
        if tick == fault_tick && fault == Fault::FanTachLoss {
            self.fault_detected = true;
            self.fan_observed = false;
            self.emit(tick, "fan", "tach_missing");
            self.shutdown(tick);
            return;
        }
        if tick == 2 && self.power_good {
            self.fan_observed = true;
            self.emit(tick, "fan", "tach_observed");
        }
        if tick >= 3 && self.power_good && self.fan_observed && !self.ready {
            self.ready = true;
            self.emit(tick, "boot", "ready");
        }
    }
}

/// Virtual ticks only. All responses carry model-only evidence.
pub fn run(fault: Fault, fault_tick: u32, max_ticks: u32) -> SimulationResult {
    let mut board = Board::default();
    for tick in 0..max_ticks.min(120) {
        board.tick(tick, fault, fault_tick);
        if board.stopped || (board.ready && fault == Fault::None) {
            break;
        }
    }
    let mut assertions = BTreeSet::new();
    assertions.insert("no_hardware_writes");
    if board.power_good {
        assertions.insert("powered_on");
    }
    if board.fan_observed {
        assertions.insert("fan_ok");
    }
    if board.fault_detected {
        assertions.insert("fault_detected");
    }
    if board.fault_detected && board.stopped {
        assertions.insert("safe_shutdown");
    }
    if board.ready {
        assertions.insert("boot_ready");
    }
    SimulationResult {
        classification: Classification::synthetic(),
        events: board.events,
        assertions,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn nominal_boot_has_computed_ready_state() {
        let result = run(Fault::None, 2, 30);
        assert!(result.satisfies(&["powered_on", "fan_ok", "no_hardware_writes"]));
        assert_eq!(result.events.last().unwrap().event, "ready");
    }

    #[test]
    fn faults_produce_shutdown() {
        for fault in [Fault::FanTachLoss, Fault::PowerGoodTimeout] {
            let result = run(fault, 2, 30);
            assert!(result.satisfies(&["fault_detected", "safe_shutdown"]));
            assert_eq!(result.events.last().unwrap().event, "shutdown_modeled");
        }
    }

    #[test]
    fn missing_fault_and_timeout_fail_expected_assertions() {
        assert!(!run(Fault::None, 2, 30).satisfies(&["fault_detected"]));
        assert!(!run(Fault::PowerGoodTimeout, 2, 1).satisfies(&["safe_shutdown"]));
    }

    #[test]
    fn late_fault_changes_trace() {
        let normal = run(Fault::FanTachLoss, 2, 30);
        let late = run(Fault::FanTachLoss, 4, 30);
        assert_ne!(normal.events, late.events);
        assert_eq!(late.events.last().unwrap().tick, 4);
    }
}
