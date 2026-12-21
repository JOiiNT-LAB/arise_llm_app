#!/usr/bin/env python3
# Copyright (c) 2026 Intellimech. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0

"""Connection checks of the "system_status" intent: one line per declared skill (is its service
up?), plus the joint states and the camera when their topic parameter is set (empty = no line).
"""

import time

from sensor_msgs.msg import JointState

STALE_AFTER_SEC = 5.0


class SystemStatusChecker:

    def __init__(self, node, joint_states_topic, camera_image_topic, skills, callback_group):
        self._node = node
        self._joint_states_topic = joint_states_topic
        self._camera_image_topic = camera_image_topic
        self._skills = skills
        self._last_joint_state_time = None
        if joint_states_topic:
            node.create_subscription(
                JointState, joint_states_topic, self._on_joint_states,
                10, callback_group=callback_group,
            )

    def _on_joint_states(self, msg):
        self._last_joint_state_time = time.time()

    def check(self) -> str:
        rows = []
        if self._joint_states_topic:
            ok = (self._last_joint_state_time is not None
                  and time.time() - self._last_joint_state_time < STALE_AFTER_SEC)
            rows.append(("Joint states", ok, f"{self._joint_states_topic} active" if ok
                         else f"no recent messages on {self._joint_states_topic}"))
        if self._camera_image_topic:
            ok = self._node.count_publishers(self._camera_image_topic) > 0
            rows.append(("Camera", ok, f"publisher found on {self._camera_image_topic}" if ok
                         else f"no publisher on {self._camera_image_topic}"))
        for skill_id, skill in sorted(self._skills.items()):
            client = skill['client']
            ok = client.service_is_ready()
            rows.append((skill_id, ok, f"{client.srv_name} service "
                         + ("ready" if ok else "not available")))

        lines = ["System status:"]
        for label, ok, detail in rows:
            mark = "[OK]  " if ok else "[FAIL]"
            lines.append(f"  {mark} {label} — {detail}")
        if not self._skills:
            lines.append("  [FAIL] no robot skill declared")
        return "\n".join(lines)
