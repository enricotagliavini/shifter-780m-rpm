#!/usr/bin/env python3
"""Functional tests for the Responses API shim in shifter-780m-serve.py.

These exercise the Responses wire format built on top of the shared generation
core. The content-only paths run through the real _generate_stream (via the
stream_model harness); the reasoning / tool-call / cancel paths patch
_generate_stream to emit controlled internal events, so the state machine in
_responses_locked is tested deterministically without depending on the engine's
token-stream quirks.

This repository is packaging-only, so the upstream Python modules that
serve.py imports at module level (``sqref``, ``compaction``) are not vendored
here, and the upstream test harness (``tests/test_serve_recovery.py``) lives in
the source tarball. To keep this test self-contained and runnable straight from
the repo, it:

  * stubs ``sqref`` and ``compaction`` in ``sys.modules`` — the Responses API
    code paths exercised below never call into them, so minimal stand-ins are
    enough to let serve.py import cleanly;
  * loads ``shifter-780m-serve.py`` (the file the RPM installs as serve.py) as
    the ``serve`` module; and
  * inlines the ``stream_model`` / ``ok_run`` harness from upstream's
    ``tests/test_serve_recovery.py``.

Run with:  python3 -m unittest tests.test_responses_api   (or -v)
"""

import importlib.util
import io
import json
import os
import re
import sys
import types
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)

# --- Stub the upstream modules serve.py imports at module level. -------------
# serve.py does `import sqref` and `from compaction import ...` when it loads.
# Those modules ship in the source tarball, not in this packaging repo. The
# Responses paths under test never call into them, so stand-ins suffice.
if "sqref" not in sys.modules:
    _sqref = types.ModuleType("sqref")
    _sqref.tokenizer = lambda g: None
    _sqref.Gguf = object
    sys.modules["sqref"] = _sqref

if "compaction" not in sys.modules:
    _compaction = types.ModuleType("compaction")

    class _CompactionConfig:
        """Minimal stand-in for compaction.CompactionConfig (mode="off")."""

        def __init__(self, mode="off", **kw):
            self.mode = mode
            self.report_effective_usage = False

        def enabled(self):
            return self.mode != "off"

        def background_enabled(self):
            return self.mode == "bg_mask"

    _compaction.CompactionConfig = _CompactionConfig
    _compaction.CompactionManager = object
    _compaction.CompactionResult = object
    _compaction.DEFAULT_BG_CHUNK = 0
    _compaction.DEFAULT_MIN_FREE_MIB = 0
    _compaction.DEFAULT_MIN_SAVINGS = 0
    _compaction.DEFAULT_MIN_TOOL_TOKENS = 0
    _compaction.DEFAULT_PROTECT_TOKENS = 0
    _compaction.DEFAULT_START_TOKENS = 0
    _compaction.DEFAULT_TARGET_TOKENS = 0
    sys.modules["compaction"] = _compaction

# --- Load the repo's shifter-780m-serve.py as the `serve` module. ------------
_spec = importlib.util.spec_from_file_location(
    "serve", os.path.join(_ROOT, "shifter-780m-serve.py"))
serve = importlib.util.module_from_spec(_spec)
sys.modules["serve"] = serve
_spec.loader.exec_module(serve)


# --- Inlined harness from upstream tests/test_serve_recovery.py. -------------
def stream_model(run, prepare_chat=None):
    return types.SimpleNamespace(
        name="stub",
        is_inkling=False,
        engine=types.SimpleNamespace(begin_fg_wait=lambda: None, end_fg_wait=lambda: None,
                                     capacity=4096, preempt=False),
        prepare_chat=prepare_chat or (lambda body, ephemeral=False, tkw=None: ("hi", [1, 2], [], ({}, {}, None, 0))),
        compute_splits=lambda body, ids, prep_ctx=None: (None, None, None, None),
        run=run,
        stats={"prompt_tokens": 2, "original_prompt_tokens": 2, "effective_prompt_tokens": 2,
               "prefilled": 2, "prefill_s": 0.01, "cache": "miss", "decode_s": 0.02,
               "tok_s": 50.0, "spec_str": "", "completion_tokens": 1, "cached_tokens": 0},
        compaction_config=sys.modules["compaction"].CompactionConfig(mode="off"),
        _count_text_tokens=lambda s: 0,
        template_kwargs=lambda *a, **k: {},
        chat_reasoning_budget=lambda *a, **k: -1,
        notify_turn_finished=lambda *a, **k: None,
    )


def ok_run(*a, **k):
    yield "hi", "stop"


