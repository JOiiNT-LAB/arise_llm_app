# Changelog

## Unreleased (arise-v2)

- Repository renamed `llm_app` → `arise_llm_app` (the old URL redirects).
- Packages renamed: `llm_app` → `arise_llm_app`, `llm_app_skill_msgs` → `arise_llm_app_msgs`. **The action type
  changes** to `arise_llm_app_msgs/action/LlmApp`: clients (chat, voice, gestures, web page) must be rebuilt with it.
  The action name `/skill/llm_app`, the skill id `llm_app`, the node name, the launch file `llm_app.launch.py` and
  the executables are unchanged.
- `CONTRIBUTING.md` added: `ament_copyright` expects it next to the Apache LICENSE. `test_copyright` still fails
  as in v1: 18 source files have no copyright header.
- **No robot words in `llm_app` any more.** The keyword rules for the arm (gripper, marker, save pose, teach mode, ...)
  are gone: every phrase but "stop" and negated ones goes to the LLM, which reads the skills' descriptions and
  examples. Measured before removing them: `gemma4:12b` alone 40/40 on the phrases the rules covered (rules 36/40).
  Effects: a phrase resolved by the LLM to a skill with `confirm: true` asks "conferma" (typed or spoken); any
  phrase with "stop" stops ("stop teach mode" too: say "disattiva la guida manuale"); `VOICE_CONFIRM_INTENTS`,
  `parse_intent_rule_based` removed, `is_stop` added.
- "Is everything connected?" lists one line per declared skill (service up or not). The joint states and camera
  lines appear only when `joint_states_topic` / `camera_image_topic` are set: they are empty by default, a robot
  package sets them through the launch_pal resource `pal_configuration.arise_llm_app`.

## Unreleased (v1)

- "Save the pose relative to the red cube" (or above, near, ...) goes to the LLM: the keyword rules saved it relative
  to the robot base without saying so.
- "sì", "si" and "yes" confirm like "conferma" (only the very next message, within 15 s, as before).
- "prendi il pezzo", "grab the object" (no colour or kind) close the gripper through the rules: the LLM turned the
  first into picking a "piece", which the camera could find anywhere.

## 0.1.0 (2026-12-17)

First release as a repository of its own, extracted with its history from
[`ros2_arise_vulcanexus`](https://github.com/JOiiNT-LAB/ros2_arise_vulcanexus).

- Commands a robot through the skills it declares in the ROS4HRI format, with no robot-specific package needed.
- English and Italian, typed or spoken: keyword rules first, then a local LLM (Ollama, `gemma4:12b`).
- Values checked against the declaration; confirmation of risky or undeclared-risk commands.
- `examples/lamp_robot`: the smallest robot that can be connected.
