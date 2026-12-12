"""Unit tests for the code around the model. They run without the inference endpoint."""

import unittest
from types import SimpleNamespace
from typing import Optional

import agent
import tools


def _reply(name: Optional[str]) -> SimpleNamespace:
    """Return a stand-in for a model reply that calls the named tool, or no tool for None."""
    calls = None
    if name is not None:
        calls = [SimpleNamespace(id="call_1", function=SimpleNamespace(name=name, arguments="{}"))]

    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=calls))])


class _FakeClient(object):
    """Stand-in for the OpenAI client. It picks the given tool, then streams the given answer."""

    def __init__(self, pick: Optional[str], answer: str = "") -> None:
        self._pick = pick
        self._answer = answer
        self.requests = list()
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        # The agent extends the message list in place, so each request keeps its own copy.
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})

        if kwargs.get("stream", False):
            return [SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=x))]) for x in self._answer]

        return _reply(self._pick)


class AgentTestCase(unittest.TestCase):
    def test_picked_tool(self):
        self.assertEqual(agent.picked_tool(_reply("device_health")), "device_health")
        self.assertIsNone(agent.picked_tool(_reply(tools.OFF_TOPIC)))
        self.assertIsNone(agent.picked_tool(_reply("reboot")))

    def test_off_topic_question_makes_one_request(self):
        client = _FakeClient(pick=tools.OFF_TOPIC)
        name, answer = agent.run_turn(client=client, model="model", question="What is the capital of France?")

        self.assertIsNone(name)
        self.assertEqual(answer, agent.OFF_TOPIC_REPLY)
        self.assertEqual(len(client.requests), 1)

    def test_answer_request_extends_the_pick_request(self):
        client = _FakeClient(pick="troubleshooting_guide", answer="Run Disk Cleanup.")
        name, answer = agent.run_turn(
            client=client,
            model="model",
            question="The disk is almost full. What should I do?")

        self.assertEqual(name, "troubleshooting_guide")
        self.assertEqual(answer, "Run Disk Cleanup.")

        pick_request, answer_request = client.requests
        self.assertEqual(answer_request["tools"], pick_request["tools"])
        self.assertEqual(answer_request["messages"][:2], pick_request["messages"])
        self.assertTrue(answer_request["messages"][-1]["content"].startswith("Runbook section 'Disk almost full':"))

    def test_follow_up_searches_with_the_previous_question(self):
        client = _FakeClient(pick="troubleshooting_guide", answer="Restart the largest program.")
        agent.run_turn(
            client=client,
            model="model",
            question="How do I bring it down?",
            history=agent.remember(question="How much memory is in use?", answer="Memory: 61% used (normal)"))

        tool_result = client.requests[1]["messages"][-1]
        self.assertTrue(tool_result["content"].startswith("Runbook section 'High memory usage':"))


class ToolsTestCase(unittest.TestCase):
    def test_device_health(self):
        lines = tools.device_health().splitlines()

        for i, start in enumerate(("CPU usage: ", "Memory: ", "Disk ", "Uptime: ")):
            self.assertTrue(lines[i].startswith(start), lines[i])
        for line in lines[:3]:
            self.assertRegex(line, r"\d+% (used )?\((normal|high)\)")

    def test_guide_finds_the_section(self):
        cases = [
            ("The disk is almost full. What should I do?", "Disk almost full"),
            ("How do I fix high memory usage?", "High memory usage"),
            ("Why is my laptop so slow?", "High CPU or slow device"),
            ("The device is overheating. What should I check?", "Overheating"),
            ("The device will not connect to the network. How do I fix it?", "Device not connecting to the network"),
            ("What should I record during a routine health check?", "Routine health check")]

        for question, title in cases:
            with self.subTest(question=question):
                output = tools.troubleshooting_guide(question=question)
                self.assertTrue(output.startswith(f"Runbook section '{title}':"), output)


if __name__ == "__main__":
    unittest.main()