def make_handler(body, model, method="POST", path="/v1/responses"):
    handler = serve.Handler.__new__(serve.Handler)
    handler.path = path
    handler.requestline = "%s %s HTTP/1.1" % (method, path)
    handler.request_version = "HTTP/1.1"
    handler.command = method
    handler.client_address = ("127.0.0.1", 51000)
    handler.log_message = lambda *a: None
    data = json.dumps(body).encode() if body is not None else b""
    handler.headers = {"Content-Length": str(len(data))}
    handler.rfile = io.BytesIO(data)
    handler.wfile = io.BytesIO()
    handler.model = model
    return handler


def parse_sse(buf):
    """Extract the list of JSON event objects from a chunked SSE body."""
    return [json.loads(m.group(1)) for m in re.finditer(rb"data: (.+?)\n\n", buf, re.S)]


def json_body(buf):
    return json.loads(buf.split(b"\r\n\r\n", 1)[1])


class ResponsesNonStreamTest(unittest.TestCase):
    def test_content_only(self):
        handler = make_handler({"input": "hi"}, stream_model(ok_run))
        handler.do_POST()
        out = handler.wfile.getvalue()
        self.assertTrue(out.startswith(b"HTTP/1.1 200"))
        resp = json_body(out)
        self.assertEqual(resp["object"], "response")
        self.assertEqual(resp["status"], "completed")
        self.assertTrue(resp["id"].startswith("resp_"))
        self.assertEqual(resp["model"], "stub")
        self.assertEqual(len(resp["output"]), 1)
        item = resp["output"][0]
        self.assertEqual(item["type"], "message")
        self.assertEqual(item["role"], "assistant")
        self.assertEqual(item["status"], "completed")
        self.assertEqual(item["content"][0]["type"], "output_text")
        self.assertEqual(item["content"][0]["text"], "hi")
        self.assertEqual(resp["usage"]["input_tokens"], 2)
        self.assertEqual(resp["usage"]["output_tokens"], 1)
        self.assertEqual(resp["usage"]["total_tokens"], 3)

    def test_echoes_request_fields(self):
        body = {"input": "hi", "instructions": "be brief", "temperature": 0.5,
                "max_output_tokens": 64, "metadata": {"k": "v"}, "user": "u1"}
        handler = make_handler(body, stream_model(ok_run))
        handler.do_POST()
        resp = json_body(handler.wfile.getvalue())
        self.assertEqual(resp["instructions"], "be brief")
        self.assertEqual(resp["temperature"], 0.5)
        self.assertEqual(resp["max_output_tokens"], 64)
        self.assertEqual(resp["metadata"], {"k": "v"})
        self.assertEqual(resp["user"], "u1")
        self.assertEqual(resp["text"], {"format": {"type": "text"}})

    def test_length_finish_is_incomplete(self):
        def run_len(*a, **k):
            yield "hi", "length"
        handler = make_handler({"input": "hi"}, stream_model(run_len))
        handler.do_POST()
        resp = json_body(handler.wfile.getvalue())
        self.assertEqual(resp["status"], "incomplete")
        self.assertEqual(resp["incomplete_details"], {"reason": "max_output_tokens"})


class ResponsesStreamTest(unittest.TestCase):
    def test_content_only_event_sequence(self):
        handler = make_handler({"input": "hi", "stream": True}, stream_model(ok_run))
        handler.do_POST()
        out = handler.wfile.getvalue()
        self.assertEqual(out.count(b"HTTP/1.1"), 1)
        self.assertNotIn(b"[DONE]", out)  # Responses ends with the final event
        self.assertTrue(out.endswith(b"0\r\n\r\n"))
        events = parse_sse(out)
        types_ = [e["type"] for e in events]
        self.assertEqual(types_[0], "response.created")
        self.assertEqual(types_[1], "response.in_progress")
        self.assertIn("response.output_item.added", types_)
        self.assertIn("response.content_part.added", types_)
        self.assertIn("response.output_text.delta", types_)
        self.assertIn("response.output_text.done", types_)
        self.assertIn("response.output_item.done", types_)
        self.assertEqual(types_[-1], "response.completed")
        # sequence_number is a dense, monotonic counter
        self.assertEqual([e["sequence_number"] for e in events], list(range(len(events))))
        final = events[-1]["response"]
        self.assertEqual(final["status"], "completed")
        self.assertEqual(final["output"][0]["content"][0]["text"], "hi")

    def test_delta_text_matches_streamed_chunks(self):
        handler = make_handler({"input": "hi", "stream": True}, stream_model(ok_run))
        handler.do_POST()
        events = parse_sse(handler.wfile.getvalue())
        deltas = [e["delta"] for e in events if e["type"] == "response.output_text.delta"]
        self.assertEqual("".join(deltas), "hi")


