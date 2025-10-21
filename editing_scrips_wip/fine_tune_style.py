"""
fine_tune_style.py
--------------------------------
Automates uploading your dataset and starting a fine-tuning job
for style imitation using gpt-4o-mini-2024-07-18.

Now includes a live progress bar with ETA and stage tracking.

Usage:
    1. Place your OpenAI API key in a file named 'openai_key.txt'.
    2. Ensure 'train.jsonl' (and optionally 'val.jsonl') are in the same folder.
    3. Run:  python fine_tune_style.py

Requires:
    pip install openai tqdm
"""

import time
import datetime
from openai import OpenAI
from tqdm import tqdm

# ---------------- CONFIG ----------------
TRAIN_FILE = "train.jsonl"
VAL_FILE   = "val.jsonl"         # optional but recommended
MODEL_NAME = "gpt-4o-mini-2024-07-18"
SUFFIX     = "my-style"
KEY_FILE   = "openai_key.txt"
REFRESH_INTERVAL = 10            # seconds between progress updates
# ----------------------------------------

def load_api_key(path: str) -> str:
    try:
        key = open(path, "r", encoding="utf-8").read().strip()
        if not key:
            raise ValueError("API key file is empty.")
        return key
    except FileNotFoundError:
        raise FileNotFoundError(f"❌ Could not find {path}. Please create it and paste your OpenAI API key inside.")

def human_time(unix_timestamp):
    """Convert a UNIX timestamp to human-readable UTC and local time."""
    if not unix_timestamp:
        return "unknown"
    utc_time = datetime.datetime.utcfromtimestamp(unix_timestamp)
    local_time = datetime.datetime.fromtimestamp(unix_timestamp)
    return f"{utc_time.strftime('%Y-%m-%d %H:%M:%S')} UTC / {local_time.strftime('%I:%M:%S %p %Z')} local"

def main():
    api_key = load_api_key(KEY_FILE)
    client = OpenAI(api_key=api_key)

    print("📤 Uploading training file...")
    train_upload = client.files.create(file=open(TRAIN_FILE, "rb"), purpose="fine-tune")
    print(f"✅ Training file uploaded: {train_upload.id}")

    val_upload = None
    try:
        print("📤 Uploading validation file...")
        val_upload = client.files.create(file=open(VAL_FILE, "rb"), purpose="fine-tune")
        print(f"✅ Validation file uploaded: {val_upload.id}")
    except FileNotFoundError:
        print("⚠️  No validation file found, continuing without it.")

    print("🚀 Creating fine-tuning job...")
    job = client.fine_tuning.jobs.create(
        training_file=train_upload.id,
        validation_file=(val_upload.id if val_upload else None),
        model=MODEL_NAME,
        suffix=SUFFIX
    )

    job_id = job.id
    print(f"✅ Fine-tuning job started: {job_id}\n")

    # Initial retrieve
    job_status = client.fine_tuning.jobs.retrieve(job_id)
    est_finish = getattr(job_status, "estimated_finish", None)
    start_time = datetime.datetime.now()

    if est_finish:
        finish_time = datetime.datetime.utcfromtimestamp(est_finish)
        total_estimated_seconds = (finish_time - datetime.datetime.utcnow()).total_seconds()
    else:
        total_estimated_seconds = None

    print(f"🕒 Estimated finish: {human_time(est_finish)}\n")

    # Setup progress bar
    pbar = tqdm(total=100, desc="Fine-tuning progress", bar_format="{l_bar}{bar}| {n_fmt}% [{elapsed}<{remaining}]")

    # Track start
    while True:
        job_status = client.fine_tuning.jobs.retrieve(job_id)
        status = job_status.status
        stage = getattr(job_status, "training_step", None)

        # compute percent progress
        if total_estimated_seconds:
            elapsed = (datetime.datetime.utcnow() - start_time).total_seconds()
            progress = min(100, (elapsed / total_estimated_seconds) * 100)
        else:
            progress = 0

        # update progress bar
        pbar.n = int(progress)
        pbar.refresh()

        if status == "succeeded":
            pbar.n = 100
            pbar.refresh()
            print("\n🎉 Fine-tuning completed successfully!")
            new_model = job_status.fine_tuned_model
            print(f"🆕 New model ID: {new_model}")
            trained_tokens = getattr(job_status, "trained_tokens", None)
            if trained_tokens:
                cost = trained_tokens / 1_000_000 * 3
                print(f"💰 Training consumed {trained_tokens:,} tokens (~${cost:.2f})")
            print(f"✅ Use this model in your pipeline:\n    model=\"{new_model}\"")
            break

        elif status in ["failed", "cancelled"]:
            print(f"\n❌ Fine-tuning job ended with status: {status}")
            break

        else:
            tqdm.write(f"⏳ Status: {status} | Stage: {stage or 'training'} | ETA: {human_time(est_finish)}")
            time.sleep(REFRESH_INTERVAL)

    pbar.close()

if __name__ == "__main__":
    main()
