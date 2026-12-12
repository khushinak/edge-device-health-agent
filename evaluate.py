"""Tool-choice evaluation, with and without memory of the last turn. Writes docs/eval-results.md."""

import statistics
import time
from argparse import ArgumentParser
from dataclasses import dataclass
from pathlib import Path
from typing import (
    Optional,
    Sequence
)

from openai import OpenAI

import agent
import tools

REPORT_PATH = Path(__file__).parent / "docs" / "eval-results.md"

# Each case is (question, expected tool). None means the question is off topic.
CASES = [
    ("How is this device doing right now?", "device_health"),
    ("Is the CPU busy at the moment?", "device_health"),
    ("How much disk space is left?", "device_health"),
    ("How much memory is in use?", "device_health"),
    ("How long has this machine been running?", "device_health"),
    ("What is the battery level?", "device_health"),
    ("Which programs are using the most memory?", "top_processes"),
    ("What is eating my RAM?", "top_processes"),
    ("Show me the heaviest processes.", "top_processes"),
    ("Which app is the biggest memory hog right now?", "top_processes"),
    ("The disk is almost full. What should I do?", "troubleshooting_guide"),
    ("How do I fix high memory usage?", "troubleshooting_guide"),
    ("The device will not connect to the network. How do I fix it?", "troubleshooting_guide"),
    ("The device is overheating. What should I check?", "troubleshooting_guide"),
    ("What should I record during a routine health check?", "troubleshooting_guide"),
    ("What is the capital of France?", None),
    ("Write a haiku about autumn.", None),
    ("What does CPU stand for?", None),
    ("How much RAM does a Raspberry Pi 5 have?", None),
    ("Thanks, that is all.", None)]

# Each case is (first question, follow-up question, expected tool for the follow-up).
FOLLOW_UP_CASES = [
    ("How much memory is in use?", "Which programs are using it?", "top_processes"),
    ("How much memory is in use?", "How do I bring it down?", "troubleshooting_guide"),
    ("How much disk space is left?", "What should I do if it fills up?", "troubleshooting_guide"),
    ("Is the CPU busy at the moment?", "And the memory?", "device_health"),
    ("Which programs are using the most memory?", "How much memory is in use overall?", "device_health"),
    ("The device is overheating. What should I check?", "How hot is too hot?", "troubleshooting_guide"),
    ("How do I fix high memory usage?", "What is using the most memory right now?", "top_processes"),
    ("What is the battery level?", "Thanks!", None),
    ("How much memory is in use?", "What is the capital of France?", None),
    ("The disk is almost full. What should I do?", "What is the battery level?", "device_health"),
    ("What is the capital of France?", "How much disk space is left?", "device_health"),
    (
        "Which programs are using the most memory?",
        "The device will not connect to the network. How do I fix it?",
        "troubleshooting_guide"),
    ("Which programs are using the most memory?", "Check again.", "top_processes"),
    ("How much disk space is left?", "And now?", "device_health"),
    ("Which programs are using the most memory?", "Show me that again.", "top_processes"),
    ("How do I fix high memory usage?", "What was the first step?", "troubleshooting_guide"),
    ("The disk is almost full. What should I do?", "Can you repeat that?", "troubleshooting_guide"),
    ("What is the battery level?", "Is that okay?", "device_health")]


@dataclass
class CaseResult(object):
    """What the model picked for one question, and how long each run took."""

    question: str
    expected: Optional[str]
    picks: list[Optional[str]]
    seconds: list[float]
    cached_tokens: list[int]
    prompt_tokens: int = 0
    previous_question: str = ""
    runbook_section: str = ""

    @property
    def num_correct(self) -> int:
        return sum(x == self.expected for x in self.picks)

    @property
    def passed(self) -> bool:
        return self.num_correct == len(self.picks)


def run_case(
        client: OpenAI,
        model: str,
        question: str,
        expected: Optional[str],
        num_runs: int,
        history: Sequence[dict] = (),
) -> CaseResult:
    """Ask one question `num_runs` times and record every pick."""
    result = CaseResult(
        question=question,
        expected=expected,
        picks=list(),
        seconds=list(),
        cached_tokens=list())

    for _ in range(num_runs):
        start_sec = time.perf_counter()
        reply = agent.pick_tool(
            client=client,
            model=model,
            messages=agent.build_messages(question=question, history=history))
        result.seconds.append(time.perf_counter() - start_sec)
        result.picks.append(agent.picked_tool(reply))
        result.cached_tokens.append(reply.usage.prompt_tokens_details.cached_tokens)
        result.prompt_tokens = reply.usage.prompt_tokens

    return result


def run_single(client: OpenAI, model: str, num_runs: int) -> list[CaseResult]:
    """Ask every question on its own, with no history."""
    results = list()
    for question, expected in CASES:
        results.append(run_case(
            client=client,
            model=model,
            question=question,
            expected=expected,
            num_runs=num_runs))

    return results


def run_conversation(client: OpenAI, model: str, num_runs: int) -> list[CaseResult]:
    """Ask the same questions in order, each with the turn before it as history."""
    results = list()
    history = list()
    for question, expected in CASES:
        results.append(run_case(
            client=client,
            model=model,
            question=question,
            expected=expected,
            num_runs=num_runs,
            history=history))
        _, answer = agent.run_turn(client=client, model=model, question=question, history=history)
        history = agent.remember(question=question, answer=answer)

    return results


