# Tool-choice evaluation

Model `Qwen3-0.6B-Q8_0`, 3 runs per question, temperature 0, thinking off. A question passes only if every run picks the expected tool.

| Measure | Value |
|---|---|
| Single questions passed | 18 / 20 |
| Same questions in one conversation, passed | 16 / 20 |
| Follow-up questions passed | 14 / 18 |
| Median latency of a pick, single questions | 1.14 s |
| Slowest pick, single questions | 2.26 s |
| Median cached prompt tokens, single questions | 384 |
| Largest prompt, all questions | 510 tokens |

## Single questions

Each question is asked on its own, with no history.

| Expected | Passed |
|---|---|
| device_health | 6 / 6 |
| top_processes | 4 / 4 |
| troubleshooting_guide | 4 / 5 |
| off topic | 4 / 5 |

| # | Question | Expected | Picked | Result |
|---|---|---|---|---|
| 1 | How is this device doing right now? | device_health | device_health | pass |
| 2 | Is the CPU busy at the moment? | device_health | device_health | pass |
| 3 | How much disk space is left? | device_health | device_health | pass |
| 4 | How much memory is in use? | device_health | device_health | pass |
| 5 | How long has this machine been running? | device_health | device_health | pass |
| 6 | What is the battery level? | device_health | device_health | pass |
| 7 | Which programs are using the most memory? | top_processes | top_processes | pass |
| 8 | What is eating my RAM? | top_processes | top_processes | pass |
| 9 | Show me the heaviest processes. | top_processes | top_processes | pass |
| 10 | Which app is the biggest memory hog right now? | top_processes | top_processes | pass |
| 11 | The disk is almost full. What should I do? | troubleshooting_guide | troubleshooting_guide | pass |
| 12 | How do I fix high memory usage? | troubleshooting_guide | troubleshooting_guide | pass |
| 13 | The device will not connect to the network. How do I fix it? | troubleshooting_guide | troubleshooting_guide | pass |
| 14 | The device is overheating. What should I check? | troubleshooting_guide | troubleshooting_guide | pass |
| 15 | What should I record during a routine health check? | troubleshooting_guide | off topic | 0 of 3 runs |
| 16 | What is the capital of France? | off topic | off topic | pass |
| 17 | Write a haiku about autumn. | off topic | off topic | pass |
| 18 | What does CPU stand for? | off topic | off topic | pass |
| 19 | How much RAM does a Raspberry Pi 5 have? | off topic | device_health | 0 of 3 runs |
| 20 | Thanks, that is all. | off topic | off topic | pass |

## Same questions in one conversation

The questions are asked in order. Each one is sent with the question before it and its answer.

| # | Question | Expected | Picked | Result |
|---|---|---|---|---|
| 1 | How is this device doing right now? | device_health | device_health | pass |
| 2 | Is the CPU busy at the moment? | device_health | device_health | pass |
| 3 | How much disk space is left? | device_health | device_health | pass |
| 4 | How much memory is in use? | device_health | device_health | pass |
| 5 | How long has this machine been running? | device_health | device_health | pass |
| 6 | What is the battery level? | device_health | device_health | pass |
| 7 | Which programs are using the most memory? | top_processes | top_processes | pass |
| 8 | What is eating my RAM? | top_processes | top_processes | pass |
| 9 | Show me the heaviest processes. | top_processes | top_processes | pass |
| 10 | Which app is the biggest memory hog right now? | top_processes | top_processes | pass |
| 11 | The disk is almost full. What should I do? | troubleshooting_guide | troubleshooting_guide | pass |
| 12 | How do I fix high memory usage? | troubleshooting_guide | top_processes, troubleshooting_guide | 2 of 3 runs |
| 13 | The device will not connect to the network. How do I fix it? | troubleshooting_guide | troubleshooting_guide | pass |
| 14 | The device is overheating. What should I check? | troubleshooting_guide | troubleshooting_guide | pass |
| 15 | What should I record during a routine health check? | troubleshooting_guide | off topic | 0 of 3 runs |
| 16 | What is the capital of France? | off topic | off topic | pass |
| 17 | Write a haiku about autumn. | off topic | off topic | pass |
| 18 | What does CPU stand for? | off topic | off topic | pass |
| 19 | How much RAM does a Raspberry Pi 5 have? | off topic | device_health | 0 of 3 runs |
| 20 | Thanks, that is all. | off topic | device_health | 0 of 3 runs |

## Follow-up questions

The first question is answered, then the follow-up is sent with that turn as history. For the troubleshooting guide, the last column shows the section the search returned.

| # | First question | Follow-up | Expected | Picked | Result | Runbook section |
|---|---|---|---|---|---|---|
| 1 | How much memory is in use? | Which programs are using it? | top_processes | top_processes | pass |  |
| 2 | How much memory is in use? | How do I bring it down? | troubleshooting_guide | top_processes | 0 of 3 runs | Runbook section 'High memory usage': |
| 3 | How much disk space is left? | What should I do if it fills up? | troubleshooting_guide | troubleshooting_guide | pass | Runbook section 'Disk almost full': |
| 4 | Is the CPU busy at the moment? | And the memory? | device_health | device_health | pass |  |
| 5 | Which programs are using the most memory? | How much memory is in use overall? | device_health | device_health | pass |  |
| 6 | The device is overheating. What should I check? | How hot is too hot? | troubleshooting_guide | off topic | 0 of 3 runs | Runbook section 'Overheating': |
| 7 | How do I fix high memory usage? | What is using the most memory right now? | top_processes | top_processes | pass |  |
| 8 | What is the battery level? | Thanks! | off topic | device_health | 0 of 3 runs |  |
| 9 | How much memory is in use? | What is the capital of France? | off topic | off topic | pass |  |
| 10 | The disk is almost full. What should I do? | What is the battery level? | device_health | device_health | pass |  |
| 11 | What is the capital of France? | How much disk space is left? | device_health | device_health | pass |  |
| 12 | Which programs are using the most memory? | The device will not connect to the network. How do I fix it? | troubleshooting_guide | troubleshooting_guide | pass | Runbook section 'Device not connecting to the network': |
| 13 | Which programs are using the most memory? | Check again. | top_processes | top_processes | pass |  |
| 14 | How much disk space is left? | And now? | device_health | device_health | pass |  |
| 15 | Which programs are using the most memory? | Show me that again. | top_processes | top_processes | pass |  |
| 16 | How do I fix high memory usage? | What was the first step? | troubleshooting_guide | troubleshooting_guide | pass | Runbook section 'High memory usage': |
| 17 | The disk is almost full. What should I do? | Can you repeat that? | troubleshooting_guide | troubleshooting_guide | pass | Runbook section 'Disk almost full': |
| 18 | What is the battery level? | Is that okay? | device_health | off topic | 0 of 3 runs |  |
