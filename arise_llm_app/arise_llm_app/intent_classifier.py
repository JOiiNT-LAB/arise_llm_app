#!/usr/bin/env python3
# Copyright (c) 2026 Intellimech. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0

"""What llm_app decides before and around the LLM (no ROS dependency).

Stop and negation rules, confirmation of LLM-resolved intents, structured intents, and the
human-readable description of an intent for the action feedback. The LLM call is in
ollama_client.py.
"""

import re
import json

# ---------------------------------------------------------------------------
# Rules tried BEFORE the LLM: only what no robot may leave to a guess, stopping and refusing a
# negated command. What a phrase means for this robot comes from its skills (descriptions and
# examples in its package.xml), read by the LLM.
# ---------------------------------------------------------------------------
# Leading \b only, trailing \w* for inflections (eseguire, chiusa, opened).
_EXEC_WORDS    = (r'\bexecut\w*', r'\beseg\w*', r'\brun\b')
_CLEAR_WORDS   = (r'\bclear\w*', r'\bcancell\w*', r'\bpulisc\w*', r'\bdelet\w*', r'\belimin\w*')
_SAVE_WORDS    = (r'\bsav\w*', r'\bsalv\w*', r'\brecord\w*', r'\bregistr\w*')
_OPEN_WORDS    = (r'\bopen\w*', r'\bapr\w*')
_CLOSE_WORDS   = (r'\bclos(e|ed|ing)\b', r'\bchiud\w*', r'\bchius\w*')
_MOVE_WORDS    = (r'\bmov\w*', r'\bmuov\w*', r'\bspost\w*', r'\bprend\w*')
# Asking whether something is connected is read-only: "is the arm not connected?" is no command.
_STATUS_WORDS  = (r'\bstatus\w*', r'\bstato\w*', r'\bconnect\w*', r'\bcolleg\w*', r'\bconness\w*')

# Stop never waits for the LLM. Exempt from negation: when in doubt ("non fermarti") stopping is
# the safe reading. shortcut: "stop teach mode" stops too, say "disattiva la guida manuale".
_STOP_WORDS = (r'\bstop\b', r'\bferma\w*', r'\balt\b', r'\babort\w*',
               r'\bemergency\b', r'\barresto\b')

# A negated command ("don't execute", "non eseguire") must never trigger the
# action it names. The apostrophe class also covers the typographic one that
# speech-to-text and phone keyboards produce.
# "no" / "non" are also ordinary words ("non relativo al marker", "no, save it"): they negate
# only right before an action verb, at most 2 words away and in the same clause.
_ACTION_VERBS = _EXEC_WORDS + _CLEAR_WORDS + _SAVE_WORDS + _OPEN_WORDS + _CLOSE_WORDS + _MOVE_WORDS
_NEAR_ACTION = r"\b(?:no|non)\s+(?:\w+\s+){0,2}(?:" + "|".join(_ACTION_VERBS) + ")"
_NEGATION_WORDS = (r"\bnot\b", r"\bnever\b", r"\bwithout\b",
                   r"\bdon['’]?t\b", r"\bdoesn['’]?t\b", r"\bcan['’]?t\b",
                   r"\bcannot\b", r"\bmai\b", r"\bsenza\b", _NEAR_ACTION)

_NEGATION_MESSAGE = ("Negated command, nothing was done. "
                     "Please rephrase it without the negation.")


def _has_any(text: str, patterns) -> bool:
    return any(re.search(p, text) for p in patterns)


def is_stop(text: str) -> bool:
    return _has_any(text.lower(), _STOP_WORDS)


# ---------------------------------------------------------------------------
# Confirmation of LLM-resolved intents. The LLM can be wrong (a misheard or hallucinated phrase
# is forced into some intent by `format: json`): a skill declared with confirm: true (or without
# confirm) waits for an explicit "conferma". Structured intents (gestures) were already
# confirmed by the commander.
# ---------------------------------------------------------------------------
VOICE_CALLER = "voice"
CONFIRM_WINDOW_S = 15.0
# "sì"/"yes" too: only the very next message, within the window, can confirm.
_CONFIRM_RE = re.compile(r"^\s*(confirm|confirmed|conferma|confermo|s[iì]|yes)\s*[.!]*\s*$")


