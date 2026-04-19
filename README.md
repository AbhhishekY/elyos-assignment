# ELYOS Assignment

A small async Python CLI assistant built for the ELYOS interview assignment.
It uses the OpenAI Responses API, supports streaming output, and can call two
tools backed by the provided ELYOS interview API:

- `get_weather` for quick weather lookups
- `research_topic` for slower research summaries with a terminal spinner

## Features

- Streaming assistant responses in the terminal
- Tool calling with OpenAI function definitions
- Async HTTP requests with retry handling for throttled API responses
- Graceful cancellation with `Ctrl+C`
- Local environment loading through `.env`

## Requirements

- Python 3.11+
- An OpenAI API key exported as `OPENAI_API_KEY`

## Setup

1. Create and activate a virtual environment.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Add your OpenAI API key to a local `.env` file:

```env
OPENAI_API_KEY=your_api_key_here
```

## Run

```bash
python run.py
```

Type your prompt at the `>` prompt. Use `quit`, `exit`, or `q` to leave the
app.

## Notes

- The ELYOS interview API key is currently defined in `run.py`.
- Weather requests are retried when the backend responds with throttling data.
- Research requests show a spinner while the tool call is running.
