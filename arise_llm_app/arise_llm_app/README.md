# arise_llm_app (Python package)

## Overview
Source of the `llm_app` ROS 2 skill: a lifecycle node serving the `/skill/llm_app` action
(`arise_llm_app_msgs/action/LlmApp`) that turns a sentence (or an already structured intent) into a
call to one of the services the robot declares as skills. The NL logic (`intent_classifier`,
`ollama_client`) is ROS-free; the ROS wiring lives in `skill_impl`, `service_dispatch` and
`system_status`. `chatlive` and `Voice_command_node` are action clients (typed / spoken front-ends).
Package-level usage, command examples and troubleshooting are in [`../README.md`](../README.md).

## Interface
- Console scripts (`../setup.py`): `start_skill` → `start_skill.py:main`, `chatlive` →
  `chatlive.py:main`, `Voice_command_node` → `Voice_command_node.py:main`, `audio_diagnostic` →
  `audio_diagnostic.py:main`.
- `[skill_impl.py:LlmAppSkillImpl]` lifecycle node `skill_llm_app` (renamed to `llm_app` by launch/llm_app.launch.py); action server `/skill/llm_app`;
  `run_skill(skill_data, goal_handle=None) -> str`; publishes `/diagnostics` every 1 s;
  parameters `joint_states_topic` and `camera_image_topic` (default empty: no line in the
  status; a robot sets them in its own launch_pal file, see `../config/00-defaults.yml`).
- `[intent_classifier.py]` `parse_structured_intent`, `is_stop`, `is_negated`, `describe_intent`,
  `is_confirmation`, `confirmation_request`, `take_pending`;
  constant `CONFIRM_WINDOW_S = 15.0`.
- `[ollama_client.py]` `ask_ollama(text, logger=None)`, `preload_model`, `unload_model`;
  `OLLAMA_MODEL` (env `LLM_APP_MODEL`, default `gemma4:12b`), `OLLAMA_URL` (from env `OLLAMA_HOST`,
  default `localhost:11434`),
  `KEEP_ALIVE = -1`, `PRELOAD_TIMEOUT_S = 180`.
- `[service_dispatch.py:ServiceDispatcher]` `dispatch(json_data) -> str`: `system_status`, or the
  service of the declared skill, with its `timeout_s`.
- `[skills.py]` `load_skills(logger)`: the services declared as skills in the installed packages'
  `package.xml`; `read_fields`, `make_request`, `prompt_rules`. Every intent but `system_status` comes from here, see
  [Adding a robot skill](../README.md#adding-a-robot-skill).
- `[system_status.py:SystemStatusChecker]` `check() -> str`: one line per declared skill (service
  ready or not), plus joint states and camera when their topic is set; `STALE_AFTER_SEC = 5.0`.
- `[chatlive.py]` `LlmChatClient`, `check_ollama`, `run_health_check`, `main`.
- `[Voice_command_node.py:VoiceCommandNode]` parameters `whisper_model`, `rms_threshold`,
  `silence_sec`, `min_speech_sec`, `calibrate_sec`, `noise_factor`, `rms_floor`, `language`,
  `device_index`, `sample_rate`.

## Invariants
- Every failure string returned by `run_skill`/`dispatch` starts with `Error`, or equals
  `"No valid JSON obtained from the model"`; `on_request_exec` maps exactly those to
  `std_skills Result.error_code = ROS_EOTHER` [skill_impl.py:_is_failure, on_request_exec].
- Resolution order in `run_skill`: pending confirmation → structured JSON intent → stop → negation → Ollama
  [skill_impl.py:run_skill]. Plain text is never parsed as JSON unless it starts with `{` and
  holds a string `"intent"` [intent_classifier.py:parse_structured_intent].
- An intent is held for confirmation if the LLM resolved it and its skill is not declared `confirm: false`
  (typed and spoken alike). It is held per `meta.caller`; the
  held intent is consumed by the very next message, valid for 15 s
  [skill_impl.py:run_skill, intent_classifier.py:take_pending].
- A phrase with a stop word is `stop`, never sent to the LLM, even if negated [intent_classifier.py:is_stop].
  A negated phrase is refused, never sent to the LLM; status questions are exempt
  [intent_classifier.py:is_negated].
- No robot vocabulary in this package: what a phrase means comes from the skills' descriptions and
  examples. Every value is checked against its declaration (`values`, `range`, `pattern`,
  `required_if`, `only_if`) before the call [skills.py:read_fields].
- No service is required at startup: a missing one is reported when it is used
  [service_dispatch.py:dispatch]. A goal is rejected unless the node is `active`
  [skill_impl.py:on_request_goal].
- `Voice_command_node` forwards a lone confirmation word even though it has fewer than 2 words
  [Voice_command_node.py:_is_valid_command].

## Side Effects
- Calls the services of the declared skills (with ARISE: `arise_arm_controller`'s, which move
  the arm/gripper and change the saved sequence) [service_dispatch.py:dispatch].
- HTTP POST to Ollama (`OLLAMA_URL`, 60 s timeout); preloads the model in a thread on
  configure and unloads it in `destroy_node()` [ollama_client.py, skill_impl.py:on_configure,
  destroy_node].
- When set, subscribes to `joint_states_topic` and reads publisher counts on `camera_image_topic`
  [system_status.py:SystemStatusChecker].
- `chatlive` and `Voice_command_node` send action goals to `/skill/llm_app`; the voice node records
  from the microphone and loads a Whisper model [chatlive.py:send_prompt,
  Voice_command_node.py:__init__]. `chatlive` also queries Ollama `/api/version` and `/api/tags`.

## Verification
- Run (not run here): `colcon test --packages-select arise_llm_app`
  (tests in [`../test`](../test): intent classifier, service dispatch, Ollama client, flake8,
  pep257, copyright).
