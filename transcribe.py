import os
import math
import argparse
import re
from pathlib import Path
from typing import List
from pydub import AudioSegment # type: ignore
from openai import OpenAI # type: ignore

TRANSCRIPTION_MODEL = "gpt-4o-transcribe"
FORMATTING_MODEL = "gpt-5-mini" # modern, fast, good for formatting

# ---------- IO helpers ----------

def load_text(path: Path) -> str:
    with path.open("r", encoding="utf-8") as f:
        return f.read().strip()

def get_unique_txt_name(basename: str) -> Path:
    """
    If basename exists, produce basename (1).txt, (2).txt, etc.
    """
    base = Path(basename)
    if base.suffix != ".txt":
        base = base.with_suffix(".txt")
    if not base.exists():
        return base
    stem = base.stem
    parent = base.parent
    i = 1
    while True:
        candidate = parent / f"{stem} ({i}).txt"
        if not candidate.exists():
            return candidate
        i += 1


# ---------- Audio ----------

def split_audio_by_size(audio_path: Path, max_size_mb: int = 20) -> List[Path]:
    """
    Splits the audio file into ~equal duration parts so each part is roughly under max_size_mb.
    Returns paths to new MP3 part files (in the same directory).
    If no split is needed, returns [original_path].
    """
    max_bytes = max_size_mb * 1024 * 1024
    file_size = audio_path.stat().st_size
    if file_size <= max_bytes:
        return [audio_path]

    audio = AudioSegment.from_file(audio_path)
    duration_ms = len(audio)

    parts = math.ceil(file_size / max_bytes)
    part_duration = duration_ms / parts

    split_paths = []
    for i in range(parts):
        start = int(i * part_duration)
        end = int((i + 1) * part_duration)
        segment = audio[start:end]

        # Export each part alongside the original with a safe suffix
        part_path = audio_path.with_suffix("")  # strip extension
        part_path = Path(f"{part_path}_part_{i:02d}.mp3")
        segment.export(part_path, format="mp3")
        split_paths.append(part_path)

    return split_paths


# ---------- OpenAI calls ----------

def transcribe_file(client: OpenAI, path: Path) -> str:
    with path.open("rb") as f:
        resp = client.audio.transcriptions.create(
            model=TRANSCRIPTION_MODEL,
            file=f
        )
    return resp.text

def format_with_chatgpt(client: OpenAI, transcription: str, system_prompt: str) -> str:
    """
    Sends the full stitched transcription to the model with your prompt.
    Uses a current lightweight model for formatting.
    """
    full_prompt = f"{system_prompt}:\n{transcription}"
    resp = client.chat.completions.create(
        model=FORMATTING_MODEL,  # modern, fast, good for formatting
        messages=[
            # {"role": "system", "content": system_prompt},
            {"role": "user", "content": full_prompt},
        ],
        stream=False,
        # temperature=0.2,
    )
    return resp.choices[0].message.content

def _numeric_sort_key(p: Path) -> int:
    # Grab the first integer in the filename (stem or full name both fine)
    m = re.search(r'(\d+)', p.stem)
    return int(m.group(1)) if m else float('inf')  # non-numeric names go last

# ---------- Main workflow ----------

def process_audio_folder(
    folder_path: Path,
    max_size_mb: int,
    api_key_file: Path,
    prompt_file: Path,
    format: bool,
    include_file_names: bool,
    out_file_basename: str = "formatted_transcription.txt",
):
    # Initialize client AFTER reading the key file (no mixing with openai.api_key globals)
    client = OpenAI(api_key=load_text(api_key_file))
    system_prompt = load_text(prompt_file)

    audio_exts = {".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg", ".wma"}

    audio_files = sorted(
        [p for p in folder_path.iterdir() if p.is_file() and p.suffix.lower() in audio_exts],
        key=_numeric_sort_key
    )
    
    if not audio_files:
        print(f"No audio files found in: {folder_path}")
        return

    output_path = get_unique_txt_name(out_file_basename)

    # We'll only delete the temporary split parts we create; originals stay.
    temp_parts_to_delete: List[Path] = []

    with output_path.open("w", encoding="utf-8") as out:
        for audio in audio_files:
            print(f"Processing: {audio.name}")
            if include_file_names:
                out.write(f"# File: {audio.name}\n\n")

            # 1) Split if needed
            parts = split_audio_by_size(audio, max_size_mb=max_size_mb)
            created_parts = [p for p in parts if p != audio]  # newly created temps
            temp_parts_to_delete.extend(created_parts)

            # 2) For each chunk, run the whole pipeline (transcribe -> format) and save immediately
            for idx, p in enumerate(parts, start=1):
                print(f"  Transcribing chunk {idx}/{len(parts)}: {p.name}")
                text = transcribe_file(client, p)

                if format:
                    print(f"  Formatting chunk {idx}/{len(parts)} with ChatGPT…")
                    formatted = format_with_chatgpt(client, text.strip(), system_prompt)
                else:
                    formatted = text

                # Save after every chunk
                out.write(formatted.strip())
                out.write("\n\n")
                out.flush()
                try:
                    os.fsync(out.fileno())  # ensure it's flushed to disk
                except Exception:
                    pass

    # 5) Cleanup ONLY the temporary split parts we generated
    for p in temp_parts_to_delete:
        try:
            p.unlink()
        except Exception as e:
            print(f"Warning: failed to delete temp file {p}: {e}")

    print(f"Done. Output saved to '{output_path}'.")


# ---------- CLI ----------

def main():
    parser = argparse.ArgumentParser(description="Transcribe audio with Whisper and format via ChatGPT.")
    parser.add_argument("--folder_path", type=str, default="audio_files", help="Folder containing audio files.")
    parser.add_argument("--max_size_mb", type=int, default=10, help="Max part size in MB.")
    parser.add_argument("--api_key_file", type=str, default="openai_key.txt", help="File with your OpenAI API key.")
    parser.add_argument("--prompt_file", type=str, default="prompt.txt", help="Prompt for system role.")
    parser.add_argument("--format", action=argparse.BooleanOptionalAction, default=True, help="Run basic formatting after transcription?")
    parser.add_argument("--include_file_names", action=argparse.BooleanOptionalAction, default=False, help="Include names of files at the start of transcripts?")


    args = parser.parse_args()
    process_audio_folder(
        folder_path=Path(args.folder_path),
        max_size_mb=args.max_size_mb,
        api_key_file=Path(args.api_key_file),
        prompt_file=Path(args.prompt_file),
        format=args.format,
        include_file_names=args.include_file_names,
    )

if __name__ == "__main__":
    main()
