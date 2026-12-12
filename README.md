# Edge Device Health Agent

Ask questions about the device you are on and get answers from a model running locally in mimOE.

This agent reads live CPU, memory, disk, uptime and battery values, lists the programs using the most memory, and looks
up fixes in a local runbook. It talks only to mimOE's local OpenAI-compatible inference endpoint, so questions, device
readings and answers stay on the device. It also works with Wi-Fi turned off.

![The agent answering in a terminal](docs/agent-chat.png)

## Components

- [mimOE Studio](https://developer.mimik.com/) and its local inference endpoint
- `Qwen3-0.6B-GGUF` (Q8_0), pulled from the Studio catalog
- [OpenAI Python SDK](https://github.com/openai/openai-python), used for direct API calls (the "BYO Framework" path)
- [psutil](https://github.com/giampaolo/psutil) for the device readings

## Compatibility

- Tested on Windows 11 (x86_64) with mimOE Studio 1.0.39.
- Python 3.12

## Usage

These instructions assume your current working directory is the root of this repository.

### 1. Load the Model

In mimOE Studio, open the Models page, pull `Qwen3-0.6B-GGUF` (Q8_0) and load it. I loaded it on CPU with a context
size of 1,024.

### 2. Create a Virtual Environment

```console
python -m venv .venv
```

### 3. Activate the Virtual Environment

```console
.venv\Scripts\activate
```

### 4. Install Dependencies

```console
pip install -r requirements.txt
```

### 5. Run the Agent

```console
python agent.py
```

To ask one question and exit:

```console
python agent.py --question "How much memory is in use?"
```

By default, the agent uses the base URL and API key that the API panel in mimOE Studio showed on my install. If yours
differ, provide them with:

```console
python agent.py --base_url ${BASE_URL} --api_key ${API_KEY}
```

### 6. View All Options

```console
python agent.py --help
```

## How It Works

1. One request asks the model to choose a tool: `device_health`, `top_processes`, `troubleshooting_guide`, or
   `not_about_this_device`.
2. The chosen tool runs in Python and returns a short block of text.
3. A second request extends the first with the tool's result, and the answer is streamed.

An off-topic question gets a fixed reply after step 1. The previous question and answer are sent with the next
question, so follow-ups work.

The reasons behind the model, context size, prompt caching, conversation memory and latency choices are in
[DECISIONS.md](DECISIONS.md), with the measurements.

## Building on mimOE

mimOE made this a short project. These are the things that made it easy.

- **Existing code just works.** The endpoint is OpenAI-compatible, so the standard OpenAI SDK connected with one changed
  line, the `base_url`. Tool calling worked the same way it does against a cloud API.
- **Studio removes the setup work.** I pulled the model from the catalog, loaded it and copied the URL, key and a
  working example from the API panel, all without leaving the app.
- **Performance is visible without extra tooling.** Every response reports time to first token, tokens per second and
  how much of the prompt came from the cache. Every measurement in this repo comes from those fields.
- **Prompt caching is automatic.** I only had to keep the start of the prompt the same, and repeat requests dropped from
  2.50 s to 0.73 s.
- **Tuning for the device is a setting.** Context size and CPU or GPU are switches per model in Studio, so fitting the
  model to this laptop took minutes.
- **Tracing is built in.** Pointing the same code at the traceable address made every request show up in Studio's trace
  view, with its prompt, tokens and timing.

**Suggestions**

- A message on the Models page when a model fails to load. Mine did not load at the default context size, and the
  reason (not enough memory for that context) was only in the runtime log.
- A default context size based on the device's memory.
- A note in the API panel on which request parameters are supported. `stop` and `response_format` were accepted but had
  no effect.
- A small model preinstalled, so the first request works straight after install.

## Files

| File | Purpose |
|---|---|
| [agent.py](agent.py) | The agent: tool choice, answer, memory of the previous turn, chat loop. |
| [tools.py](tools.py) | The tools and their definitions. |
| [runbook.md](runbook.md) | The troubleshooting text that the guide tool searches. |
| [evaluate.py](evaluate.py) | Tool-choice evaluation. Writes [docs/eval-results.md](docs/eval-results.md). |
| [probe.py](probe.py) | Checks what the endpoint supports. Writes [docs/probe-results.md](docs/probe-results.md). |
| [test_agent.py](test_agent.py) | Unit tests. Run with `python -m unittest`; no endpoint needed. |

## Results

Measured on an Intel Core i7-1185G7 with 16 GB RAM, model on CPU.

| Measure | Result |
|---|---|
| Tool choice, 20 standalone questions | 18 / 20 |
| Tool choice, the same 20 as one conversation | 16 / 20 |
| Tool choice, 18 follow-up questions | 14 / 18 |
| Time to the first token of the answer | 2.2 to 2.5 s |
| Complete turn | 3.1 to 5.6 s |
| Decode speed | about 35 tokens/s |
| Model file | 633 MB |
| RAM used by the mimOE worker process while answering | 1.1 to 2.9 GB of 16 GB |
| CPU cores busy while answering | about 3 of 8 logical cores (peak 3.8) |
| Largest turn, prompt plus answer | 743 of 1,024 context tokens |

A question passes only if all three runs choose the expected tool.

## Limits

- The prompt was tuned on the 20 standalone questions, so 18 of 20 is an upper estimate.
- When a tool's result lacks what was asked, the model answers from the nearest data. "Which program is using the most
  CPU?" names the top program by memory.
- The runbook's commands are Windows commands.

## mimOE Studio

The model loaded on the Models page:

![Models page](docs/studio-models.png)

The API panel:

![API panel](docs/studio-api.png)

The agent's requests in the trace view, sent through the traceable address:

![Traces](docs/studio-traces.png)
