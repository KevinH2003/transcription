"""Claude API processor module for text editing."""

import time
from typing import Optional
from anthropic import Anthropic, APIError, RateLimitError
from config import Config, STYLE_PROMPT_TEMPLATE


class ClaudeProcessor:
    """Handles interaction with Claude API for text editing."""

    def __init__(
        self,
        api_key: str = None,
        model: str = None,
        delay_seconds: float = None,
        max_retries: int = None
    ):
        """
        Initialize the Claude processor.

        Args:
            api_key: Anthropic API key
            model: Claude model to use
            delay_seconds: Delay between API calls
            max_retries: Maximum number of retries for failed requests
        """
        self.api_key = api_key or Config.ANTHROPIC_API_KEY
        self.model = model or Config.CLAUDE_MODEL
        self.delay_seconds = delay_seconds or Config.API_DELAY_SECONDS
        self.max_retries = max_retries or Config.MAX_RETRIES

        if not self.api_key:
            raise ValueError("API key is required. Set ANTHROPIC_API_KEY in .env")

        self.client = Anthropic(api_key=self.api_key)
        self.style_instructions = None

    def load_style_instructions(self, style_file: str = None) -> str:
        """
        Load style instructions from file.

        Args:
            style_file: Path to style instructions file

        Returns:
            Style instructions as string
        """
        style_file = style_file or Config.STYLE_FILE

        try:
            with open(style_file, 'r', encoding='utf-8') as f:
                self.style_instructions = f.read().strip()
            return self.style_instructions
        except FileNotFoundError:
            raise FileNotFoundError(
                f"Style file '{style_file}' not found. "
                "Please create this file with your style instructions."
            )

    def set_style_instructions(self, instructions: str) -> None:
        """
        Set style instructions directly from string.

        Args:
            instructions: Style instructions text
        """
        self.style_instructions = instructions

    def process_chunk(
        self,
        chunk_text: str,
        chunk_index: int = None,
        total_chunks: int = None
    ) -> Optional[str]:
        """
        Process a single chunk through Claude API with retry logic.

        Args:
            chunk_text: Text chunk to process
            chunk_index: Current chunk index (for logging)
            total_chunks: Total number of chunks (for logging)

        Returns:
            Edited text or None if all retries failed
        """
        if not self.style_instructions:
            raise ValueError(
                "Style instructions not loaded. "
                "Call load_style_instructions() first."
            )

        # Format the prompt
        prompt = STYLE_PROMPT_TEMPLATE.format(
            style_instructions=self.style_instructions,
            chunk_text=chunk_text
        )

        # Retry logic with exponential backoff
        for attempt in range(self.max_retries):
            try:
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=4096,
                    messages=[
                        {"role": "user", "content": prompt}
                    ]
                )

                # Extract the edited text from response
                edited_text = response.content[0].text

                # Add delay before next API call (except after last retry)
                if attempt == 0:  # Only delay on successful first attempt
                    time.sleep(self.delay_seconds)

                return edited_text

            except RateLimitError as e:
                wait_time = Config.RETRY_BACKOFF_BASE ** attempt
                log_msg = f"Rate limit hit"
                if chunk_index is not None:
                    log_msg += f" on chunk {chunk_index + 1}/{total_chunks}"
                log_msg += f". Waiting {wait_time}s before retry {attempt + 1}/{self.max_retries}..."
                print(log_msg)
                time.sleep(wait_time)

            except APIError as e:
                wait_time = Config.RETRY_BACKOFF_BASE ** attempt
                log_msg = f"API error: {str(e)}"
                if chunk_index is not None:
                    log_msg += f" on chunk {chunk_index + 1}/{total_chunks}"

                if attempt < self.max_retries - 1:
                    log_msg += f". Retrying in {wait_time}s... ({attempt + 1}/{self.max_retries})"
                    print(log_msg)
                    time.sleep(wait_time)
                else:
                    log_msg += f". Max retries reached."
                    print(log_msg)

            except Exception as e:
                log_msg = f"Unexpected error: {str(e)}"
                if chunk_index is not None:
                    log_msg += f" on chunk {chunk_index + 1}/{total_chunks}"
                print(log_msg)

                if attempt < self.max_retries - 1:
                    wait_time = Config.RETRY_BACKOFF_BASE ** attempt
                    print(f"Retrying in {wait_time}s...")
                    time.sleep(wait_time)

        # All retries failed
        error_msg = f"Failed to process chunk after {self.max_retries} attempts"
        if chunk_index is not None:
            error_msg += f" (chunk {chunk_index + 1}/{total_chunks})"
        print(f"ERROR: {error_msg}")
        return None

    def process_chunks_batch(
        self,
        chunks: list,
        progress_callback=None
    ) -> list:
        """
        Process multiple chunks sequentially.

        Args:
            chunks: List of text chunks to process
            progress_callback: Optional callback function called after each chunk

        Returns:
            List of edited chunks (or None for failed chunks)
        """
        edited_chunks = []
        total_chunks = len(chunks)

        for i, chunk in enumerate(chunks):
            edited = self.process_chunk(chunk, chunk_index=i, total_chunks=total_chunks)
            edited_chunks.append(edited)

            if progress_callback:
                progress_callback(i + 1, total_chunks)

        return edited_chunks
