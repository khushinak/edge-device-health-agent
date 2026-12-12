"""Device health assistant that runs on a local mimOE inference endpoint."""

import sys
import time
from argparse import ArgumentParser
from typing import (
    Iterator,
    Optional,
    Sequence
)

from openai import (
    APIConnectionError,
    APIStatusError,
    OpenAI
)
from openai.types.chat import ChatCompletion

import tools

DEFAULT_BASE_URL = "http://127.0.0.1:8083/mimik-ai/openai/v1"
DEFAULT_API_KEY = "1234"

MAX_PICK_TOKENS = 60
MAX_ANSWER_TOKENS = 150

SYSTEM_PROMPT = (
    "You are a device health assistant running on this device. You cannot see the device yourself, so never guess "
    "its state: pick exactly one tool for every message.")

# Appended to every tool result.
ANSWER_INSTRUCTION = (
    "Answer the question briefly, using only the result above. Copy numbers and commands exactly.")

OFF_TOPIC_REPLY = (
    "I can only help with this device: its current health, the programs using the most memory, "
    "or how to fix a problem with it.")


def add_endpoint_arguments(parser: ArgumentParser) -> None:
    """Add the endpoint options shared by the scripts in this project."""
    parser.add_argument(
        "--base_url",
        default=DEFAULT_BASE_URL,
        help="Base URL of the mimOE inference endpoint, as shown in the API panel of mimOE Studio.")
    parser.add_argument(
        "--api_key",
        default=DEFAULT_API_KEY,
        help="API key of the mimOE inference endpoint, as shown in the API panel of mimOE Studio.")
    parser.add_argument(
        "--model",
        help="ID of the model to use. Default is the first model the endpoint lists.")


def connect(base_url: str, api_key: str, model: Optional[str] = None) -> tuple[OpenAI, str]:
    """Return a client and the model to use, or exit with a message if mimOE is not ready."""
    client = OpenAI(base_url=base_url, api_key=api_key)

    try:
        listed = [x.id for x in client.models.list()]
    except APIConnectionError:
        sys.exit(f"No answer from {base_url}. Is mimOE Studio running?")

    if len(listed) == 0:
        sys.exit("mimOE is running but lists no models. Load one in mimOE Studio.")

    return client, model if model is not None else listed[0]


def build_messages(question: str, history: Sequence[dict] = ()) -> list[dict]:
    """Return the system prompt, the previous turn if there is one, and the question."""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        *history,
        {"role": "user", "content": question}]


def remember(question: str, answer: str) -> list[dict]:
    """Return a finished turn as the history for the next question."""
    return [
        {"role": "user", "content": question},
        {"role": "assistant", "content": answer}]


def pick_tool(client: OpenAI, model: str, messages: list[dict]) -> ChatCompletion:
    """Ask the model which tool fits the question. The reply is always a tool call."""
    return client.chat.completions.create(
        model=model,
        messages=messages,
        tools=tools.TOOL_SPECS,
        tool_choice="required",
        temperature=0,
        max_tokens=MAX_PICK_TOKENS,
        # Turns off the reasoning mode of Qwen3 models.
        extra_body={"enable_thinking": False})


def picked_tool(reply: ChatCompletion) -> Optional[str]:
    """Return the name of the picked tool, or None if the question is off topic."""
    calls = reply.choices[0].message.tool_calls
    if not calls:
        return None

    name = calls[0].function.name
    return name if name in tools.TOOL_NAMES else None


def tool_messages(reply: ChatCompletion, output: str) -> list[dict]:
    """Return the tool call and its result as the messages that follow the question."""
    call = reply.choices[0].message.tool_calls[0]
    return [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{
                "id": call.id,
                "type": "function",
                "function": {"name": call.function.name, "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": call.id, "content": f"{output}\n\n{ANSWER_INSTRUCTION}"}]


def stream_answer(client: OpenAI, model: str, messages: list[dict]) -> Iterator[str]:
    """Yield the answer piece by piece as the model writes it."""
    stream = client.chat.completions.create(
        model=model,
        messages=messages,
        tools=tools.TOOL_SPECS,
        tool_choice="auto",
        temperature=0,
        max_tokens=MAX_ANSWER_TOKENS,
        stream=True,
        extra_body={"enable_thinking": False})

    for chunk in stream:
        if len(chunk.choices) > 0 and chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content


def respond(
        client: OpenAI,
        model: str,
        question: str,
        history: Sequence[dict] = (),
) -> tuple[Optional[str], str, Iterator[str]]:
    """Start one turn. Return the picked tool, its output and the streamed answer."""
    messages = build_messages(question=question, history=history)
    reply = pick_tool(client=client, model=model, messages=messages)
    name = picked_tool(reply)
    if name is None:
        return None, OFF_TOPIC_REPLY, iter(())

    previous_question = history[0]["content"] if len(history) > 0 else ""
    output = tools.run(name=name, question=question, previous_question=previous_question)
    messages += tool_messages(reply=reply, output=output)
    return name, output, stream_answer(client=client, model=model, messages=messages)


def run_turn(client: OpenAI, model: str, question: str, history: Sequence[dict] = ()) -> tuple[Optional[str], str]:
    """Run one turn without printing. Return the picked tool and the full answer."""
    name, output, chunks = respond(client=client, model=model, question=question, history=history)
    answer = "".join(chunks)
    return name, answer if len(answer) > 0 else output


def print_turn(client: OpenAI, model: str, question: str, history: Sequence[dict] = ()) -> str:
    """Print the picked tool, the answer as it arrives and the timings. Return the answer."""
    start_sec = time.perf_counter()
    name, output, chunks = respond(client=client, model=model, question=question, history=history)
    print(f"[{name if name is not None else 'off topic'}]")

    answer = ""
    first_token_sec = None
    for chunk in chunks:
        if first_token_sec is None:
            first_token_sec = time.perf_counter() - start_sec
        print(chunk, end="", flush=True)
        answer += chunk

    # Nothing was streamed: print the fixed reply or the tool output as is.
    if first_token_sec is None:
        first_token_sec = time.perf_counter() - start_sec
        print(output, end="")
        answer = output

    print()
    print(f"[first token {first_token_sec:.2f} s | total {time.perf_counter() - start_sec:.2f} s]")

    return answer


def main() -> None:
    parser = ArgumentParser()
    add_endpoint_arguments(parser)
    parser.add_argument(
        "--question",
        help="Ask one question and exit instead of starting a chat.")
    args = parser.parse_args()

    client, model = connect(base_url=args.base_url, api_key=args.api_key, model=args.model)

    # Warm-up request. It also confirms that the key is accepted and the model is loaded.
    try:
        pick_tool(client=client, model=model, messages=build_messages("Hello"))
    except APIStatusError as e:
        print(f"mimOE returned HTTP {e.status_code} for `{model}`. Check --api_key and that the model is loaded.")
        return

    print(f"[OK] mimOE inference endpoint [{args.base_url}] [{model}]")

    if args.question is not None:
        print_turn(client=client, model=model, question=args.question)
        return

    print("Ask about this device. Press Ctrl+C to exit.")

    # Only the last turn is kept as history.
    history = list()

    try:
        while True:
            question = input("\n> ").strip()
            if len(question) > 0:
                answer = print_turn(client=client, model=model, question=question, history=history)
                history = remember(question=question, answer=answer)

    except (KeyboardInterrupt, EOFError):
        print()


if __name__ == "__main__":
    main()