def is_confirmation(text: str) -> bool:
    return bool(_CONFIRM_RE.match(text.lower()))


def is_negated(text: str) -> bool:
    """A phrase that negates an action: never let the LLM guess it."""
    t = text.lower()
    return (_has_any(t, _NEGATION_WORDS) and not _has_any(t, _STOP_WORDS)
            and not _has_any(t, _STATUS_WORDS))


def confirmation_request(intent_json) -> str:
    return (f"Not done yet. I understood {_intent_and_fields(intent_json)}: reply "
            f"\"conferma\" (or \"sì\") within {CONFIRM_WINDOW_S:.0f} s to do it.")


def take_pending(text: str, pending, now: float):
    """
    Return the held intent if `text` confirms it in time, else None.

    pending is (intent_json, held_at) or None. Any message consumes it: only the very next
    one can confirm.
    """
    if pending is None or not is_confirmation(text):
        return None
    intent_json, held_at = pending
    return intent_json if now - held_at <= CONFIRM_WINDOW_S else None


def parse_structured_intent(text: str):
    """
    Return the intent dict if `text` is already a JSON intent, else None.

    Non-language front-ends (e.g. the hand gesture commander) send the
    resolved intent as a JSON object such as {"intent": "save_pose",
    "save_mode": 0}: it skips the rules and the LLM and goes straight to the
    dispatcher, which validates its fields like any other intent. Plain text
    is never treated as structured.
    """
    s = text.strip()
    if not s.startswith("{"):
        return None
    try:
        data = json.loads(s)
    except ValueError:
        return None
    if isinstance(data, dict) and isinstance(data.get("intent"), str):
        return data
    return None


# ---------------------------------------------------------------------------
# Action feedback: human-readable description of what is about to be
# executed, published BEFORE the service call so the chat (chatlive.py) can
# show it while waiting for the final result (especially useful for
# execute_tasks, which can take up to 10 minutes).
# ---------------------------------------------------------------------------
_SAVE_MODE_NAMES = {0: "absolute (base frame)", 1: "marker-relative"}


def _intent_and_fields(json_data) -> str:
    fields = ", ".join(f"{k}={v}" for k, v in json_data.items() if k != "intent")
    return f"'{json_data.get('intent')}'" + (f" ({fields})" if fields else "")


def describe_intent(json_data) -> str:
    intent = json_data.get("intent")
    if intent == "save_pose":
        mode = json_data.get("save_mode", 0)
        mode_name = _SAVE_MODE_NAMES.get(mode, f"mode {mode}")
        frame = json_data.get("reference_frame") or ""
        if mode == 1 and frame.startswith("aruco_marker_"):
            mode_name += f", marker {frame.rsplit('_', 1)[1]}"
        elif mode == 1 and frame.startswith("object_"):
            mode_name = f"relative to: {frame[len('object_'):].replace('_', ' ')}"
        return f"💾 Saving current arm position ({mode_name})..."
    if intent == "save_gripper":
        cmd = json_data.get("command", "?")
        return f"💾 Saving gripper action to sequence: {cmd}..."
    if intent == "clear_poses":
        return "🗑️  Clearing all saved poses..."
    if intent == "execute_tasks":
        return "▶️  Executing saved task sequence (this can take a while)..."
    if intent == "stop":
        return "🛑 Stopping the running sequence..."
    if intent == "system_status":
        return "📡 Checking connected systems..."
    if intent == "relock_marker":
        return "🎯 Re-locking the marker or object pose (it must be in view)..."
    if intent == "teach_mode":
        if json_data.get("enable") is True:
            return "🖐️  Enabling teach mode (the arm can be guided by hand)..."
        return "🔒 Disabling teach mode (trajectory controller back on)..."
    return f"⚙️  Processing intent {_intent_and_fields(json_data)}..."
