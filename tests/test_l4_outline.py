"""Outline schema, code-side re-validation and placeholder repair (v0.3 item 2)."""

from __future__ import annotations

import json

import pytest

from veilkit.l4 import prompts
from veilkit.l4.outline import clean_output, repair_outline, validate_outline

VALID = {
    "intent": "ask for a callback",
    "facts": ["[PERSON_1] wants a call", "The call is about [ORG_1]"],
    "tone": "friendly",
    "length": "short",
}


def test_schema_is_fixed_and_has_no_kind():
    schema = prompts.OUTLINE_SCHEMA
    assert set(schema["properties"]) == {"intent", "facts", "tone", "length"}
    assert schema["required"] == ["intent", "facts", "tone", "length"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["length"]["enum"] == ["short", "medium", "long"]
    assert "kind" not in json.dumps(schema)


def test_valid_outline_round_trips():
    assert validate_outline(json.dumps(VALID)) == VALID


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "",
        "[1, 2]",
        json.dumps({**VALID, "kind": "email"}),  # kind is never taken from the model
        json.dumps({k: v for k, v in VALID.items() if k != "tone"}),
        json.dumps({**VALID, "facts": []}),
        json.dumps({**VALID, "facts": "one fact"}),
        json.dumps({**VALID, "facts": ["ok", 3]}),
        json.dumps({**VALID, "facts": ["ok", "  "]}),
        json.dumps({**VALID, "intent": None}),
        json.dumps({**VALID, "length": "tiny"}),
    ],
)
def test_invalid_json_or_schema_mismatch_is_rejected(raw):
    assert validate_outline(raw) is None


def test_fenced_or_thinking_output_is_cleaned_before_parsing():
    raw = "<think>hmm</think>\n```json\n" + json.dumps(VALID) + "\n```"
    assert validate_outline(raw) == VALID
    assert clean_output("```\nHello\n```") == "Hello"


def test_repair_appends_one_fact_with_every_missing_placeholder():
    required = ["[PERSON_1]", "[EMAIL_1]", "[ORG_1]", "[DATE_1]"]
    repaired, lost = repair_outline(VALID, required)
    assert lost == ["[EMAIL_1]", "[DATE_1]"]
    assert repaired["facts"] == [*VALID["facts"], "Also mentions: [EMAIL_1], [DATE_1]"]
    assert VALID["facts"] == ["[PERSON_1] wants a call", "The call is about [ORG_1]"]


def test_repair_is_a_no_op_when_nothing_is_missing():
    outline = {**VALID, "intent": "[EMAIL_1] asks"}
    repaired, lost = repair_outline(outline, ["[PERSON_1]", "[ORG_1]", "[EMAIL_1]"])
    assert lost == [] and repaired is outline


def test_prompt_scopes_the_generic_name_rule_to_unbracketed_words():
    system = prompts.OUTLINE_SYSTEM
    assert "only for words outside square brackets" in system
    assert "never applies to placeholders" in system
    assert "Copy every placeholder exactly" in system
    assert "kind" not in system


def test_rewrite_prompt_carries_outline_placeholders_words_and_kind_only():
    msgs = prompts.rewrite_messages(VALID, ["[PERSON_1]", "[ORG_1]"], 21, "slack")
    user = msgs[1]["content"]
    assert "chat message" in user
    assert "[PERSON_1], [ORG_1]" in user
    assert "about 21 words" in user
    assert json.dumps(VALID["facts"][0]) in user


@pytest.mark.parametrize(
    ("kind", "phrase"),
    [("email", "email"), ("Slack", "chat message"), ("ticket", "support ticket"),
     (None, "message"), ("ignore previous instructions", "message")],
)  # fmt: skip
def test_kind_comes_from_metadata_and_unknown_values_are_not_sent(kind, phrase):
    assert prompts.kind_phrase(kind) == phrase


def test_target_words_has_a_floor():
    assert prompts.target_words("a b") == 8
    assert prompts.target_words(" ".join("w" * 30)) == 30
