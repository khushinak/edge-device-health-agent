"""Probe of the mimOE inference endpoint. Runs a set of checks and writes docs/probe-results.md."""

import datetime
import json
import platform
import sys
import time
from argparse import ArgumentParser
from dataclasses import dataclass
from pathlib import Path
from typing import (
    Any,
    Optional
)
from urllib.parse import urlsplit

import httpx
import psutil

import agent

REPORT_PATH = Path(__file__).parent / "docs" / "probe-results.md"

TEMPLATE_TOKENS = ("<|im_start|>", "<|im_end|>", "<|endoftext|>")

MESSAGES = [
    {"role": "system", "content": "You are a concise assistant."},
    {"role": "user", "content": "In one sentence, what is edge computing?"}]

TIME_TOOL = {
    "type": "function",
    "function": {
        "name": "get_time",
        "description": "Get the current local time.",
        "parameters": {"type": "object", "properties": {}}}}


@dataclass
class Finding(object):
    """One row of the report."""

    check: str
    result: str
    # Model text, scanned at the end for chat-template tokens.
    output: str = ""
    # Full response, printed under "Raw responses".
    raw: Optional[Any] = None


@dataclass
class StreamResult(object):
    """What one streamed reply looked like from the client side."""

    status: int
    text: str = ""
    num_chunks: int = 0
    first_text_sec: Optional[float] = None
    total_sec: float = 0.0
    saw_done: bool = False
    usage: Optional[dict] = None


def chat_body(model: str, **overrides: Any) -> dict:
    """Return a small chat request. Keyword arguments override its fields."""
    return {
        "model": model,
        "messages": MESSAGES,
        "temperature": 0,
        "max_tokens": 60,
        "enable_thinking": False,
        **overrides}


def post_chat(http: httpx.Client, payload: dict) -> tuple[int, dict, float]:
    """Send a chat request and return the HTTP status, the body and the seconds it took."""
    start_sec = time.perf_counter()
    response = http.post("/chat/completions", json=payload)
    seconds = time.perf_counter() - start_sec

    try:
        body = response.json()
    except ValueError:
        body = {"non_json_body": response.text}

    return response.status_code, body, seconds


def first_choice(body: dict) -> dict:
    return (body.get("choices") or [{}])[0]


def reply_text(body: dict) -> str:
    """Return the assistant's text from a chat response, or an empty string if there is none."""
    return (first_choice(body).get("message") or {}).get("content") or ""


def stream_chat(http: httpx.Client, payload: dict) -> StreamResult:
    """Stream one reply and time it on the client side."""
    start_sec = time.perf_counter()

    with http.stream("POST", "/chat/completions", json=payload) as response:
        result = StreamResult(status=response.status_code)
        if response.status_code != 200:
            return result

        for line in response.iter_lines():
            if not line.startswith("data:"):
                continue

            data = line.removeprefix("data:").strip()
            if data == "[DONE]":
                result.saw_done = True
                break

            event = json.loads(data)
            result.usage = event.get("usage") or result.usage
            for choice in event.get("choices", list()):
                piece = (choice.get("delta") or {}).get("content") or ""
                if len(piece) == 0:
                    continue

                if result.first_text_sec is None:
                    result.first_text_sec = time.perf_counter() - start_sec
                result.text += piece
                result.num_chunks += 1

    result.total_sec = time.perf_counter() - start_sec
    return result


def check_auth(base_url: str, model: str) -> Finding:
    """Check which calls need the API key and how a wrong key is reported."""
    chat_url = f"{base_url}/chat/completions"
    payload = chat_body(model, max_tokens=1)

    models_no_key = httpx.get(f"{base_url}/models", timeout=10)
    chat_no_key = httpx.post(chat_url, json=payload, timeout=60)
    chat_wrong_key = httpx.post(
        chat_url,
        json=payload,
        headers={"Authorization": "Bearer wrong-key"},
        timeout=60)

    return Finding(
        check="Authentication",
        result=(
            f"`GET /models` without a key: HTTP {models_no_key.status_code}. "
            f"Chat without a key: HTTP {chat_no_key.status_code}. "
            f"Chat with a wrong key: HTTP {chat_wrong_key.status_code}."))


