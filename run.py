#!/usr/bin/env python3
"""
run.py - Minimal MLOps-style batch job.

Loads a YAML config, reads OHLCV data, computes a rolling mean on `close`,
derives a binary trading signal, and writes structured metrics + logs.

Usage:
    python run.py --input data.csv --config config.yaml --output metrics.json --log-file run.log
"""

import argparse
import json
import logging
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

REQUIRED_CONFIG_FIELDS = ["seed", "window", "version"]
REQUIRED_COLUMN = "close"


def parse_args():
    parser = argparse.ArgumentParser(description="Rolling-mean signal batch job")
    parser.add_argument("--input", required=True, help="Path to input CSV (OHLCV data)")
    parser.add_argument("--config", required=True, help="Path to YAML config file")
    parser.add_argument("--output", required=True, help="Path to write metrics JSON")
    parser.add_argument("--log-file", required=True, help="Path to write log file")
    return parser.parse_args()


def setup_logging(log_file: str) -> logging.Logger:
    logger = logging.getLogger("mlops_task")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    fmt = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )

    file_handler = logging.FileHandler(log_file, mode="w")
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(fmt)
    logger.addHandler(stream_handler)

    return logger


def write_metrics(output_path: str, payload: dict, logger: logging.Logger):
    with open(output_path, "w") as f:
        json.dump(payload, f, indent=2)
    logger.info(f"Metrics written to {output_path}")


def fail(output_path: str, version: str, message: str, logger: logging.Logger):
    """Write an error metrics.json, log the failure, and exit non-zero."""
    logger.error(f"Job failed: {message}")
    error_payload = {
        "version": version if version else "unknown",
        "status": "error",
        "error_message": message,
    }
    write_metrics(output_path, error_payload, logger)
    print(json.dumps(error_payload, indent=2))
    logger.info("Job end | status=error")
    sys.exit(1)


def load_config(config_path: str, logger: logging.Logger) -> dict:
    path = Path(config_path)
    if not path.exists():
        raise ValueError(f"Config file not found: {config_path}")

    try:
        with open(path, "r") as f:
            config = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise ValueError(f"Invalid YAML in config file: {e}")

    if not isinstance(config, dict):
        raise ValueError("Invalid config structure: expected a YAML mapping (key: value)")

    missing = [field for field in REQUIRED_CONFIG_FIELDS if field not in config]
    if missing:
        raise ValueError(f"Missing required config field(s): {', '.join(missing)}")

    if not isinstance(config["seed"], int):
        raise ValueError("Invalid config structure: 'seed' must be an integer")
    if not isinstance(config["window"], int) or config["window"] < 1:
        raise ValueError("Invalid config structure: 'window' must be a positive integer")
    if not isinstance(config["version"], str):
        raise ValueError("Invalid config structure: 'version' must be a string")

    logger.info(
        f"Config loaded + validated | seed={config['seed']} "
        f"window={config['window']} version={config['version']}"
    )
    return config


def load_dataset(input_path: str, logger: logging.Logger) -> pd.DataFrame:
    path = Path(input_path)
    if not path.exists():
        raise ValueError(f"Input file not found: {input_path}")

    if path.stat().st_size == 0:
        raise ValueError(f"Input file is empty: {input_path}")

    try:
        df = pd.read_csv(path)
    except pd.errors.EmptyDataError:
        raise ValueError(f"Input file is empty or has no parseable columns: {input_path}")
    except pd.errors.ParserError as e:
        raise ValueError(f"Invalid CSV format: {e}")

    if df.empty:
        raise ValueError(f"Input file contains no rows: {input_path}")

    if REQUIRED_COLUMN not in df.columns:
        raise ValueError(f"Missing required column '{REQUIRED_COLUMN}' in input data")

    logger.info(f"Rows loaded | rows={len(df)} columns={list(df.columns)}")
    return df


def compute_rolling_mean_and_signal(df: pd.DataFrame, window: int, logger: logging.Logger) -> pd.DataFrame:
    df = df.copy()
    df["rolling_mean"] = df[REQUIRED_COLUMN].rolling(window=window, min_periods=window).mean()
    logger.info(f"Rolling mean computed | window={window}")

    # First (window - 1) rows have NaN rolling_mean (insufficient history).
    # We keep them in the dataframe but exclude them from signal generation
    # and from the signal_rate metric, since no valid signal can be produced.
    df["signal"] = np.where(df["close"] > df["rolling_mean"], 1, 0)
    df.loc[df["rolling_mean"].isna(), "signal"] = np.nan
    logger.info("Signal generated | rule=close>rolling_mean -> 1 else 0 (NaN where rolling_mean undefined)")

    return df


def main():
    args = parse_args()
    logger = setup_logging(args.log_file)
    start_time = time.time()

    logger.info("Job start")
    logger.info(f"Args | input={args.input} config={args.config} output={args.output} log_file={args.log_file}")

    version = "v1"  # fallback if config fails to load before version is known

    try:
        config = load_config(args.config, logger)
        version = config["version"]

        np.random.seed(config["seed"])
        logger.info(f"Seed set | seed={config['seed']}")

        df = load_dataset(args.input, logger)
        df = compute_rolling_mean_and_signal(df, config["window"], logger)

        valid_signals = df["signal"].dropna()
        rows_processed = len(df)
        signal_rate = float(valid_signals.mean()) if len(valid_signals) > 0 else 0.0
        signal_rate = round(signal_rate, 4)

        latency_ms = int(round((time.time() - start_time) * 1000))

        logger.info(
            f"Metrics summary | rows_processed={rows_processed} "
            f"signal_rate={signal_rate} latency_ms={latency_ms}"
        )

        success_payload = {
            "version": version,
            "rows_processed": rows_processed,
            "metric": "signal_rate",
            "value": signal_rate,
            "latency_ms": latency_ms,
            "seed": config["seed"],
            "status": "success",
        }
        write_metrics(args.output, success_payload, logger)
        print(json.dumps(success_payload, indent=2))
        logger.info("Job end | status=success")
        sys.exit(0)

    except Exception as e:
        fail(args.output, version, str(e), logger)


if __name__ == "__main__":
    main()
