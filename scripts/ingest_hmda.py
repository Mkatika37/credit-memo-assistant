import pandas as pd
import sys
import os
from pathlib import Path

# Add project root to path so we can import app
sys.path.append(str(Path(__file__).resolve().parent.parent))
from app.models import LoanApplication

SAMPLE_SEED = 42

def parse_float(val) -> float | None:
    if pd.isna(val) or val == 'Exempt' or val == 'NA':
        return None
    try:
        s = str(val).replace('<', '').replace('>', '').replace('%', '')
        if '-' in s:
            parts = s.split('-')
            return (float(parts[0]) + float(parts[1])) / 2.0
        return float(s)
    except Exception:
        return None

def ingest_hmda(raw_path="data/hmda_raw.csv", sample_path="data/hmda_sample.csv", max_rows=3000):
    if not os.path.exists(raw_path):
        print(f"File {raw_path} does not exist. Please download it per HMDA_DATA.md.")
        return

    print(f"Reading {raw_path}...")
    df = pd.read_csv(raw_path, dtype=str)

    # Dev/test sample per HMDA_DATA.md: a few thousand rows, reproducible.
    if max_rows and len(df) > max_rows:
        df = df.sample(n=max_rows, random_state=SAMPLE_SEED).reset_index(drop=True)

    valid_count = 0
    skipped_count = 0

    applications = []

    for idx, row in df.iterrows():
        try:
            loan_amt = parse_float(row.get('loan_amount'))
            if loan_amt is None:
                skipped_count += 1
                continue
            
            prop_val = parse_float(row.get('property_value'))
            
            inc = parse_float(row.get('income'))
            if inc is not None:
                inc = inc * 1000.0  # HMDA income is in thousands
                
            rate = parse_float(row.get('interest_rate'))
            term = parse_float(row.get('loan_term'))
            dti = parse_float(row.get('debt_to_income_ratio'))
            action = str(row.get('action_taken')) if pd.notna(row.get('action_taken')) else None
            
            app = LoanApplication(
                application_id=f"VA-{valid_count:06d}",
                loan_amount=loan_amt,
                property_value=prop_val,
                income=inc,
                interest_rate=rate,
                loan_term=term,
                debt_to_income=dti,
                action_taken=action
            )
            applications.append(app.model_dump())
            valid_count += 1
        except Exception:
            skipped_count += 1
            
    print(f"Loaded {valid_count} valid applications.")
    print(f"Skipped {skipped_count} malformed rows.")
    
    if applications:
        out_df = pd.DataFrame(applications)
        out_df.to_csv(sample_path, index=False)
        print(f"Saved cleaned sample to {sample_path}")

if __name__ == "__main__":
    ingest_hmda()
