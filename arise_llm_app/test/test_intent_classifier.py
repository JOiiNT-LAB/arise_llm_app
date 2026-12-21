# Copyright (c) 2026 Intellimech. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0

"""Tests for stop, negation and confirmation (pure Python, no ROS needed)."""

import pytest

from arise_llm_app import intent_classifier as ic


@pytest.mark.parametrize('text', [
    'stop', 'STOP!', 'ferma tutto', 'fermati', 'emergency stop', 'abort',
    "don't stop",       # stopping is the safe reading
    'stop teach mode',  # stops too: say "disattiva la guida manuale" to leave teach mode
])
def test_stop(text):
    assert ic.is_stop(text)


@pytest.mark.parametrize('text', ['stopwatch', 'salta', 'alternativa', 'apri la pinza', ''])
def test_not_stop(text):
    assert not ic.is_stop(text)


@pytest.mark.parametrize('text', [
    "don't execute",
    'do not clear the poses',
    'non eseguire',
    'non cancellare le pose',
    'never run it',
    'save the position without the marker',
    'senza salvare',
    'don’t execute',  # typographic apostrophe (speech-to-text, phone keyboards)
    "don't move the gripper to half",
    'non spostare la pinza a metà',
    'non prendere il pezzo',
    'no eseguire la sequenza',
    'non mi cancellare le pose',
    "don't enable teach mode",
])
def test_negated_command_never_reaches_the_llm(text):
    assert ic.is_negated(text)


@pytest.mark.parametrize('text', [
    'salva la posa non relativo al marker',
    'non relativo al marker, salva la posa',
    'no, esegui la sequenza',
    'move the gripper to half',
    'is the arm not connected?',  # read-only: refusing it would only hide information
    "non fermarti",               # stop wins
])
def test_not_negated(text):
    assert not ic.is_negated(text)


@pytest.mark.parametrize('intent_json, fragment', [
    ({'intent': 'save_pose', 'save_mode': 1}, 'marker-relative'),
    ({'intent': 'save_pose', 'save_mode': 1, 'reference_frame': 'aruco_marker_31'}, 'marker 31'),
    ({'intent': 'save_pose', 'save_mode': 1, 'reference_frame': 'object_red_cube'}, 'red cube'),
    ({'intent': 'save_pose', 'save_mode': 7}, 'mode 7'),
    ({'intent': 'gripper', 'command': 'open', 'gripper_type': 'robotiq'}, 'robotiq'),
    ({'intent': 'save_gripper', 'command': 'close'}, 'close'),
    ({'intent': 'clear_poses'}, 'Clearing'),
    ({'intent': 'execute_tasks'}, 'Executing'),
    ({'intent': 'system_status'}, 'Checking'),
    ({'intent': 'relock_marker'}, 'Re-locking'),
    ({'intent': 'teach_mode', 'enable': True}, 'Enabling teach mode'),
    ({'intent': 'teach_mode', 'enable': False}, 'Disabling teach mode'),
    ({'intent': 'something_else'}, "'something_else'"),
])
def test_describe_intent(intent_json, fragment):
    assert fragment in ic.describe_intent(intent_json)


@pytest.mark.parametrize('text, expected', [
    ('{"intent": "save_pose", "save_mode": 0}', {'intent': 'save_pose', 'save_mode': 0}),
    ('  {"intent": "teach_mode", "enable": true} ', {'intent': 'teach_mode', 'enable': True}),
])
def test_structured_intent(text, expected):
    assert ic.parse_structured_intent(text) == expected


@pytest.mark.parametrize('text', [
    'save position',          # plain text goes to the LLM
    '["intent", "save_pose"]',
    '{"save_mode": 0}',
    '{"intent": 3}',
    '{not json',
    '',
])
def test_not_a_structured_intent(text):
    assert ic.parse_structured_intent(text) is None


@pytest.mark.parametrize('text, expected', [
    ('conferma', True), ('Confermo!', True), (' confirm. ', True),
    ('sì', True), ('Si', True), ('Sì!', True), ('yes.', True),
    ('conferma la sequenza', False), ('no', False), ('', False),
    ('sì ma apri la pinza', False), ('si chiude', False), ('yes please run it', False),
])
def test_is_confirmation(text, expected):
    assert ic.is_confirmation(text) is expected


EXECUTE = {'intent': 'execute_tasks'}


@pytest.mark.parametrize('text, pending, now, expected', [
    ('conferma', (EXECUTE, 100.0), 110.0, EXECUTE),        # confirmed in time
    ('conferma', (EXECUTE, 100.0), 100.0 + ic.CONFIRM_WINDOW_S + 0.1, None),  # too late
    ('apri la pinza', (EXECUTE, 100.0), 101.0, None),      # anything else drops it
    ('conferma', None, 0.0, None),                         # nothing held
])
def test_take_pending(text, pending, now, expected):
    assert ic.take_pending(text, pending, now) == expected


def test_confirmation_request_says_first_that_nothing_was_done():
    request = ic.confirmation_request({'intent': 'teach_mode', 'enable': True})
    assert request.startswith("Not done yet. I understood 'teach_mode' (enable=True)")
    assert 'conferma' in request
