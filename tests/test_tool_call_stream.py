#!/usr/bin/env python3
"""Regression tests for the streaming tool-call guard in shifter-780m-serve.py.

The vendored serve.py once carried a corrupted guard in _generate_stream: the
marker it looked for was the thinking-end marker instead of the tool-call
wrapper, so the condition could never be true and Qwen4 tool-call XML leaked
into delta.content on both /v1/chat/completions and /v1/responses (the guard
lives in the shared generation core behind both endpoints).

These tests drive the real _generate_stream through the chat-completions
endpoint with a model that emits a tool call, and assert the XML never reaches
content while the call is still reported via delta.tool_calls. They fail on the
corrupted guard and pass on the restored one.

The tool-call XML is assembled from chr() pieces so this file never contains
the literal marker tags -- they are the very strings under test, and literal
tags are easy to corrupt in transit.

The module-stub / serve-loader / stream_model / make_handler harness is reused
from tests/test_responses_api.py.

Run with:  python3 -m unittest tests.test_tool_call_stream   (or -v)
"""

import json
import re
import unittest

from tests.test_responses_api import make_handler, stream_model

_LT, _GT = chr(60), chr(62)


def _tag(name):
    return _LT + name + _GT


def qwen_tool_call(name, param_name, param_value):
    """A Qwen4-format tool-call block, laid out the way the engine emits it.

    The structure matches serve.py's TOOL_RE / PARAM_RE: a tool_call wrapper
    tag, a function tag carrying the name, one parameter tag per argument, and
    the matching closing tags.
    """
    return "\n".join([
        _tag("tool_call"),
        _tag("function=" + name),
        _tag("parameter=" + param_name),
        param_value,
        _tag("/parameter"),
        _tag("/function"),
        _tag("/tool_call"),
    ])


TOOL_OPEN = _tag("tool_call")    # tool-call wrapper opening tag
FUNC_OPEN = _LT + "function="    # function-tag opening tag


def tool_call_only_run(*a, **k):
    """Engine run that emits nothing but a tool call."""
    yield qwen_tool_call("get_weather", "city", "Paris"), "stop"


def content_then_tool_call_run(*a, **k):
    """Engine run that emits a short answer, then a tool call."""
    yield "Let me check the weather. ", None
    yield qwen_tool_call("get_weather", "city", "Paris"), "stop"


TOOLS = [{"type": "function", "function": {
    "name": "get_weather",
    "parameters": {"type": "object", "properties": {"city": {"type": "string"}}}}}]


def parse_chat_sse(buf):
    """JSON events from a chat-completions SSE body, skipping the [DONE] tail."""
    events = []
    for m in re.finditer(rb"data: (.+?)\n\n", buf, re.S):
        if m.group(1) == b"[DONE]":
            continue
        events.append(json.loads(m.group(1)))
    return events


class ToolCallStreamGuardTest(unittest.TestCase):
    def _stream(self, run):
        body = {"messages": [{"role": "user", "content": "hi"}],
                "stream": True, "prefill_progress": False, "tools": TOOLS}
        handler = make_handler(body, stream_model(run), path="/v1/chat/completions")
        handler.do_POST()
        return parse_chat_sse(handler.wfile.getvalue())

    @staticmethod
    def _deltas(events):
        return [e["choices"][0]["delta"] for e in events]

    def test_tool_call_only_emits_no_content(self):
        events = self._stream(tool_call_only_run)
        contents = [d["content"] for d in self._deltas(events) if "content" in d]
        self.assertEqual(contents, [])
        calls = [tc for d in self._deltas(events) for tc in d.get("tool_calls", [])]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["function"]["name"], "get_weather")
        self.assertEqual(json.loads(calls[0]["function"]["arguments"]), {"city": "Paris"})

    def test_content_then_tool_call_does_not_leak_xml(self):
        events = self._stream(content_then_tool_call_run)
        contents = [d["content"] for d in self._deltas(events) if "content" in d]
        joined = "".join(contents)
        self.assertNotIn(TOOL_OPEN, joined)
        self.assertNotIn(FUNC_OPEN, joined)
        self.assertIn("Let me check the weather.", joined)
        calls = [tc for d in self._deltas(events) for tc in d.get("tool_calls", [])]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["function"]["name"], "get_weather")

    def test_finish_reason_is_tool_calls(self):
        events = self._stream(tool_call_only_run)
        finish = [e["choices"][0]["finish_reason"] for e in events
                  if e["choices"][0].get("finish_reason")]
        self.assertEqual(finish, ["tool_calls"])


if __name__ == "__main__":
    unittest.main()