"""End-to-end run: synthetic data -> DuckDB raw layer -> dbt build (models + tests) -> A/B analysis.

Usage:  python run_pipeline.py
Outputs: data/raw_game_rounds.csv, igaming_analytics.duckdb, reports/results.md
"""
import os
import subprocess
import duckdb

from scripts.data_generator import generate_igaming_data
from scripts.ab_analysis import run_ab_cuped_analysis

ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(ROOT, "igaming_analytics.duckdb")
CSV_PATH = os.path.join(ROOT, "data", "raw_game_rounds.csv")
DBT_DIR = os.path.join(ROOT, "dbt_project")


def load_raw_layer():
    """dbt reads from a 'raw' schema. In production this is loaded by the event pipeline (Airflow/ELT)."""
    con = duckdb.connect(DB_PATH)
    con.execute("CREATE SCHEMA IF NOT EXISTS raw")
    con.execute(f"CREATE OR REPLACE TABLE raw.raw_game_rounds AS SELECT * FROM read_csv_auto('{CSV_PATH}')")
    n = con.execute("SELECT count(*) FROM raw.raw_game_rounds").fetchone()[0]
    con.close()
    return n


def main():
    env = dict(os.environ, IGAMING_DB=DB_PATH, DBT_PROFILES_DIR=DBT_DIR)

    print(">>> STEP 1: synthetic round-level data")
    generate_igaming_data(out_path=CSV_PATH)

    print("\n>>> STEP 2: load raw layer into DuckDB")
    print(f"raw rows loaded: {load_raw_layer():,}")

    print("\n>>> STEP 3: dbt build (staging + marts + data tests)")
    subprocess.run(["dbt", "build"], cwd=DBT_DIR, env=env, check=True)

    print("\n>>> STEP 4: A/B analysis (CUPED, permutation, power)")
    run_ab_cuped_analysis()
    print("\nDone. See reports/results.md")


if __name__ == "__main__":
    main()
