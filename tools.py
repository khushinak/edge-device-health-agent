"""Tools the agent can run on this device. Each one returns a short block of text."""

import datetime
import os
import re
import time
from pathlib import Path
from typing import Optional

import psutil

RUNBOOK_PATH = Path(__file__).with_name("runbook.md")

# Readings above these values are labelled "high". The runbook uses the same values.
CPU_HIGH_PERCENT = 90
MEMORY_HIGH_PERCENT = 90
DISK_HIGH_PERCENT = 85

# Words that are ignored when searching the runbook.
STOP_WORDS = frozenset(
    "the a an is are my i to do what how should can of on in it this that for and me why does with device".split())

# A runbook section is returned only if it matches the question at least this many times.
MIN_MATCHES = 2

# The tool the model picks when a question is not about this device.
OFF_TOPIC = "not_about_this_device"
TOOL_NAMES = ("device_health", "top_processes", "troubleshooting_guide")


def _gb(num_bytes: float) -> str:
    return f"{num_bytes / 2 ** 30:.1f} GB"


def _level(percent: float, high_percent: float) -> str:
    return "high" if percent > high_percent else "normal"


def device_health() -> str:
    """Return the current CPU, memory, disk, uptime, battery and temperature readings."""
    cpu_percent = psutil.cpu_percent(interval=0.1)
    memory = psutil.virtual_memory()
    # The Windows system drive, or "/" on other systems.
    system_drive = os.environ.get("SYSTEMDRIVE", "") + os.sep
    disk = psutil.disk_usage(system_drive)
    uptime = datetime.timedelta(seconds=int(time.time() - psutil.boot_time()))

    lines = [
        f"CPU usage: {cpu_percent:.0f}% ({_level(cpu_percent, CPU_HIGH_PERCENT)}) "
        f"across {psutil.cpu_count()} logical cores",
        f"Memory: {memory.percent:.0f}% used ({_level(memory.percent, MEMORY_HIGH_PERCENT)}), "
        f"{_gb(memory.used)} of {_gb(memory.total)}",
        f"Disk {system_drive}: {disk.percent:.0f}% used ({_level(disk.percent, DISK_HIGH_PERCENT)}), "
        f"{_gb(disk.free)} free of {_gb(disk.total)}",
        f"Uptime: {uptime}"]

    # Devices without a battery report None.
    battery = psutil.sensors_battery()
    if battery is not None:
        state = "plugged in" if battery.power_plugged else "on battery"
        lines.append(f"Battery: {battery.percent:.0f}% ({state})")

    # psutil reads temperature sensors on Linux only.
    read_temperatures = getattr(psutil, "sensors_temperatures", None)
    temperatures = read_temperatures() if read_temperatures is not None else dict()
    readings = [x.current for sensors in temperatures.values() for x in sensors]
    if len(readings) > 0:
        lines.append(f"Temperature: {max(readings):.0f} C")
    else:
        lines.append("Temperature: not available on this device")

    return "\n".join(lines)


def top_processes(limit: int = 5) -> str:
    """Return the processes that use the most memory."""
    processes = list()
    for process in psutil.process_iter(["pid", "name", "memory_info"]):
        # Processes that deny access report no memory information.
        if process.info["memory_info"] is not None:
            processes.append(process.info)

    processes.sort(key=lambda x: x["memory_info"].rss, reverse=True)

    lines = [f"Top {limit} processes by memory:"]
    for x in processes[:limit]:
        lines.append(f"- {x['name']} (pid {x['pid']}): {x['memory_info'].rss / 2 ** 20:.0f} MB RAM")

    return "\n".join(lines)


def _runbook_sections() -> list[tuple[str, str]]:
    """Return the runbook as (title, body) pairs, one per `##` heading."""
    text = RUNBOOK_PATH.read_text(encoding="utf-8")

    sections = list()
    for section in re.split(r"^## ", text, flags=re.MULTILINE)[1:]:
        title, _, body = section.partition("\n")
        sections.append((title.strip(), body.strip()))

    return sections


def _best_section(text: str) -> Optional[tuple[str, str]]:
    """Return the runbook section that shares the most words with the text, or None."""
    words = {x for x in re.findall(r"[a-z]+", text.lower()) if x not in STOP_WORDS}

    best_section = None
    best_score = 0
    for title, body in _runbook_sections():
        # The title is included twice, so a match in it counts double.
        searchable = f"{title} {title} {body}".lower()
        score = sum(searchable.count(x) for x in words)
        if score > best_score:
            best_section = (title, body)
            best_score = score

    return best_section if best_score >= MIN_MATCHES else None


def troubleshooting_guide(question: str, previous_question: str = "") -> str:
    """Return the runbook section that best matches the question."""
    section = _best_section(question)

    # A follow-up such as "how do I bring it down?" is searched together with the question before it.
    if section is None and len(previous_question) > 0:
        section = _best_section(f"{previous_question} {question}")

    if section is None:
        return "No runbook section matched this question."

    title, body = section
    return f"Runbook section '{title}':\n{body}"


def _tool_spec(name: str, description: str) -> dict:
    """Return the definition of a tool that takes no arguments, in the OpenAI tools format."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": {}}}}


TOOL_SPECS = [
    _tool_spec(
        name="device_health",
        description="Live readings from this device right now: CPU usage, memory used, disk space, uptime, battery."),
    _tool_spec(
        name="top_processes",
        description="The programs using the most memory on this device right now."),
    _tool_spec(
        name="troubleshooting_guide",
        description=(
            "Maintenance runbook for this device. Use for 'how do I fix', 'what should I do' and 'what should I "
            "check' questions. Covers: " + ", ".join(title for title, _ in _runbook_sections()) + ".")),
    _tool_spec(
        name=OFF_TOPIC,
        description="Anything else: general knowledge, other devices or products, small talk.")]


def run(name: str, question: str, previous_question: str = "") -> str:
    """Run a tool by name. Only the troubleshooting guide uses the questions."""
    if name == "device_health":
        return device_health()
    elif name == "top_processes":
        return top_processes()
    elif name == "troubleshooting_guide":
        return troubleshooting_guide(question=question, previous_question=previous_question)
    else:
        raise ValueError(f"Unknown tool `{name}`.")
