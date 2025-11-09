# Text Processing Pipeline

A Python-based pipeline that intelligently chunks text files and processes them through Claude API for style editing.

## Features

- **Intelligent Chunking**: Splits text at paragraph boundaries (~200 words per chunk)
- **Smart Paragraph Handling**: Never splits mid-paragraph; combines short paragraphs
- **Claude API Integration**: Processes each chunk with custom style instructions
- **Error Handling**: Automatic retry with exponential backoff
- **Progress Tracking**: Real-time progress bar and status updates
- **Intermediate Saves**: Saves progress in case of interruption

## Installation

1. Clone or download this repository

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Set up your API key:
```bash
cp .env.example .env
# Edit .env and add your ANTHROPIC_API_KEY
```

## Configuration

Edit `config.py` to customize:
- Chunk size parameters (target, min, max words)
- API settings (model, delay, retries)
- File paths

Or edit `style_instructions.txt` to define your style guidelines.

## Usage

### Basic Usage

```bash
python text_pipeline.py --input input.txt --output output.txt
```

### Preview Chunks (Dry Run)

See how your text will be chunked without making API calls:

```bash
python text_pipeline.py --input input.txt --preview
```

### Custom Style File

```bash
python text_pipeline.py --input document.txt --style my_style.txt --output edited.txt
```

### Custom Parameters

```bash
python text_pipeline.py --input input.txt --target-words 250 --model claude-3-5-sonnet-20241022
```

### All Options

```
Options:
  --input, -i        Input text file (default: input.txt)
  --output, -o       Output text file (default: output.txt)
  --style, -s        Style instructions file (default: style_instructions.txt)
  --preview          Preview chunks without processing (dry run)
  --target-words     Target words per chunk (default: 200)
  --model            Claude model to use
```

## How It Works

1. **Read Input**: Loads the input text file
2. **Chunk Text**: Splits text at paragraph boundaries into ~200-word chunks
3. **Load Style**: Reads style instructions from file
4. **Process Chunks**: Sends each chunk to Claude API with style guidelines
5. **Assemble Output**: Combines edited chunks preserving paragraph structure
6. **Write Output**: Saves the final edited text

## File Structure

```
project/
├── text_pipeline.py          # Main pipeline script
├── chunker.py                # Text chunking logic
├── claude_processor.py       # Claude API interaction
├── config.py                 # Configuration settings
├── style_instructions.txt    # Style guidelines (customizable)
├── requirements.txt          # Python dependencies
├── .env                      # API key (create from .env.example)
├── input.txt                 # Sample input file
└── README.md                 # This file
```

## Chunking Logic

The chunker follows these rules:
- Breaks ONLY at paragraph boundaries (double newlines)
- Never splits mid-paragraph
- Targets ~200 words per chunk
- Keeps paragraphs intact even if they exceed 400 words
- Combines short consecutive paragraphs when under target
- Aims for optimal chunk size between 150-250 words

## Error Handling

- **Rate Limits**: Automatically retries with exponential backoff
- **API Errors**: Retries up to 3 times before failing
- **Failed Chunks**: Uses original text if editing fails
- **Interruptions**: Saves intermediate progress every chunk

## Customizing Style

Edit `style_instructions.txt` to define your editing style:

```
# Example style instructions

Apply these guidelines:
1. Use active voice
2. Keep sentences under 25 words
3. Eliminate jargon
4. Use concrete examples

Preserve:
- Technical terms
- Proper nouns
- Paragraph structure
```

## Tips

- **Preview First**: Use `--preview` to check chunking before processing
- **Adjust Chunk Size**: Increase `--target-words` for longer, more contextual chunks
- **Monitor Progress**: Progress bar shows real-time status
- **Check Intermediate**: If interrupted, check `output_intermediate.txt`

## Troubleshooting

### "ANTHROPIC_API_KEY not found"
- Ensure `.env` file exists with `ANTHROPIC_API_KEY=your_key_here`

### "Style file not found"
- Create `style_instructions.txt` or specify path with `--style`

### API Rate Limits
- Increase `API_DELAY_SECONDS` in `config.py`
- The pipeline will automatically retry with backoff

### Chunks Too Large/Small
- Adjust `TARGET_CHUNK_WORDS` in `config.py` or via `--target-words`

## License

This project is provided as-is for text processing needs.
