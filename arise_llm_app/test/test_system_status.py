# Copyright (c) 2026 Intellimech. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0

"""Tests for SystemStatusChecker with a fake node and skill clients."""

import pytest

pytest.importorskip('sensor_msgs')

from arise_llm_app import system_status  # noqa: E402
from arise_llm_app.system_status import SystemStatusChecker  # noqa: E402


class _Node:
    def __init__(self, publishers=1):
        self.publishers = publishers

    def create_subscription(self, *args, **kwargs):
        pass

    def count_publishers(self, topic):
        return self.publishers


class _Client:
    def __init__(self, name, ready=True):
        self.srv_name = name
        self._ready = ready

    def service_is_ready(self):
        return self._ready


def _skills(ready=True):
    return {'gripper': {'client': _Client('/gripper/command', ready)},
            'stop': {'client': _Client('/stop_sequence', ready)}}


def _checker(publishers=1, ready=True):
    return SystemStatusChecker(_Node(publishers), '/joint_states', '/camera/image',
                               _skills(ready), None)


def test_everything_down():
    report = _checker(publishers=0, ready=False).check()
    assert report.count('[FAIL]') == 4
    assert 'no recent messages on /joint_states' in report
    assert 'no publisher on /camera/image' in report
    assert '[FAIL] gripper — /gripper/command service not available' in report


def test_a_robot_without_topics_shows_only_its_skills():
    report = SystemStatusChecker(_Node(), '', '', _skills(), None).check()
    assert 'Joint states' not in report and 'Camera' not in report
    assert report.count('[OK]') == 2


def test_no_skill_declared():
    assert 'no robot skill declared' in SystemStatusChecker(_Node(), '', '', {}, None).check()


def test_everything_up():
    checker = _checker()
    checker._on_joint_states(None)
    report = checker.check()
    assert report.count('[OK]') == 4 and '[FAIL]' not in report


def test_joint_states_go_stale(monkeypatch):
    checker = _checker()
    monkeypatch.setattr(system_status.time, 'time', lambda: 1000.0)
    checker._on_joint_states(None)
    monkeypatch.setattr(system_status.time, 'time',
                        lambda: 1000.0 + system_status.STALE_AFTER_SEC + 1)
    assert '[FAIL] Joint states' in checker.check()


def test_each_check_is_independent():
    checker = _checker(publishers=0)
    checker._on_joint_states(None)
    report = checker.check()
    assert '[OK]   Joint states' in report and '[OK]   gripper' in report
    assert '[FAIL] Camera' in report
