"""Configuration settings for the text processing pipeline."""

import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()


class Config:
    """Pipeline configuration settings."""

    # File paths
    INPUT_FILE = "input.txt"
    OUTPUT_FILE = "output.txt"
    STYLE_FILE = "style_instructions.txt"

    # Chunking parameters
    TARGET_CHUNK_WORDS = 200
    MAX_CHUNK_WORDS = 400
    MIN_CHUNK_WORDS = 100

    # API settings
    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
    CLAUDE_MODEL = "claude-3-5-sonnet-20241022"
    API_DELAY_SECONDS = 1.5
    MAX_RETRIES = 3
    RETRY_BACKOFF_BASE = 2  # Exponential backoff base (seconds)

    # Progress tracking
    ENABLE_PROGRESS_BAR = True
    LOG_ERRORS = True
    SAVE_INTERMEDIATE = True  # Save progress in case of interruption
    INTERMEDIATE_FILE = "output_intermediate.txt"

    @classmethod
    def validate(cls):
        """Validate configuration settings."""
        if not cls.ANTHROPIC_API_KEY:
            raise ValueError(
                "ANTHROPIC_API_KEY not found. "
                "Please set it in your .env file or environment variables."
            )

        if cls.TARGET_CHUNK_WORDS > cls.MAX_CHUNK_WORDS:
            raise ValueError(
                f"TARGET_CHUNK_WORDS ({cls.TARGET_CHUNK_WORDS}) "
                f"cannot exceed MAX_CHUNK_WORDS ({cls.MAX_CHUNK_WORDS})"
            )

    @classmethod
    def update_from_args(cls, **kwargs):
        """Update configuration from command-line arguments or dict."""
        for key, value in kwargs.items():
            if hasattr(cls, key.upper()) and value is not None:
                setattr(cls, key.upper(), value)


# Style prompt template
STYLE_PROMPT_TEMPLATE = """
{style_instructions}

Please edit the following text according to the style guidelines above.
Maintain the same meaning but apply the specified style consistently.
Preserve all paragraph breaks and formatting.

Text to edit:
{chunk_text}

Edited text:
"""