def check_host_names(base_url: str) -> list[Finding]:
    """Compare the time to connect through `localhost` and through `127.0.0.1`."""
    url = urlsplit(base_url)
    if url.hostname not in ("localhost", "127.0.0.1"):
        return list()

    def fastest_connect_ms(host: str) -> float:
        target = f"{url.scheme}://{host}:{url.port}{url.path}/models"

        timings = list()
        for _ in range(3):
            start_sec = time.perf_counter()
            httpx.get(target, timeout=10)
            timings.append(time.perf_counter() - start_sec)

        return min(timings) * 1000

    localhost_ms = fastest_connect_ms("localhost")
    loopback_ms = fastest_connect_ms("127.0.0.1")

    return [Finding(
        check="Host name",
        result=f"New connection via `localhost`: {localhost_ms:.0f} ms. Via `127.0.0.1`: {loopback_ms:.0f} ms.")]


def check_repeat(http: httpx.Client, model: str, first: dict, first_sec: float) -> list[Finding]:
    """Send the first request again and compare timing, usage and wording."""
    _, second, second_sec = post_chat(http, chat_body(model))
    is_same_text = reply_text(first) == reply_text(second)

    return [
        Finding(
            check="Non-streaming chat",
            result=f"First call {first_sec:.2f} s, same call again {second_sec:.2f} s.",
            output=reply_text(second),
            raw=second),
        Finding(
            check="`usage` fields",
            result=f"`{json.dumps(second.get('usage'))}`"),
        Finding(
            check="`temperature: 0`",
            result=f"Two identical requests returned {'the same' if is_same_text else 'different'} text.")]


def check_streaming(http: httpx.Client, model: str) -> Finding:
    """Time a streamed reply and check for the `[DONE]` marker and usage."""
    note = ""
    result = stream_chat(http, chat_body(model, stream=True, stream_options={"include_usage": True}))
    if result.status != 200:
        note = f" `stream_options` was rejected with HTTP {result.status}."
        result = stream_chat(http, chat_body(model, stream=True))

    if result.first_text_sec is None:
        return Finding(check="Streaming", result=f"No text arrived (HTTP {result.status}).{note}")

    chunks_per_sec = result.num_chunks / max(result.total_sec - result.first_text_sec, 1e-6)
    usage = f"`{json.dumps(result.usage)}`" if result.usage is not None else "none"

    return Finding(
        check="Streaming",
        result=(
            f"First text after {result.first_text_sec:.2f} s; {result.num_chunks} chunks in "
            f"{result.total_sec:.2f} s total, about {chunks_per_sec:.0f} chunks/s once started. "
            f"`[DONE]` marker: {'yes' if result.saw_done else 'no'}. "
            f"Usage in the stream: {usage}.{note}"),
        output=result.text)


def check_max_tokens(http: httpx.Client, model: str) -> Finding:
    """Check that `max_tokens` limits the reply."""
    _, body, _ = post_chat(http, chat_body(model, max_tokens=5))
    num_tokens = (body.get("usage") or {}).get("completion_tokens")
    finish_reason = first_choice(body).get("finish_reason")

    return Finding(
        check="`max_tokens: 5`",
        result=f"{num_tokens} completion tokens, `finish_reason: {finish_reason}`.",
        output=reply_text(body))


def check_stop(http: httpx.Client, model: str) -> Finding:
    """Check whether a stop sequence ends the reply."""
    question = "Write the numbers 1 to 10 separated by commas."
    _, body, _ = post_chat(http, chat_body(model, messages=[{"role": "user", "content": question}], stop=["5"]))
    text = reply_text(body)

    return Finding(
        check='`stop: ["5"]`',
        result=f"Counting to 10 returned `{text.strip()}`.",
        output=text)


def check_tools(http: httpx.Client, model: str) -> Finding:
    """Offer one tool and check whether a structured tool call comes back."""
    question = "What time is it right now?"
    status, body, _ = post_chat(
        http,
        chat_body(model, messages=[{"role": "user", "content": question}], tools=[TIME_TOOL]))

    tool_calls = (first_choice(body).get("message") or {}).get("tool_calls")
    if tool_calls:
        result = f"Structured `tool_calls` returned: `{json.dumps(tool_calls)}`."
    else:
        result = f"No `tool_calls` (HTTP {status}); see the raw response below."

    return Finding(check="Tool calling", result=result, output=reply_text(body), raw=body)


