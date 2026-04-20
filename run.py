import asyncio
import json
import os
import httpx
from openai import AsyncOpenAI
from dotenv import load_dotenv

# Load environment variables from `.env` so `OPENAI_API_KEY` is available locally.
load_dotenv()

# Create the OpenAI client once and keep shared configuration at module scope so
# the rest of the file can reuse it without repeatedly rebuilding values.
client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))
SERVICE_API_KEY = os.getenv("SERVICE_API_KEY", "")
BASE_URL = os.getenv("SERVICE_BASE_URL", "")

# Tool definitions are given to the model so it knows which functions it is
# allowed to call and what arguments each function expects.
TOOLS = [
    {
        "type": "function",
        "name": "get_weather",
        "description": "Get current weather for a city. Fast response.",
        "parameters": {
            "type": "object",
            "properties": {
                "location": {"type": "string", "description": "City name, e.g. London, Tokyo"}
            },
            "required": ["location"],
        },
    },
    {
        "type": "function",
        "name": "research_topic",
        "description": "Research a topic in depth. Takes 3-8 seconds. Note: always returns a result even for unknown topics — treat as a generated summary, not verified fact.",
        "parameters": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "Topic to research, e.g. 'solar energy'"}
            },
            "required": ["topic"],
        },
    },
]


async def get_weather(location: str) -> str:
    """Fetch weather data from the external service for a given location."""
    if not SERVICE_API_KEY or not BASE_URL:
        return "Service API is not configured."

    # Retry a few times because the API can throttle requests temporarily.
    for attempt in range(3):
        # Create a short-lived async HTTP client for this request so the call
        # does not block the event loop.
        async with httpx.AsyncClient(timeout=10.0) as http:
            r = await http.get(
                f"{BASE_URL}/weather",
                params={"location": location},
                headers={"x-api-key": SERVICE_API_KEY},
            )

        # A 404 means the backend could not resolve the location at all. happens when emptry string or some random text is passed on
        if r.status_code == 404:
            return f"Location '{location}' not found."
        # Any other non-success response is treated as a generic service failure.
        if r.status_code != 200:
            return "Weather API unavailable."

        data = r.json()
        # The API reports rate limits through JSON rather than an HTTP error.
        # When that happens, wait for the provided delay and try again.
        if isinstance(data, dict) and data.get("status") == "throttled":
            wait = data.get("retry_after_seconds", 5)
            print(f"\n[weather rate-limited, retrying in {wait}s...]")
            await asyncio.sleep(wait)
            continue

        # Return the raw payload as a string because the tool output is fed back
        # into the model as plain text.
        return str(data)

    # If every retry hit throttling, surface a final failure message.
    return "Weather API unavailable after retries."

async def research_topic(topic: str) -> str:
    """Fetch a research summary and show a spinner while the request is running."""
    if not SERVICE_API_KEY or not BASE_URL:
        return "Service API is not configured."

    # The event is used to tell the spinner coroutine when it should stop.
    stop = asyncio.Event()

    async def spinner():
        """Display a simple animated status message until `stop` is set."""
        i = 0
        while not stop.is_set():
            print(f"\r[Researching{'.' * (i % 4)}]   ", end="", flush=True)
            i += 1
            await asyncio.sleep(0.5)
        # Clear the spinner line once the request is finished or cancelled.
        print("\r" + " " * 25 + "\r", end="", flush=True)

    # Avoid sending empty input to the research endpoint.
    # if topic is empty return from here because our APi doesnt handle this case .
    if not topic.strip():
        return "No topic provided."

    # Run the spinner in the background while the HTTP request is in progress.
    spinner_task = asyncio.create_task(spinner())

    try:
        # Retry for temporary throttling, just like the weather endpoint.
        for attempt in range(3):
            # Research calls have a slightly longer timeout because they are
            # expected to take longer than weather lookups.
            async with httpx.AsyncClient(timeout=15.0) as http:
                r = await http.get(
                    f"{BASE_URL}/research",
                    params={"topic": topic},
                    headers={"x-api-key": SERVICE_API_KEY},
                )

            # Non-200 responses are treated as an unavailable backend.
            if r.status_code != 200:
                return "Research API unavailable."

            data = r.json()
            # If the backend says we are throttled, wait and try again.
            if isinstance(data, dict) and data.get("status") == "throttled":
                wait = data.get("retry_after_seconds", 5)
                print(f"\n[research rate-limited, retrying in {wait}s...]")
                await asyncio.sleep(wait)
                continue

            # The tool returns plain text back to the model, so stringify it.
            return str(data)

        return "Research API unavailable after retries."
    # Preserve cancellation so Ctrl+C can stop an in-flight tool cleanly.
    except asyncio.CancelledError:
        print("\n[Research cancelled]")
        raise
    # Always stop and await the spinner so the terminal is left in a clean state.
    finally:
        stop.set()
        spinner_task.cancel()
        try:
            await spinner_task
        except asyncio.CancelledError:
            pass