class ResponsesValidationTest(unittest.TestCase):
    def _assert_400(self, body, model=None):
        handler = make_handler(body, model or stream_model(ok_run))
        handler.do_POST()
        out = handler.wfile.getvalue()
        self.assertTrue(out.startswith(b"HTTP/1.1 400"), out[:80])
        self.assertEqual(json_body(out)["error"]["type"], "invalid_request_error")

    def test_missing_input(self):
        self._assert_400({"noinput": True})

    def test_bad_item_type(self):
        self._assert_400({"input": [{"type": "bogus"}]})

    def test_bad_tool_type(self):
        self._assert_400({"input": "hi", "tools": [{"type": "web_search"}]})

    def test_bad_role(self):
        self._assert_400({"input": [{"type": "message", "role": "tool", "content": "x"}]})

    def test_input_file_unsupported(self):
        self._assert_400({"input": [{"type": "input_file", "file_id": "f"}]})

    def test_stream_validation_error_is_json_not_sse(self):
        handler = make_handler({"input": [{"type": "bogus"}], "stream": True},
                               stream_model(ok_run))
        handler.do_POST()
        out = handler.wfile.getvalue()
        self.assertTrue(out.startswith(b"HTTP/1.1 400"))
        self.assertNotIn(b"text/event-stream", out)
        self.assertEqual(json_body(out)["error"]["type"], "invalid_request_error")


class ResponsesStateMachineTest(unittest.TestCase):
    """Patch _generate_stream to drive _responses_locked's item assembly."""

    def _handler(self, body, events):
        handler = make_handler(body, stream_model(ok_run))
        handler._generate_stream = lambda *a, **k: iter(events)
        return handler

    def test_reasoning_then_message(self):
        handler = self._handler({"input": "hi"}, [
            ("delta", "reasoning_content", "think "),
            ("delta", "reasoning_content", "more"),
            ("delta", "content", "answer"),
            ("final", "stop", None, {"role": "assistant", "content": "answer"}),
        ])
        handler.do_POST()
        resp = json_body(handler.wfile.getvalue())
        self.assertEqual([o["type"] for o in resp["output"]], ["reasoning", "message"])
        self.assertEqual(resp["output"][0]["summary"][0]["text"], "think more")
        self.assertEqual(resp["output"][1]["content"][0]["text"], "answer")

    def test_message_then_reasoning_reopens_as_new_item(self):
        handler = self._handler({"input": "hi"}, [
            ("delta", "content", "first"),
            ("delta", "reasoning_content", "wait"),
            ("final", "stop", None, {"role": "assistant", "content": "first"}),
        ])
        handler.do_POST()
        resp = json_body(handler.wfile.getvalue())
        self.assertEqual([o["type"] for o in resp["output"]], ["message", "reasoning"])

    def test_tool_call_item(self):
        calls = [{"id": "call_abc", "type": "function",
                  "function": {"name": "get_weather", "arguments": '{"city": "Paris"}'}}]
        handler = self._handler({"input": "hi"}, [
            ("tool_calls", calls),
            ("final", "tool_calls", None,
             {"role": "assistant", "content": "", "tool_calls": calls}),
        ])
        handler.do_POST()
        resp = json_body(handler.wfile.getvalue())
        self.assertEqual(resp["status"], "completed")
        fc = resp["output"][0]
        self.assertEqual(fc["type"], "function_call")
        self.assertEqual(fc["call_id"], "call_abc")
        self.assertEqual(fc["name"], "get_weather")
        self.assertEqual(fc["arguments"], '{"city": "Paris"}')
        self.assertEqual(fc["status"], "completed")

    def test_cancel_preserves_partial_and_is_not_chainable(self):
        def cancelled(*a, **k):
            yield ("delta", "content", "partial")
            raise serve.Cancelled
        handler = make_handler({"input": "hi"}, stream_model(ok_run))
        handler._generate_stream = cancelled
        handler.do_POST()
        resp = json_body(handler.wfile.getvalue())
        self.assertEqual(resp["status"], "cancelled")
        self.assertEqual(resp["incomplete_details"], {"reason": "cancelled"})
        self.assertEqual(resp["output"][0]["content"][0]["text"], "partial")
        found, hist = serve.RESPONSE_STORE.get_history(resp["id"])
        self.assertTrue(found)
        self.assertIsNone(hist)  # not chainable


