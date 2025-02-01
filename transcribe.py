import os
import math
import argparse
import openai
from pydub import AudioSegment
from openai import OpenAI

# Function to load OpenAI API key from a file
def load_openai_api_key(file_path):
    with open(file_path, "r") as key_file:
        return key_file.read().strip()

client = OpenAI(api_key=load_openai_api_key("openai_key.txt"))  # Correct import for OpenAI module

# Function to split audio file into smaller parts
def split_audio(audio_path, max_size_mb=20):
    audio = AudioSegment.from_file(audio_path)
    duration_ms = len(audio)  # duration of audio in milliseconds
    max_size_bytes = max_size_mb * 1024 * 1024  # convert MB to bytes
    file_size = os.path.getsize(audio_path)

    # If the file is smaller than the max size, no need to split
    if file_size <= max_size_bytes:
        return [audio_path]

    # Calculate the number of parts needed to split the file
    num_parts = math.ceil(file_size / max_size_bytes)
    part_duration_ms = duration_ms / num_parts

    split_files = []
    for i in range(num_parts):
        start_ms = int(i * part_duration_ms)
        end_ms = int((i + 1) * part_duration_ms)
        part = audio[start_ms:end_ms]
        part_path = f"{audio_path}_part_{i}.mp3" 
        part.export(part_path, format="mp3")  
        split_files.append(part_path)

    return split_files

def transcribe_audio(file_path, api_key):
    openai.api_key = api_key  # Set OpenAI API key
    
    # Open the audio file and send it for transcription
    with open(file_path, "rb") as audio_file:
        response = client.audio.transcriptions.create(
            model="whisper-1",  # Whisper model
            file=audio_file
        )
        return response.text  # Return transcription text


# Function to get a new filename if transcriptions.txt exists
def get_unique_filename(base_filename):
    filename = base_filename
    counter = 1
    while os.path.exists(filename):
        filename = f"{base_filename[:-4]}({counter}).txt"
        counter += 1
    return filename

# Main function to process files in a folder
def process_audio_files(folder_path, max_size_mb, api_key):
    transcriptions = []

    for file_name in os.listdir(folder_path):
        file_path = os.path.join(folder_path, file_name)
        if os.path.isfile(file_path) and file_name.lower().endswith(('.mp3', '.wav', '.m4a', '.flac')):
            print(f"Processing file: {file_name}")

            # Step 1: Split audio if larger than max_size_mb
            split_files = split_audio(file_path, max_size_mb)

            for split_file in split_files:
                # Step 2: Transcribe using OpenAI Whisper
                print(f"Transcribing file: {split_file}")
                transcription = transcribe_audio(split_file, api_key)
                transcriptions.append(transcription)
                os.remove(split_file)  # Clean up split files

    # Step 3: Output transcriptions to a text file
    output_filename = get_unique_filename("transcriptions.txt")
    with open(output_filename, "w") as output_file:
        for transcription in transcriptions:
            output_file.write(transcription + "\n\n")

    print(f"Transcription complete. Output saved to '{output_filename}'.")

# The entry point of the script
if __name__ == "__main__":
    # Set up argument parsing
    parser = argparse.ArgumentParser(description="Process audio files and transcribe them using OpenAI Whisper.")
    parser.add_argument("--folder_path", type=str, default="audio_files", help="The folder containing the audio files.")
    parser.add_argument("--max_size_mb", type=int, default=2, help="The maximum size of audio files in MB (default is 20 MB).")
    parser.add_argument("--api_key_file", type=str, default="openai_key.txt", help="Path to the file containing the OpenAI API key.")

    args = parser.parse_args()

    # Load OpenAI API key from the specified file
    api_key = load_openai_api_key(args.api_key_file)

    # Process audio files with the given arguments
    process_audio_files(args.folder_path, args.max_size_mb, api_key)