async def call_llm(user_input: str, history: list):
    """Send message to LLM, handle tool calls, yield streaming text chunks."""
    # Add the newest user message to the running conversation history.
    history.append({"role": "user", "content": user_input})

    while True:
        # Start a streaming Responses API call. The model can either produce
        # normal text, request one of the declared tools, or do both.
        response = await client.responses.create(
            model="gpt-4.1-mini",
            input=history,
            tools=TOOLS,
            stream=True,
        )

        tool_calls = []
        assistant_text = ""

        async for event in response:
            if event.type == "response.output_text.delta":
                # Stream each text fragment immediately so the CLI feels live.
                assistant_text += event.delta
                yield event.delta

            elif event.type == "response.output_item.done":
                if event.item.type == "function_call":
                    # Store tool call requests once the model finishes emitting
                    # the function call payload.
                    tool_calls.append(event.item)

        # Save any assistant text so future turns keep the full conversation.
        if assistant_text:
            history.append({"role": "assistant", "content": assistant_text})

        # If the model answered directly, there is nothing else to do.
        if not tool_calls:
            break

        # Otherwise execute every requested tool, then feed each result back to
        # the model so it can continue the response with the new information.
        for tc in tool_calls:
            history.append({
                "type": "function_call",
                "id": tc.id,
                "call_id": tc.call_id,
                "name": tc.name,
                "arguments": tc.arguments,
            })

            # Tool arguments arrive as a JSON string, so decode them first.
            args = json.loads(tc.arguments)
            print(f"\n[calling {tc.name}...]", flush=True)

            try:
                if tc.name == "get_weather":
                    result = await get_weather(args["location"])
                elif tc.name == "research_topic":
                    result = await research_topic(args["topic"])
                else:
                    # Defensive fallback in case the model requests a tool we do
                    # not actually implement locally.
                    result = f"Unknown tool: {tc.name}"
            except asyncio.CancelledError:
                # added to avoid loop from breaking 
                # If the user cancels mid-tool-call, capture that as tool output
                # so the app can recover gracefully.
                result = "[Tool call cancelled by user]"
                print("\n[Tool cancelled]", flush=True)

            print(f"[{tc.name} done]", flush=True)
            history.append({
                "type": "function_call_output",
                "call_id": tc.call_id,
                "output": result,
            })

async def main():
    # Seed the chat with a short system instruction that nudges the model to
    # announce when it starts working on a task.
    history = [
        {"role": "system", "content": (
            "You are a helpful assistant. When you start working on something, "
            "say so briefly first (e.g. 'Looking that up...')."
        )}
    ]

    # Keep a reference to the currently running response task so it can be
    # cancelled cleanly if the user presses Ctrl+C.
    current_task = None

    while True:
        try:
            # Read a new prompt from the terminal.
            user_input = input("\n> ").strip()
        except KeyboardInterrupt:
            # Ignore Ctrl+C at the prompt itself and just show a fresh prompt.
            print("\n[Cancelled — back to prompt]")
            continue

        # Support a few common exit commands for convenience.
        if user_input.lower() in ("quit", "exit", "q"):
            print("Goodbye!")
            break

        # Skip empty submissions.
        if not user_input:
            continue

        async def run():
            # Print the streamed model output chunk by chunk on one line.
            async for chunk in call_llm(user_input, history):
                print(chunk, end="", flush=True)
            print()

        # Run the full request as a task so it can be cancelled independently of
        # the main input loop.
        current_task = asyncio.create_task(run())

        try:
            await current_task
        except (KeyboardInterrupt, asyncio.CancelledError):
            # If the user interrupts while the model or a tool is running,
            # cancel that task and wait for shutdown to finish cleanly.
            current_task.cancel()
            try:
                await current_task
            except asyncio.CancelledError:
                pass
            print("\n[Cancelled — back to prompt]\n")
        except Exception as e:
            # Catch unexpected errors so the CLI stays alive for the next prompt.
            print(f"\n[Error: {e}]")


if __name__ == "__main__":
    # Start the async command-line application.
    try :
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n[Force exit]")