class ResponsesStoreTest(unittest.TestCase):
    def test_get_returns_stored_response(self):
        handler = make_handler({"input": "hi"}, stream_model(ok_run))
        handler.do_POST()
        rid = json_body(handler.wfile.getvalue())["id"]
        get = make_handler(None, stream_model(ok_run), method="GET",
                           path="/v1/responses/" + rid)
        get.do_GET()
        out = get.wfile.getvalue()
        self.assertTrue(out.startswith(b"HTTP/1.1 200"))
        self.assertEqual(json_body(out)["id"], rid)

    def test_get_unknown_404(self):
        get = make_handler(None, stream_model(ok_run), method="GET",
                           path="/v1/responses/resp_nope")
        get.do_GET()
        self.assertTrue(get.wfile.getvalue().startswith(b"HTTP/1.1 404"))

    def test_delete_removes_response(self):
        handler = make_handler({"input": "hi"}, stream_model(ok_run))
        handler.do_POST()
        rid = json_body(handler.wfile.getvalue())["id"]
        dele = make_handler(None, stream_model(ok_run), method="DELETE",
                            path="/v1/responses/" + rid)
        dele.do_DELETE()
        out = dele.wfile.getvalue()
        self.assertTrue(out.startswith(b"HTTP/1.1 200"))
        self.assertTrue(json_body(out)["deleted"])
        # second delete 404s
        dele2 = make_handler(None, stream_model(ok_run), method="DELETE",
                             path="/v1/responses/" + rid)
        dele2.do_DELETE()
        self.assertTrue(dele2.wfile.getvalue().startswith(b"HTTP/1.1 404"))

    def test_store_false_not_retrievable(self):
        handler = make_handler({"input": "hi", "store": False}, stream_model(ok_run))
        handler.do_POST()
        rid = json_body(handler.wfile.getvalue())["id"]
        get = make_handler(None, stream_model(ok_run), method="GET",
                           path="/v1/responses/" + rid)
        get.do_GET()
        self.assertTrue(get.wfile.getvalue().startswith(b"HTTP/1.1 404"))

    def test_previous_response_id_chaining(self):
        h1 = make_handler({"input": "first"}, stream_model(ok_run))
        h1.do_POST()
        rid1 = json_body(h1.wfile.getvalue())["id"]
        # second request chains from the first; capture the converted messages
        captured = {}
        real_prepare = stream_model(ok_run).prepare_chat
        def spy_prepare(body, ephemeral=False, tkw=None):
            captured["messages"] = body["messages"]
            return real_prepare(body, ephemeral, tkw)
        model2 = stream_model(ok_run)
        model2.prepare_chat = spy_prepare
        h2 = make_handler({"input": "second", "previous_response_id": rid1}, model2)
        h2.do_POST()
        self.assertTrue(h2.wfile.getvalue().startswith(b"HTTP/1.1 200"))
        msgs = captured["messages"]
        self.assertEqual([m["role"] for m in msgs], ["user", "assistant", "user"])
        self.assertEqual(msgs[0]["content"], "first")
        self.assertEqual(msgs[2]["content"], "second")

    def test_previous_response_id_unknown_400(self):
        handler = make_handler({"input": "hi", "previous_response_id": "resp_nope"},
                               stream_model(ok_run))
        handler.do_POST()
        self.assertTrue(handler.wfile.getvalue().startswith(b"HTTP/1.1 400"))


class ResponseStoreCancelTest(unittest.TestCase):
    def test_cancel_sets_event_and_snapshots(self):
        store = serve.ResponseStore(max_items=4)
        resp = {"id": "resp_x", "status": "in_progress"}
        event = store.create("resp_x", resp)
        self.assertFalse(event.is_set())
        found, snap = store.cancel("resp_x")
        self.assertTrue(found)
        self.assertTrue(event.is_set())
        self.assertEqual(snap["status"], "in_progress")

    def test_cancel_unknown(self):
        store = serve.ResponseStore(max_items=4)
        found, snap = store.cancel("resp_missing")
        self.assertFalse(found)
        self.assertIsNone(snap)

    def test_cancel_endpoint_echoes_snapshot(self):
        store = serve.ResponseStore(max_items=4)
        store.create("resp_y", {"id": "resp_y", "status": "in_progress"})
        handler = make_handler(None, stream_model(ok_run), method="POST",
                               path="/v1/responses/resp_y/cancel")
        # route through the real RESPONSE_STORE by monkeypatching the module ref
        orig = serve.RESPONSE_STORE
        serve.RESPONSE_STORE = store
        try:
            handler.do_POST()
        finally:
            serve.RESPONSE_STORE = orig
        out = handler.wfile.getvalue()
        self.assertTrue(out.startswith(b"HTTP/1.1 200"))
        self.assertEqual(json_body(out)["id"], "resp_y")


if __name__ == "__main__":
    unittest.main()