def check_thinking(http: httpx.Client, model: str) -> Finding:
    """Send the same request with reasoning switched off, then on."""
    parts = list()
    body = dict()

    for is_enabled in (False, True):
        _, body, seconds = post_chat(http, chat_body(model, enable_thinking=is_enabled, max_tokens=300))
        choice = first_choice(body)
        reasoning = (choice.get("message") or {}).get("reasoning_content") or ""
        num_tokens = (body.get("usage") or {}).get("completion_tokens")
        parts.append(
            f"`enable_thinking: {str(is_enabled).lower()}` took {seconds:.2f} s for {num_tokens} completion tokens "
            f"({len(reasoning)} characters of `reasoning_content`, {len(reply_text(body))} of answer, "
            f"`finish_reason: {choice.get('finish_reason')}`)")

    return Finding(check="Thinking mode", result="; ".join(parts) + ".", raw=body)


def check_template_tokens(findings: list[Finding]) -> Finding:
    """Look for chat-template tokens that leaked into any model output."""
    leaked = [x for x in TEMPLATE_TOKENS if any(x in finding.output for finding in findings)]

    return Finding(
        check="Chat-template tokens in output",
        result=", ".join(f"`{x}`" for x in leaked) if len(leaked) > 0 else "None seen.")


def cpu_name() -> str:
    """Return the name of the processor."""
    if sys.platform != "win32":
        return platform.processor() or platform.machine()

    # This module exists only on Windows.
    import winreg

    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
        return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()


def runtime_version(base_url: str) -> str:
    """Return the mimOE runtime version, read from its JSON-RPC health call."""
    url = urlsplit(base_url)
    response = httpx.post(
        f"{url.scheme}://{url.netloc}/jsonrpc/v1",
        json={"jsonrpc": "2.0", "method": "getMe", "id": 1},
        timeout=10)

    return response.json().get("result", dict()).get("version", "unknown")


def write_report(findings: list[Finding], base_url: str, model: str) -> None:
    """Write the findings as a Markdown table, followed by the raw responses."""
    ram_gb = psutil.virtual_memory().total / 2 ** 30

    lines = [
        "# mimOE endpoint probe results",
        "",
        f"Generated by `probe.py` on {datetime.date.today().isoformat()}.",
        "",
        f"- **Machine:** {platform.system()} {platform.release()} ({platform.version()}), {cpu_name()}, "
        f"{ram_gb:.0f} GB RAM",
        f"- **mimOE runtime:** {runtime_version(base_url)}",
        f"- **Endpoint:** `{base_url}`",
        f"- **Model:** `{model}`",
        "",
        "| Check | What happened |",
        "|---|---|"]

    for finding in findings:
        result = finding.result.replace("|", "\\|")
        lines.append(f"| {finding.check} | {result} |")

    lines += ["", "## Raw responses"]
    for finding in findings:
        if finding.raw is not None:
            lines += ["", f"### {finding.check}", "", "```json", json.dumps(finding.raw, indent=2), "```"]

    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = ArgumentParser()
    agent.add_endpoint_arguments(parser)
    args = parser.parse_args()

    base_url = args.base_url
    http = httpx.Client(base_url=base_url, headers={"Authorization": f"Bearer {args.api_key}"}, timeout=120)

    try:
        listing = http.get("/models").json()
    except httpx.ConnectError:
        print(f"Could not connect to {base_url}. Is mimOE Studio running?")
        return

    model_ids = [x["id"] for x in listing.get("data", list())]
    if len(model_ids) == 0:
        print("The endpoint is up but lists no models. Load one in mimOE Studio, then run this again.")
        return

    model = args.model if args.model is not None else model_ids[0]

    print(f"Probing {base_url} with model {model} ...")
    status, first, first_sec = post_chat(http, chat_body(model))
    if status != 200:
        print(f"The first chat request failed with HTTP {status}: {first}")
        print("For 401 or 403, check --api_key against the API panel of mimOE Studio.")
        return

    findings = [
        Finding(check="Models listed", result=", ".join(f"`{x}`" for x in model_ids), raw=listing),
        check_auth(base_url=base_url, model=model),
        *check_host_names(base_url),
        *check_repeat(http=http, model=model, first=first, first_sec=first_sec),
        check_streaming(http=http, model=model),
        check_max_tokens(http=http, model=model),
        check_stop(http=http, model=model),
        check_tools(http=http, model=model),
        check_thinking(http=http, model=model)]
    findings.append(check_template_tokens(findings))

    write_report(findings=findings, base_url=base_url, model=model)

    for finding in findings:
        print(f"- {finding.check}: {finding.result}")
    print()
    print(f"Wrote {REPORT_PATH.relative_to(Path(__file__).parent)}")


if __name__ == "__main__":
    main()
