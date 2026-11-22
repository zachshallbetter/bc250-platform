# Cloud-only build and tests for the BC-250 synthetic simulator.
# No proprietary boardview, firmware image, device driver, or hardware adapter.
FROM rust:1.88-bookworm AS builder
WORKDIR /workspace
COPY . .
RUN cargo test --workspace --all-targets
RUN cargo build --release --package bc250-cloud

FROM debian:bookworm-slim
RUN useradd --system --uid 10001 --create-home simulator
COPY --from=builder /workspace/target/release/bc250-cloud /usr/local/bin/bc250-cloud
USER simulator
ENV PORT=8080
EXPOSE 8080
CMD ["/usr/local/bin/bc250-cloud"]
