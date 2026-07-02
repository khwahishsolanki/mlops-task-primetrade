# T0 - Minimal MLOps Batch Job

A small, reproducible batch job that reads OHLCV data, computes a rolling
mean on `close`, derives a binary trading signal, and writes structured
metrics + logs. Built for Task 0 (Primetrade.ai — MetaStackerBandit).

## What it does

1. Loads and validates `config.yaml` (`seed`, `window`, `version`).
2. Sets `numpy.random.seed(seed)` for reproducibility.
3. Loads and validates `data.csv` (must be readable, non-empty, and contain a `close` column).
4. Computes a rolling mean of `close` over `window` rows.
5. Generates a binary signal per row: `1` if `close > rolling_mean`, else `0`.
   - The first `window - 1` rows have no valid rolling mean (insufficient
     history). Those rows are kept in the dataframe but excluded from the
     signal and from the `signal_rate` metric, so results stay deterministic
     and undefined values never leak into the summary stat.
6. Writes `metrics.json` (success or error schema) and a detailed `run.log`.
7. Prints the final metrics JSON to stdout and exits `0` on success, non-zero on failure.

## Files

```
run.py            # main script
config.yaml        # seed / window / version config
data.csv           # 10,000-row synthetic OHLCV dataset
requirements.txt   # numpy, pandas, PyYAML
Dockerfile          # python:3.9-slim based image
README.md
metrics.json        # sample output from a successful run
run.log             # sample log from a successful run
```

## Local run

```bash
pip install -r requirements.txt

python run.py --input data.csv --config config.yaml --output metrics.json --log-file run.log
```

No paths are hard-coded inside `run.py` — input, config, output, and
log-file paths are all supplied via CLI flags.

### Example `metrics.json` (success)

```json
{
  "version": "v1",
  "rows_processed": 10000,
  "metric": "signal_rate",
  "value": 0.4991,
  "latency_ms": 14,
  "seed": 42,
  "status": "success"
}
```

### Example `metrics.json` (error)

```json
{
  "version": "v1",
  "status": "error",
  "error_message": "Missing required column 'close' in input data"
}
```

`metrics.json` is always written, in both the success and error cases.

## Docker

Build:

```bash
docker build -t mlops-task .
```

Run:

```bash
docker run --rm mlops-task
```

The image bundles `data.csv` and `config.yaml`, runs the exact CLI command
internally, writes `metrics.json` and `run.log` inside the container, and
prints the final metrics JSON to stdout. Exit code is `0` on success and
non-zero on any validation/processing error.

## Determinism

The seed from `config.yaml` is applied via `numpy.random.seed(seed)` before
any computation. Since the rolling mean / signal logic is purely
deterministic given fixed input data (no randomness is actually used in the
calculation itself, but the seed is set as required for reproducibility of
any stochastic step), repeated runs on the same `data.csv` and
`config.yaml` produce byte-identical `metrics.json` output — verified by
running the job 3x and diffing the outputs.

## Error handling covered

- Missing input file
- Empty input file
- Invalid CSV format
- Missing `close` column
- Invalid/incomplete config structure (missing `seed`, `window`, or `version`, or wrong types)

In every failure case, a `status: "error"` metrics.json is written with a
descriptive `error_message`, the error is logged, and the process exits
with a non-zero code.