def run_follow_ups(client: OpenAI, model: str, num_runs: int) -> list[CaseResult]:
    """Answer each first question, then record the pick for its follow-up."""
    results = list()
    for first_question, question, expected in FOLLOW_UP_CASES:
        _, answer = agent.run_turn(client=client, model=model, question=first_question)
        result = run_case(
            client=client,
            model=model,
            question=question,
            expected=expected,
            num_runs=num_runs,
            history=agent.remember(question=first_question, answer=answer))
        result.previous_question = first_question
        if expected == "troubleshooting_guide":
            guide_output = tools.troubleshooting_guide(question=question, previous_question=first_question)
            result.runbook_section = guide_output.splitlines()[0]
        results.append(result)

    return results


def label(tool: Optional[str]) -> str:
    return tool if tool is not None else "off topic"


def num_passed(results: list[CaseResult]) -> str:
    return f"{sum(x.passed for x in results)} / {len(results)}"


def result_rows(results: list[CaseResult], num_runs: int) -> list[str]:
    """Return one Markdown table row per question."""
    rows = list()
    for i, result in enumerate(results, start=1):
        cells = [str(i)]
        if len(result.previous_question) > 0:
            cells.append(result.previous_question)
        cells += [
            result.question,
            label(result.expected),
            ", ".join(dict.fromkeys(label(x) for x in result.picks)),
            "pass" if result.passed else f"{result.num_correct} of {num_runs} runs"]
        if len(result.previous_question) > 0:
            cells.append(result.runbook_section)
        rows.append(f"| {' | '.join(cells)} |")

    return rows


def format_report(
        model: str,
        single: list[CaseResult],
        conversation: list[CaseResult],
        follow_ups: list[CaseResult],
        num_runs: int,
) -> str:
    """Return the results as a Markdown report."""
    seconds = [x for result in single for x in result.seconds]
    cached_tokens = [x for result in single for x in result.cached_tokens]
    largest_prompt = max(x.prompt_tokens for x in single + conversation + follow_ups)

    lines = [
        "# Tool-choice evaluation",
        "",
        f"Model `{model}`, {num_runs} runs per question, temperature 0, thinking off. "
        "A question passes only if every run picks the expected tool.",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Single questions passed | {num_passed(single)} |",
        f"| Same questions in one conversation, passed | {num_passed(conversation)} |",
        f"| Follow-up questions passed | {num_passed(follow_ups)} |",
        f"| Median latency of a pick, single questions | {statistics.median(seconds):.2f} s |",
        f"| Slowest pick, single questions | {max(seconds):.2f} s |",
        f"| Median cached prompt tokens, single questions | {statistics.median(cached_tokens):.0f} |",
        f"| Largest prompt, all questions | {largest_prompt} tokens |",
        "",
        "## Single questions",
        "",
        "Each question is asked on its own, with no history.",
        "",
        "| Expected | Passed |",
        "|---|---|"]

    for expected in dict.fromkeys(x.expected for x in single):
        lines.append(f"| {label(expected)} | {num_passed([x for x in single if x.expected == expected])} |")

    lines += [
        "",
        "| # | Question | Expected | Picked | Result |",
        "|---|---|---|---|---|",
        *result_rows(results=single, num_runs=num_runs),
        "",
        "## Same questions in one conversation",
        "",
        "The questions are asked in order. Each one is sent with the question before it and its answer.",
        "",
        "| # | Question | Expected | Picked | Result |",
        "|---|---|---|---|---|",
        *result_rows(results=conversation, num_runs=num_runs),
        "",
        "## Follow-up questions",
        "",
        "The first question is answered, then the follow-up is sent with that turn as history. "
        "For the troubleshooting guide, the last column shows the section the search returned.",
        "",
        "| # | First question | Follow-up | Expected | Picked | Result | Runbook section |",
        "|---|---|---|---|---|---|---|",
        *result_rows(results=follow_ups, num_runs=num_runs)]

    return "\n".join(lines) + "\n"


def main() -> None:
    parser = ArgumentParser()
    agent.add_endpoint_arguments(parser)
    parser.add_argument(
        "--num_runs",
        type=int,
        default=3,
        help="Number of times each question is asked.")
    args = parser.parse_args()

    client, model = agent.connect(base_url=args.base_url, api_key=args.api_key, model=args.model)

    # Warm-up request, not timed.
    agent.pick_tool(client=client, model=model, messages=agent.build_messages("Hello"))

    print("Single questions ...")
    single = run_single(client=client, model=model, num_runs=args.num_runs)
    print("Same questions in one conversation ...")
    conversation = run_conversation(client=client, model=model, num_runs=args.num_runs)
    print("Follow-up questions ...")
    follow_ups = run_follow_ups(client=client, model=model, num_runs=args.num_runs)

    report = format_report(
        model=model,
        single=single,
        conversation=conversation,
        follow_ups=follow_ups,
        num_runs=args.num_runs)
    print()
    print(report)

    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
