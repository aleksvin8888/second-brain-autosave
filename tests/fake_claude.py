#!/usr/bin/env python3
"""Stub for `claude -p`: logs the call and returns FAKE_CLAUDE_RESULT as the result field."""
import json
import os
import sys

prompt = sys.stdin.read()
log = os.environ.get("FAKE_CLAUDE_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps({"argv": sys.argv[1:], "child": os.environ.get("SB_AUTOSAVE_CHILD"),
                            "prompt_len": len(prompt), "prompt": prompt}, ensure_ascii=False) + "\n")
if os.environ.get("FAKE_CLAUDE_FAIL"):
    sys.exit(1)
result = os.environ.get("FAKE_CLAUDE_RESULT", "{}")
print(json.dumps({"type": "result", "is_error": False, "result": result}, ensure_ascii=False))
