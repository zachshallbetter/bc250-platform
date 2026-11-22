#![forbid(unsafe_code)]
//! A deliberately unprivileged prototype. This CLI cannot connect to BC-250 hardware.

use std::env;
use std::process::ExitCode;

use bc250_core::{SceneState, SemanticAction};
use bc250_sim::{run, Fault};

fn usage() {
    eprintln!("usage: bc250ctl simulate <nominal_boot|fan_tach_loss|power_good_timeout> [fault_tick] [virtual_ticks]");
    eprintln!("   or: bc250ctl scene-replay");
}

fn main() -> ExitCode {
    let args: Vec<String> = env::args().collect();
    match args.get(1).map(String::as_str) {
        Some("simulate") => {
            let fault = match args.get(2).and_then(|s| Fault::parse(s)) {
                Some(value) => value,
                None => {
                    usage();
                    return ExitCode::from(2);
                }
            };
            let parse_number = |position: usize, default: u32| -> Option<u32> {
                match args.get(position) {
                    None => Some(default),
                    Some(value) => value.parse().ok(),
                }
            };
            let (Some(fault_tick), Some(virtual_ticks)) =
                (parse_number(3, 2), parse_number(4, 30))
            else {
                usage();
                return ExitCode::from(2);
            };
            if fault_tick == 0 || fault_tick > 120 || virtual_ticks == 0 || virtual_ticks > 120 {
                usage();
                return ExitCode::from(2);
            }
            let result = run(fault, fault_tick, virtual_ticks);
            println!("MODEL_ONLY synthetic_model unverified L0");
            for event in result.events {
                println!("tick={} {} {}", event.tick, event.subsystem, event.event);
            }
            println!("No physical hardware was accessed.");
            ExitCode::SUCCESS
        }
        Some("scene-replay") => {
            let actions = [
                SemanticAction::NavigateRight,
                SemanticAction::Confirm,
                SemanticAction::Back,
                SemanticAction::NavigateLeft,
            ];
            println!("MODEL_ONLY scene action replay");
            for event in SceneState::replay(&actions) {
                println!(
                    "seq={} component={} action={:?} selected={:?} opened={:?}",
                    event.sequence, event.focus_id, event.action, event.selected, event.opened
                );
            }
            ExitCode::SUCCESS
        }
        _ => {
            usage();
            ExitCode::from(2)
        }
    }
}
