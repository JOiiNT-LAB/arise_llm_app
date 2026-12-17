# Changelog

## 0.1.0 (2026-12-17)

First release as a repository of its own, extracted with its history from
[`ros2_arise_vulcanexus`](https://github.com/JOiiNT-LAB/ros2_arise_vulcanexus).

- Commands a robot through the skills it declares in the ROS4HRI format, with no robot-specific package needed.
- English and Italian, typed or spoken: keyword rules first, then a local LLM (Ollama, `gemma4:12b`).
- Values checked against the declaration; confirmation of risky or undeclared-risk commands.
- `examples/lamp_robot`: the smallest robot that can be connected.
