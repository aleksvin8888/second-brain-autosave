import json
import os
from pathlib import Path

from sbautosave.classify import Classification, build_prompt, classify, list_topics, parse_response
from tests.helpers import ROOT, EnvCase

GOOD = {"title": "Session autosave", "section": "01_Projects", "topic": "power-framework",
        "topic_is_new": False, "related_topics": ["03_Resources/claude-code"], "tags": ["power", "hooks"]}


def wrap(result: str) -> str:
    return json.dumps({"type": "result", "result": result})


class TestClassify(EnvCase):
    def test_list_topics(self):
        (self.vault / "01_Projects/power-framework").mkdir(parents=True)
        (self.vault / "01_Projects/.hidden").mkdir()
        (self.vault / "01_Projects/note.md").write_text("x")
        (self.vault / "04_Archive/old").mkdir(parents=True)
        self.assertEqual(list_topics(self.vault), ["01_Projects/power-framework"])

    def test_prompt_truncates_middle(self):
        conv = "A" * 25_000 + "MIDDLE" + "B" * 25_000
        p = build_prompt(conv, ["01_Projects/power-framework"])
        self.assertIn("…[skipped]…", p)
        self.assertNotIn("MIDDLE", p)
        self.assertIn("01_Projects/power-framework", p)
        self.assertLess(len(p), 30_100 + 5_000)

    def test_parse_valid(self):
        c = parse_response(wrap(json.dumps(GOOD)))
        self.assertEqual(c, Classification("Session autosave", "01_Projects", "power-framework",
                                           ["03_Resources/claude-code"], ["power", "hooks"]))

    def test_parse_fenced_json(self):
        c = parse_response(wrap("```json\n" + json.dumps(GOOD) + "\n```"))
        self.assertEqual(c.topic, "power-framework")

    def test_parse_rejects_bad_section(self):
        with self.assertRaises(ValueError):
            parse_response(wrap(json.dumps({**GOOD, "section": "04_Archive"})))

    def test_parse_rejects_traversal(self):
        for bad in ("../x", "Power", "a/b", ""):
            with self.assertRaises(ValueError):
                parse_response(wrap(json.dumps({**GOOD, "topic": bad})))

    def test_parse_drops_invalid_related(self):
        c = parse_response(wrap(json.dumps({**GOOD, "related_topics": ["../x", "02_Areas/net", "bad"]})))
        self.assertEqual(c.related, ["02_Areas/net"])

    def test_parse_rejects_non_json(self):
        with self.assertRaises(ValueError):
            parse_response(wrap("not json"))
        with self.assertRaises(ValueError):
            parse_response("not json at all")

    def test_classify_invokes_cli_with_guard(self):
        log = self.state / "calls.log"
        os.environ.update(SB_CLAUDE_BIN=str(ROOT / "tests/fake_claude.py"), FAKE_CLAUDE_LOG=str(log),
                          FAKE_CLAUDE_RESULT=json.dumps(GOOD))
        try:
            c = classify("### 20:40 — User\n\nhello\n", self.vault)
        finally:
            for k in ("SB_CLAUDE_BIN", "FAKE_CLAUDE_LOG", "FAKE_CLAUDE_RESULT"):
                os.environ.pop(k)
        self.assertEqual(c.topic, "power-framework")
        call = json.loads(log.read_text())
        self.assertEqual(call["child"], "1")
        argv = call["argv"]
        for flag in ("-p", "--tools", "--no-session-persistence", "--strict-mcp-config"):
            self.assertIn(flag, argv)
        self.assertEqual(argv[argv.index("--model") + 1], "sonnet")
        self.assertIn("disableAllHooks", argv[argv.index("--settings") + 1])

    def test_classify_raises_on_cli_failure(self):
        os.environ.update(SB_CLAUDE_BIN=str(ROOT / "tests/fake_claude.py"), FAKE_CLAUDE_FAIL="1")
        try:
            with self.assertRaises(RuntimeError):
                classify("x", self.vault)
        finally:
            os.environ.pop("SB_CLAUDE_BIN")
            os.environ.pop("FAKE_CLAUDE_FAIL")

    def test_parse_sanitizes_tags_for_yaml(self):
        c = parse_response(wrap(json.dumps({**GOOD, "tags": ["Don't", "a, b", "x]y", "two words", "#hash", "  "]})))
        self.assertEqual(c.tags, ["dont", "a-b", "xy", "two-words", "hash"])


class TestNormalize(EnvCase):
    def test_existing_topic_keeps_its_section(self):
        from sbautosave.classify import normalize
        c = Classification("T", "01_Projects", "acme-api", ["01_Projects/home-network"], [])
        n = normalize(c, ["02_Areas/acme-api", "02_Areas/home-network"], {})
        self.assertEqual((n.section, n.topic), ("02_Areas", "acme-api"))
        self.assertEqual(n.related, ["02_Areas/home-network"])

    def test_aliases_merge_topics(self):
        from sbautosave.classify import normalize
        aliases = {"01_Projects/feature-x": "02_Areas/acme-api",
                   "02_Areas/acme-legacy": "02_Areas/acme-api"}
        c = Classification("T", "01_Projects", "feature-x", ["02_Areas/acme-legacy"], [])
        n = normalize(c, [], aliases)
        self.assertEqual((n.section, n.topic), ("02_Areas", "acme-api"))
        self.assertEqual(n.related, [])  # related merged into the main topic

    def test_alias_by_bare_topic_any_section(self):
        from sbautosave.classify import normalize
        n = normalize(Classification("T", "03_Resources", "acme-legacy", [], []), [],
                      {"02_Areas/acme-legacy": "02_Areas/acme-api"})
        self.assertEqual((n.section, n.topic), ("02_Areas", "acme-api"))

    def test_load_aliases_ignores_invalid(self):
        from sbautosave.classify import load_aliases
        (self.state / "topic-aliases.json").write_text(
            '{"02_Areas/a": "02_Areas/b", "bad": "02_Areas/c", "02_Areas/d": "../x"}')
        self.assertEqual(load_aliases(), {"02_Areas/a": "02_Areas/b"})
        (self.state / "topic-aliases.json").write_text("not json")
        self.assertEqual(load_aliases(), {})

    def test_prompt_says_topic_is_project(self):
        self.assertIn("ticket", build_prompt("x", []))

    def test_prompt_title_language(self):
        self.assertIn("in Ukrainian", build_prompt("x", [], "Ukrainian"))
        self.assertIn("in the language of the conversation", build_prompt("x", []))

    def test_user_language_from_settings(self):
        from sbautosave.config import user_language
        self.assertEqual(user_language(), "")
        Path(os.environ["SB_CLAUDE_SETTINGS"]).write_text('{"language": "Polish"}')
        self.assertEqual(user_language(), "Polish")
