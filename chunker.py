"""Text chunking module for intelligent paragraph-based splitting."""

import re
from typing import List, Tuple
from config import Config


class TextChunker:
    """Handles intelligent text chunking at paragraph boundaries."""

    def __init__(
        self,
        target_words: int = None,
        max_words: int = None,
        min_words: int = None
    ):
        """
        Initialize the chunker with word count parameters.

        Args:
            target_words: Target number of words per chunk
            max_words: Maximum words per chunk before forcing a split
            min_words: Minimum words to combine paragraphs
        """
        self.target_words = target_words or Config.TARGET_CHUNK_WORDS
        self.max_words = max_words or Config.MAX_CHUNK_WORDS
        self.min_words = min_words or Config.MIN_CHUNK_WORDS

    def count_words(self, text: str) -> int:
        """Count words in a text string."""
        return len(text.split())

    def split_paragraphs(self, text: str) -> List[str]:
        """
        Split text into paragraphs at double newlines.

        Args:
            text: Input text

        Returns:
            List of paragraph strings
        """
        # Split on double newlines (or more)
        paragraphs = re.split(r'\n\s*\n', text)
        # Filter out completely empty paragraphs but preserve whitespace-only ones
        return [p for p in paragraphs if p]

    def chunk_text(self, text: str) -> List[Tuple[str, int, int]]:
        """
        Chunk text intelligently at paragraph boundaries.

        Breaking rules:
        - Only break at paragraph boundaries
        - Never split mid-paragraph
        - Keep paragraphs intact even if they exceed max_words
        - Combine short consecutive paragraphs under target_words
        - Aim for chunks between min_words and target_words+50

        Args:
            text: Input text to chunk

        Returns:
            List of tuples: (chunk_text, start_index, end_index)
        """
        paragraphs = self.split_paragraphs(text)

        if not paragraphs:
            return []

        chunks = []
        current_chunk = []
        current_word_count = 0
        start_para_idx = 0

        for i, para in enumerate(paragraphs):
            para_word_count = self.count_words(para)

            # If single paragraph exceeds max_words, keep it as its own chunk
            if para_word_count > self.max_words:
                # First, flush any accumulated paragraphs
                if current_chunk:
                    chunk_text = '\n\n'.join(current_chunk)
                    chunks.append((chunk_text, start_para_idx, i - 1))
                    current_chunk = []
                    current_word_count = 0

                # Add the large paragraph as its own chunk
                chunks.append((para, i, i))
                start_para_idx = i + 1
                continue

            # Check if adding this paragraph would exceed target significantly
            if current_chunk and (current_word_count + para_word_count > self.target_words + 50):
                # Finalize current chunk
                chunk_text = '\n\n'.join(current_chunk)
                chunks.append((chunk_text, start_para_idx, i - 1))
                # Start new chunk with current paragraph
                current_chunk = [para]
                current_word_count = para_word_count
                start_para_idx = i
            else:
                # Add paragraph to current chunk
                current_chunk.append(para)
                current_word_count += para_word_count

                # If we've reached a good chunk size, finalize it
                if current_word_count >= self.min_words and current_word_count <= self.target_words + 50:
                    # Look ahead: if next paragraph is small, maybe include it
                    if i + 1 < len(paragraphs):
                        next_para_words = self.count_words(paragraphs[i + 1])
                        # If adding next paragraph keeps us under target+50, continue
                        if current_word_count + next_para_words <= self.target_words + 50:
                            continue

                    # Otherwise finalize this chunk
                    chunk_text = '\n\n'.join(current_chunk)
                    chunks.append((chunk_text, start_para_idx, i))
                    current_chunk = []
                    current_word_count = 0
                    start_para_idx = i + 1

        # Add any remaining paragraphs as final chunk
        if current_chunk:
            chunk_text = '\n\n'.join(current_chunk)
            chunks.append((chunk_text, start_para_idx, len(paragraphs) - 1))

        return chunks

    def preview_chunks(self, text: str, max_preview_chars: int = 100) -> None:
        """
        Print a preview of how text would be chunked.

        Args:
            text: Input text
            max_preview_chars: Maximum characters to show per chunk preview
        """
        chunks = self.chunk_text(text)

        print(f"\n{'='*60}")
        print(f"CHUNK PREVIEW - Total chunks: {len(chunks)}")
        print(f"{'='*60}\n")

        for i, (chunk, start_idx, end_idx) in enumerate(chunks, 1):
            word_count = self.count_words(chunk)
            para_count = end_idx - start_idx + 1

            preview = chunk[:max_preview_chars]
            if len(chunk) > max_preview_chars:
                preview += "..."

            print(f"Chunk {i}/{len(chunks)}:")
            print(f"  Words: {word_count}")
            print(f"  Paragraphs: {para_count} (indices {start_idx}-{end_idx})")
            print(f"  Preview: {preview.replace(chr(10), ' ')}")
            print()
