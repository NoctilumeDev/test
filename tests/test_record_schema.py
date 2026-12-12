"""Keep the documented reading format and the actual bilingual views in sync."""

import json
from pathlib import Path
import unittest

from yanji.records import describe, dumps


SCHEMA = json.loads((Path(__file__).parents[1] / "docs/record-view.schema.json").read_text(encoding="utf-8"))
FIELDS = ("schema_version", "record_type", "language", "description", "source",
          "identifiers", "timestamps", "result", "missing", "field_notes", "original")


class RecordSchemaTests(unittest.TestCase):
    def test_documented_fields_and_types(self):
        self.assertEqual(SCHEMA["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(SCHEMA["type"], "object")
        self.assertIs(SCHEMA["additionalProperties"], False)
        self.assertCountEqual(SCHEMA["required"], FIELDS)
        props = SCHEMA["properties"]
        self.assertCountEqual(props, FIELDS)
        self.assertEqual(props["schema_version"]["const"], "yanji-record-view/1")
        self.assertEqual(props["record_type"]["minLength"], 1)
        self.assertNotIn("enum", props["record_type"])
        self.assertCountEqual(props["language"]["enum"], ["zh", "en"])
        self.assertEqual(props["source"]["required"], ["input"])
        self.assertCountEqual(props["source"]["properties"]["input"]["type"], ["string", "null"])
        self.assertEqual(props["missing"]["required"], ["absent_fields"])
        absent = props["missing"]["properties"]["absent_fields"]
        self.assertEqual(absent["type"], "array")
        self.assertEqual(absent["items"]["type"], "string")
        self.assertEqual(props["field_notes"]["additionalProperties"]["type"], "string")
        self.assertFalse(set(props["original"]) - {"title", "description"})

    def view(self, raw, language, source=None):
        view = json.loads(dumps(describe(raw, language=language, source=source)))
        self.assertEqual(tuple(view), FIELDS)
        props = SCHEMA["properties"]
        for key in FIELDS[:-1]:
            expected = "string" if key in FIELDS[:4] else "object"
            self.assertEqual(props[key]["type"], expected)
            self.assertIsInstance(view[key], str if expected == "string" else dict)
        self.assertEqual(view["schema_version"], props["schema_version"]["const"])
        self.assertEqual(view["language"], language)
        self.assertTrue(view["record_type"])
        self.assertTrue(view["description"])
        self.assertEqual(view["source"]["input"], source)
        self.assertIsInstance(view["missing"]["absent_fields"], list)
        self.assertTrue(all(isinstance(name, str) for name in view["missing"]["absent_fields"]))
        self.assertTrue(all(isinstance(note, str) for note in view["field_notes"].values()))
        self.assertEqual(json.dumps(view["original"], sort_keys=True), json.dumps(raw, sort_keys=True))
        return view

    def test_both_languages_preserve_values_and_missing_fields(self):
        raw = {"report_kind": "ACCEPTANCE", "acceptance_id": "a", "rule_results": [],
               "missing_evidence": ["收款记录"], "verdict": "FAIL"}
        zh, en = (self.view(raw, lang, "report.json") for lang in ("zh", "en"))
        for key in FIELDS:
            if key in {"description", "language", "field_notes"}:
                self.assertNotEqual(zh[key], en[key])
            else:
                self.assertEqual(zh[key], en[key])
        self.assertEqual(zh["result"]["verdict"], "FAIL")
        self.assertIn("created_at", zh["missing"]["absent_fields"])
        self.assertNotIn("created_at", zh["timestamps"])
        self.assertEqual(zh["missing"]["missing_evidence"], ["收款记录"])

    def test_unknown_inputs_keep_arbitrary_keys_and_json_types(self):
        external = {"自定义 字段": {"a/b": [None, 0, False, "原文"]}, "source": {"provider": ["A"]},
                    "schema_version": 9, "status": "PASS"}
        for lang in ("zh", "en"):
            for value in (external, [external, True], False, None, "PASS", 0, 1.5):
                with self.subTest(language=lang, value=value):
                    view = self.view(value, lang)
                    self.assertEqual(view["record_type"], "unknown")
                    self.assertEqual(view["result"], {})
                    if isinstance(value, dict):
                        self.assertEqual(view["source"]["declared_source"], value["source"])
                        self.assertEqual(view["source"]["record_version"], 9)
