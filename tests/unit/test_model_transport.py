"""The storyteller's prompt must never travel as a command-line argument (Linux caps one at 128 KiB)."""

from __future__ import annotations

import json
import subprocess
import unittest
from unittest import mock

from tools.runtime import models


class TestAgyTransport(unittest.TestCase):
    def test_long_prompt_goes_through_stdin_and_result_event_is_read(self) -> None:
        prompt = "ship's log — line\n" * 12000
        seen: dict[str, object] = {}

        def fake_run(cmd, **kwargs):
            seen["cmd"], seen["input"] = cmd, kwargs.get("input")
            out = "\n".join(
                [
                    json.dumps({"event": "init", "tools": []}),
                    json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": " Aye. ", "usage": {"input_tokens": 7}}}),
                ]
            )
            return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

        with mock.patch.object(models, "ensure_isolated_dirs"), mock.patch.object(models.subprocess, "run", fake_run):
            reply = models.call_agy(prompt=prompt, model="any", retries=0)

        self.assertEqual((reply.text, reply.input_tokens), ("Aye.", 7))
        self.assertLess(max(len(str(a)) for a in seen["cmd"]), 4096)
        self.assertEqual(json.loads(str(seen["input"]))["message"]["content"], prompt)

    def test_stream_without_a_result_is_an_error(self) -> None:
        with self.assertRaises(ValueError):
            models._parse_agy_stream_result('{"event": "init"}\n')


if __name__ == "__main__":
    unittest.main()
