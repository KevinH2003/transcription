#!/usr/bin/env python3
"""
Text Processing Pipeline

Processes text files by chunking them intelligently and editing each chunk
through Claude API according to style instructions.
"""

import argparse
import os
import sys
from typing import List, Tuple
from tqdm import tqdm

from config import Config
from chunker import TextChunker
from claude_processor import ClaudeProcessor


class TextPipeline:
    """Main text processing pipeline orchestrator."""

    def __init__(self, config: Config = None):
        """
        Initialize the pipeline.

        Args:
            config: Configuration object (uses default Config if not provided)
        """
        self.config = config or Config
        self.chunker = TextChunker(
            target_words=self.config.TARGET_CHUNK_WORDS,
            max_words=self.config.MAX_CHUNK_WORDS,
            min_words=self.config.MIN_CHUNK_WORDS
        )
        self.processor = None  # Lazy initialization
        self.chunks = []
        self.edited_chunks = []

    def _init_processor(self):
        """Lazy initialization of Claude processor."""
        if self.processor is None:
            self.processor = ClaudeProcessor(
                api_key=self.config.ANTHROPIC_API_KEY,
                model=self.config.CLAUDE_MODEL,
                delay_seconds=self.config.API_DELAY_SECONDS,
                max_retries=self.config.MAX_RETRIES
            )

    def read_input(self, input_file: str = None) -> str:
        """
        Read input text file.

        Args:
            input_file: Path to input file

        Returns:
            File contents as string
        """
        input_file = input_file or self.config.INPUT_FILE

        if not os.path.exists(input_file):
            raise FileNotFoundError(f"Input file not found: {input_file}")

        with open(input_file, 'r', encoding='utf-8') as f:
            content = f.read()

        return content

    def write_output(self, text: str, output_file: str = None) -> None:
        """
        Write output to file.

        Args:
            text: Text to write
            output_file: Path to output file
        """
        output_file = output_file or self.config.OUTPUT_FILE

        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(text)

        print(f"\nOutput written to: {output_file}")

    def assemble_chunks(self, edited_chunks: List[str]) -> str:
        """
        Reassemble edited chunks into final text.

        Args:
            edited_chunks: List of edited chunk strings

        Returns:
            Reassembled text with preserved paragraph breaks
        """
        # Join chunks with double newline to preserve paragraph structure
        return '\n\n'.join(chunk for chunk in edited_chunks if chunk)

    def save_intermediate(self, current_index: int) -> None:
        """
        Save intermediate progress.

        Args:
            current_index: Index of last successfully processed chunk
        """
        if not self.config.SAVE_INTERMEDIATE:
            return

        # Assemble what we have so far
        partial_text = self.assemble_chunks(self.edited_chunks[:current_index + 1])

        intermediate_file = self.config.INTERMEDIATE_FILE
        with open(intermediate_file, 'w', encoding='utf-8') as f:
            f.write(partial_text)

    def process(
        self,
        input_file: str = None,
        output_file: str = None,
        style_file: str = None,
        preview_only: bool = False
    ) -> bool:
        """
        Run the complete pipeline.

        Args:
            input_file: Path to input file
            output_file: Path to output file
            style_file: Path to style instructions file
            preview_only: If True, only preview chunks without processing

        Returns:
            True if successful, False otherwise
        """
        try:
            # Read input
            print(f"Reading input from: {input_file or self.config.INPUT_FILE}")
            text = self.read_input(input_file)
            print(f"Input text: {len(text)} characters, ~{len(text.split())} words")

            # Chunk text
            print("\nChunking text...")
            self.chunks = self.chunker.chunk_text(text)
            print(f"Created {len(self.chunks)} chunks")

            # Preview mode - no API needed
            if preview_only:
                print("\n" + "="*60)
                print("PREVIEW MODE - Showing chunk breakdown")
                print("="*60)
                self.chunker.preview_chunks(text)
                return True

            # Validate configuration (only when actually processing)
            self.config.validate()

            # Initialize processor
            self._init_processor()

            # Load style instructions
            print(f"\nLoading style instructions from: {style_file or self.config.STYLE_FILE}")
            self.processor.load_style_instructions(style_file)

            # Process chunks
            print(f"\nProcessing {len(self.chunks)} chunks through Claude API...")
            print(f"Model: {self.config.CLAUDE_MODEL}")
            print(f"Delay between chunks: {self.config.API_DELAY_SECONDS}s")
            print()

            # Extract just the text from chunks (ignore indices)
            chunk_texts = [chunk[0] for chunk in self.chunks]

            # Process with progress bar
            if self.config.ENABLE_PROGRESS_BAR:
                with tqdm(total=len(chunk_texts), desc="Processing chunks", unit="chunk") as pbar:
                    self.edited_chunks = []
                    for i, chunk_text in enumerate(chunk_texts):
                        edited = self.processor.process_chunk(
                            chunk_text,
                            chunk_index=i,
                            total_chunks=len(chunk_texts)
                        )
                        self.edited_chunks.append(edited)
                        pbar.update(1)

                        # Save intermediate results
                        if edited and self.config.SAVE_INTERMEDIATE:
                            self.save_intermediate(i)
            else:
                self.edited_chunks = self.processor.process_chunks_batch(
                    chunk_texts,
                    progress_callback=lambda curr, total: print(f"Processed {curr}/{total} chunks")
                )

            # Check for failures
            failed_chunks = sum(1 for chunk in self.edited_chunks if chunk is None)
            if failed_chunks > 0:
                print(f"\nWARNING: {failed_chunks} chunk(s) failed to process")
                # Replace None with original text
                for i, edited in enumerate(self.edited_chunks):
                    if edited is None:
                        print(f"  Using original text for chunk {i + 1}")
                        self.edited_chunks[i] = chunk_texts[i]

            # Assemble final text
            print("\nAssembling edited chunks...")
            final_text = self.assemble_chunks(self.edited_chunks)

            # Write output
            self.write_output(final_text, output_file)

            # Clean up intermediate file if it exists
            if self.config.SAVE_INTERMEDIATE and os.path.exists(self.config.INTERMEDIATE_FILE):
                os.remove(self.config.INTERMEDIATE_FILE)
                print(f"Cleaned up intermediate file: {self.config.INTERMEDIATE_FILE}")

            print("\n" + "="*60)
            print("Pipeline completed successfully!")
            print("="*60)
            return True

        except Exception as e:
            print(f"\nERROR: Pipeline failed - {str(e)}", file=sys.stderr)
            if self.config.LOG_ERRORS:
                import traceback
                traceback.print_exc()
            return False


