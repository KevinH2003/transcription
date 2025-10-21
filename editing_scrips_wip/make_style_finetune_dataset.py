"""
make_style_finetune_dataset.py
--------------------------------
Builds a fine-tuning dataset for style imitation using GPT-4o-mini-2024-07-18.

Usage:
    1. Place your edited novel text in the same folder as 'my_novel.txt'.
       Ensure paragraphs are separated by blank lines.
    2. Run:  python make_style_finetune_dataset.py
    3. Inspect 'train.jsonl' and 'val.jsonl'.
    4. Upload with:
         openai api files.create -f train.jsonl -p fine-tune
         openai api fine_tuning.jobs.create -t file-XXXX -m gpt-4o-mini-2024-07-18
"""

import json
import textwrap
import random
from pathlib import Path
import tiktoken

# ---------------- CONFIG ----------------
INPUT_FILE   = "SBA.txt"
TRAIN_FILE   = "train.jsonl"
VAL_FILE     = "val.jsonl"
TARGET_WORDS_PER_CHUNK = 1000      # aim for ~1k words per example
VAL_RATIO       = 0.1              # 10% of data held for validation
MODEL_FOR_COUNT = "gpt-4o-mini-2024-07-18"  # tokenizer + fine-tune model ID
RANDOM_SEED     = 42               # reproducible random split
# ----------------------------------------

def split_into_paragraph_chunks(text: str, target_words: int):
    """Group paragraphs into chunks of roughly target_words."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks = []
    current = []
    word_count = 0

    for para in paragraphs:
        words = para.split()
        if word_count + len(words) > target_words and current:
            chunks.append("\n\n".join(current).strip())
            current = [para]
            word_count = len(words)
        else:
            current.append(para)
            word_count += len(words)

    if current:
        chunks.append("\n\n".join(current).strip())

    return chunks

def estimate_tokens(chunks, model_name):
    enc = tiktoken.encoding_for_model(model_name)
    return sum(len(enc.encode(chunk)) for chunk in chunks)

def write_jsonl(chunks, filename):
    with open(filename, "w", encoding="utf-8") as f:
        for chunk in chunks:
            example = {
                "messages": [
                    {"role": "system",
                     "content": "You are an author writing in your distinctive literary style."},
                    {"role": "user",
                     "content": "Continue writing in your usual voice:"},
                    {"role": "assistant",
                     "content": textwrap.dedent(chunk).strip()}
                ]
            }
            json.dump(example, f, ensure_ascii=False)
            f.write("\n")

def main():
    text = Path(INPUT_FILE).read_text(encoding="utf-8").strip()
    chunks = split_into_paragraph_chunks(text, TARGET_WORDS_PER_CHUNK)
    n_total = len(chunks)
    n_val = max(1, int(n_total * VAL_RATIO))

    random.seed(RANDOM_SEED)
    random.shuffle(chunks)

    val_chunks = chunks[:n_val]
    train_chunks = chunks[n_val:]

    write_jsonl(train_chunks, TRAIN_FILE)
    write_jsonl(val_chunks, VAL_FILE)

    total_tokens = estimate_tokens(chunks, MODEL_FOR_COUNT)
    est_cost = total_tokens / 1_000_000
    print(f"✅ Created {TRAIN_FILE} ({len(train_chunks)} examples)")
    print(f"✅ Created {VAL_FILE} ({len(val_chunks)} examples)")
    print(f"Approx. {total_tokens:,} tokens total "
          f"(~${est_cost:.2f} training cost per epoc)")
    print("Inspect JSONL files before uploading to OpenAI for fine-tuning.")

if __name__ == "__main__":
    main()
