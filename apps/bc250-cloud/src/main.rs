#![forbid(unsafe_code)]
//! Synthetic-only HTTP service. No hardware access or privileged worker is linked.

use std::{env, net::SocketAddr};
use tokio::net::TcpListener;

#[tokio::main]
async fn main() {
    let port = env::var("PORT")
        .ok()
        .and_then(|v| v.parse::<u16>().ok())
        .unwrap_or(8080);
    let bind = SocketAddr::from(([0, 0, 0, 0], port));
    let listener = TcpListener::bind(bind)
        .await
        .unwrap_or_else(|err| panic!("failed to bind {bind}: {err}"));
    println!("BC250 cloud simulator listening on {bind}; MODEL_ONLY, L0, no hardware adapters");
    axum::serve(listener, bc250_cloud::router())
        .await
        .expect("simulator HTTP service failed");
}