def main():
    """Command-line interface for the pipeline."""
    parser = argparse.ArgumentParser(
        description="Text Processing Pipeline - Edit text files using Claude API"
    )

    parser.add_argument(
        '--input', '-i',
        type=str,
        default=None,
        help=f"Input text file (default: {Config.INPUT_FILE})"
    )

    parser.add_argument(
        '--output', '-o',
        type=str,
        default=None,
        help=f"Output text file (default: {Config.OUTPUT_FILE})"
    )

    parser.add_argument(
        '--style', '-s',
        type=str,
        default=None,
        help=f"Style instructions file (default: {Config.STYLE_FILE})"
    )

    parser.add_argument(
        '--preview',
        action='store_true',
        help="Preview chunks without processing (dry run)"
    )

    parser.add_argument(
        '--target-words',
        type=int,
        default=None,
        help=f"Target words per chunk (default: {Config.TARGET_CHUNK_WORDS})"
    )

    parser.add_argument(
        '--model',
        type=str,
        default=None,
        help=f"Claude model to use (default: {Config.CLAUDE_MODEL})"
    )

    args = parser.parse_args()

    # Update config from args
    if args.target_words:
        Config.TARGET_CHUNK_WORDS = args.target_words
    if args.model:
        Config.CLAUDE_MODEL = args.model
    if args.input:
        Config.INPUT_FILE = args.input
    if args.output:
        Config.OUTPUT_FILE = args.output
    if args.style:
        Config.STYLE_FILE = args.style

    # Run pipeline
    pipeline = TextPipeline()
    success = pipeline.process(
        input_file=args.input,
        output_file=args.output,
        style_file=args.style,
        preview_only=args.preview
    )

    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
