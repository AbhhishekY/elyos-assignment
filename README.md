# OpenAI Tool-Calling CLI

Small async Python CLI that uses the OpenAI Responses API, streams assistant
output in real time, and lets the model call two local tools backed by an
external weather and research service.

## What It Does

- Streams model responses directly in the terminal
- Exposes `get_weather` as a fast tool for weather lookups
- Exposes `research_topic` as a slower tool with a live spinner
- Retries API calls when the backend reports throttling
- Handles `Ctrl+C` cleanly while waiting on model or tool work

## Stack

- Python
- OpenAI Python SDK
- `httpx`
- `python-dotenv`

## Project Structure

```text
.
├── run.py
├── requirements.txt
├── .env.example
└── README.md
```

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Then add your OpenAI API key to `.env`:

```env
OPENAI_API_KEY=your_api_key_here
SERVICE_API_KEY=your_service_api_key_here
SERVICE_BASE_URL=https://your-service.example.com
```

## Run The App

```bash
python run.py
```

At the prompt, enter a normal request like:

- `What's the weather in Tokyo?`
- `Research solar energy trends`

Use `quit`, `exit`, or `q` to close the CLI.

## Tooling Notes

- `get_weather` calls the `/weather` endpoint
- `research_topic` calls the `/research` endpoint
- Both requests send an API key through `x-api-key`
- Research requests show a terminal spinner while the tool is running
- The external service base URL and key are configured through `.env`

## Implementation Notes

- Environment variables are loaded from `.env`
- The OpenAI client is initialized once at module scope
- Tool calls are fed back into the conversation history so the model can
  continue the response after a tool finishes
- Cancellation is handled to keep the terminal usable after interruption
