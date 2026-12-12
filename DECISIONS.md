# Decisions

Measured on a Windows 11 laptop: Intel Core i7-1185G7 (4 cores, 8 threads),
16 GB RAM, mimOE Studio 1.0.39.

## Model: Qwen3 0.6B at Q8_0, on CPU

The task is small: pick one of four tools, then write a short answer from the
tool's result. A sub-1B model handles it. It chose the right tool for 18 of 20
test questions and decodes at about 35 tokens/s on this CPU. The integrated
GPU was slower with the same model, at 21 to 23 tokens/s.

I call the endpoint directly through the OpenAI SDK. A turn is two requests,
so there is nothing for a framework to manage, and the prompt stays small.

## Memory use

The model file is 633 MB. While the agent runs, the mimOE worker process uses
between 1.1 and 2.9 GB of RAM and keeps about 3 of the 8 logical cores busy
while it answers. That leaves most of a 16 GB laptop free. On a device with less memory I would
choose a lower-bit quantization and measure what it costs in accuracy.

## Context size: 1,024 tokens

Studio's default is 32,768. The runtime reserves memory for the whole context
when the model loads, so a smaller context saves memory. At the default, the
model failed to load on the GPU because that allocation failed. The largest
turn in my tests was 743 tokens, prompt and answer together, so 1,024 is
enough.

## Prompt caching

The endpoint reuses the part of a prompt that matches the previous request.
Every request therefore starts with the same text: the system prompt and the
four tool definitions. The question and the tool result come after it.

The same request took 2.50 s with almost nothing cached and 0.73 s with the
prefix cached. For a single question, 364 to 384 of at most 393 prompt tokens
came from the cache. The answer request extends the tool-choice request, so it
reuses the same prefix.

## Conversation memory: the previous turn only

The agent sends the previous question and answer along with the new question.
That makes follow-ups such as "Check again." work: 14 of 18 follow-up
questions went to the right tool.

I kept it to one turn because history has a cost. It changes every turn, so it
cannot be cached, and the tool-choice request took 1.84 s with it, up from
1.25 s. It also distracts a small model: the 20 standalone questions passed 18
on their own and 16 when asked one after another. Each turn adds up to about
120 tokens to a 1,024-token context.

## Latency

The first token of the answer arrives after 2.2 to 2.5 s and a
complete turn takes 3.1 to 5.6 s. What keeps it there:

- The cached prefix, described above.
- A warm-up request at startup, so the first question does not pay for an
  empty cache (2.0 to 2.2 s, against 0.9 s once cached).
- Thinking mode off. The same question took 0.97 s with it off and 8.00 s with
  it on.
- A streamed answer, capped at 150 tokens.
- A fixed reply for off-topic questions, with no second request.

The tool choice is forced with `tool_choice: "required"`. With `"auto"` the
model answered from its own knowledge and passed 8 of 20 questions.
