# Deployment Notes

## Argon2id

Initial parameters: `time_cost=3`, `memory_cost=65536 KiB`, `parallelism=2`.
Run `cd backend && uv run python -m scripts.bench_hash` to measure the local hash time.
The local result is not representative of Render's free instance; benchmark and tune these
parameters on Render during T5.4 before finalizing deployment guidance.