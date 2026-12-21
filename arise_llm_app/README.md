# 🤖 LLM App - Natural Language Robot Control

An intelligent system that converts **natural language commands** into ROS2 actions for controlling a robot. It works with any robot that [declares its skills](../README.md#the-contract); the examples below use the ones of [`arise_arm_controller`](https://github.com/JOiiNT-LAB/arise_arm_controller) (UR10e, Franka FR3).

For a complete system built around it, see the [architecture of `ros2_arise_vulcanexus`](https://github.com/JOiiNT-LAB/ros2_arise_vulcanexus/blob/main/docs/architecture.md#natural-language-layer).

---

## 🎯 What It Does

`llm_app` is an application that allows you to control the robot using natural language phrases:

```
"Save home position"
      ↓
   [LLM - Gemma 4]
      ↓
ROS2 Service Call
      ↓
🤖 Robot executes
```

It turns a sentence into a call to one of the skills the robot declares. With the ARISE arm
(skills declared by `arise_arm_interfaces`) they are:

| Intent | Description | Example |
|--------|-------------|---------|
| **save_pose** | Save arm position | "Save this position" |
| **save_gripper** | Save gripper action to sequence | "Save gripper open" |
| **gripper** | Move gripper NOW (no save) | "Open hand" |
| **clear_poses** | Delete all saved poses | "Clear everything" |
| **execute_tasks** | Execute saved sequence | "Execute tasks" |
| **stop** | Stop the running sequence and cancel the trajectory (`/stop_sequence`) | "Stop", "ferma tutto" |
| **system_status** | Report which skills, joint states and camera are up | "Is everything connected?" |
| **relock_marker** | Re-lock the ArUco marker pose (object was moved during teaching) | "Re-lock the marker" |
| **teach_mode** | Hand-guiding on/off (robots whose profile has a `teach_mode_controller`: `fr3_real`) | "Enable teach mode", "disattiva la guida manuale" |

**Confirmation:** only "stop" and negated phrases are decided without the LLM ("stop" runs at once, a negated phrase
is refused). Every other phrase goes to the LLM, and a skill not declared `confirm: false` (with ARISE:
`execute_tasks`, `clear_poses`, `teach_mode`, `pick_object`) is only announced (`Not done yet. I understood ...: reply
"conferma" (or "sì") within 15 s to do it.`); the next message must be `conferma` (or `confermo`, `confirm`, `sì`,
`si`, `yes`), anything else drops it. The voice node lets a lone confirmation word through.

Non-language front-ends send the intent itself instead of a sentence: `skill_data` holding a JSON
object with a string `"intent"` (e.g. `{"intent": "save_pose", "save_mode": 0}`) skips the LLM and goes straight to the dispatcher, which validates it like any other intent. The
hand gesture commander ([`arise_hand_gestures`](https://github.com/JOiiNT-LAB/arise_hand_gestures)) works this way. Plain
text is never read as JSON.

Every failure (a result `value` starting with `Error`, or no JSON from the model) also sets the
result's `std_skills/Result.error_code` to `ROS_EOTHER`, with the text in `error_msg`, so
programmatic callers need not parse the text. The goal's `meta.caller` is logged.

---

## 🏗️ Architecture

`skill_impl.py` (`LlmAppSkillImpl`, a lifecycle node) is a thin orchestrator: it creates the ROS2
clients in `on_configure()` and hands them to dedicated, mostly ROS-free modules instead of
implementing the logic itself:

```
┌──────────────────────────────────────────────────────────────────┐
│                    Input sources (either one)                    │
│  chatlive.py (typed) ──┐                          ┌─ Voice_command_node.py (spoken,
│  ActionClient          │                          │  Whisper STT, optional)
└─────────────────────────┼──────────────────────────┼─────────────┘
                          ↓                          ↓
                 /skill/llm_app  (ActionServer, served by skill_impl.py)
                          ↓
┌─────────────────────────────────────────────────────────────────┐
│              skill_impl.py — LlmAppSkillImpl.run_skill()         │
│                                                                   │
│  0. intent_classifier.parse_structured_intent(text)              │
│     skill_data already a JSON intent → used as is                │
│  1. intent_classifier.is_stop / is_negated(text)                 │
│     "stop" → stop at once; negated phrase → refused              │
│  2. ollama_client.ask_ollama(text, skills)                       │
│     text + the declared skills → Ollama/Gemma 4 → JSON           │
│                       ↓                                          │
│  3. service_dispatch.ServiceDispatcher.dispatch(json_data)       │
│     JSON → the service of the declared skill                    │
│     (system_status intent → system_status.SystemStatusChecker    │
│      instead, no service call)                                  │
└─────────────────────────────────────────────────────────────────┘
                          ↓
      ┌──────────┬───────────────┬────────────────┬───────────────┐
      ↓          ↓               ↓                ↓                ↓
/save_pose  /gripper/command  /execute_saved_tasks  /pick_object  ...
                     (with ARISE: arise_arm_controller, arise_object_locator)
```

| Module | Responsibility |
|--------|-----------------|
| `skill_impl.py` | Lifecycle node, action server, wires the modules below together |
| `intent_classifier.py` | Stop, negation and confirmation (no ROS/network dependency) + `describe_intent()` for action feedback |
| `ollama_client.py` | `ask_ollama()`: prompt with the declared skills + Ollama HTTP call |
| `skills.py` | Reads the skills declared by the robot's packages, checks their values, describes them to the LLM |
| `service_dispatch.py` | `ServiceDispatcher.dispatch()` — calls the service of the declared skill |
| `system_status.py` | `SystemStatusChecker` — one line per declared skill, plus joint states and camera if configured |
| `chatlive.py` | Interactive typed chat (`ActionClient`) + startup health check |
| `Voice_command_node.py` | Optional spoken-command front-end (Whisper STT), same `/skill/llm_app` action client |
| `audio_diagnostic.py` | Standalone helper to find a working microphone device/sample-rate for `Voice_command_node.py` |

---

## 📚 Main Components

### 1️⃣ `skill_impl.py` - Skill Core

**Main function:** thin lifecycle-node orchestrator — creates the ROS2 clients in
`on_configure()`, then on every goal delegates to `intent_classifier`/`ollama_client` (text → JSON)
and `service_dispatch.ServiceDispatcher` (JSON → ROS2 service call). See [Architecture](#-architecture)
above for the module breakdown.

```python
class LlmAppSkillImpl(Node):
    def run_skill(self, skill_data, goal_handle=None):
        if intent_classifier.is_stop(skill_data):
            json_data = {"intent": "stop"}
        else:
            json_data = ollama_client.ask_ollama(skill_data, skills=self._skills)
        self._publish_feedback(goal_handle, intent_classifier.describe_intent(json_data))
        return self._dispatcher.dispatch(json_data)
```

Real order: pending confirmation, structured JSON intent, stop, negation check, then Ollama (see [arise_llm_app/README.md](./arise_llm_app/README.md#invariants)).

#### Complete Flow

```
Input: "Save position relative to marker"
         ↓
ollama_client.ask_ollama()
  - prompt with the declared skills (descriptions + examples) → Ollama/Gemma 4 → JSON
         ↓
service_dispatch.ServiceDispatcher.dispatch(json_data)
  - intent: "save_pose"
  - save_mode: 1
  - reference_frame: "aruco_marker"
         ↓
SavePose.Request() → /save_pose service
         ↓
Output: "Saved 'voice_saved_pose' (relative: <end_effector_frame> w.r.t. aruco_marker). Total entries: N. [aggancio: ...]"
```

---

### 2️⃣ `chatlive.py` - Interactive Chat

**What it does:** User-friendly interface to send robot commands

```bash
$ ros2 run arise_llm_app chatlive        # here with robot:=ur10e

==================================================
🤖 ROS2 LLM AI ROBOTIC ASSISTANT
==================================================
Welcome! You can send natural language commands to the robot.
...
Type 'exit' or 'quit' to finish.
...                                 (health check + system status, see below)

Prompt >>> Save home position
🤖 Robot Response: Saved 'voice_saved_pose' (absolute: tool0 w.r.t. base_link). Total entries: 1.

Prompt >>> Close hand
🤖 Robot Response: Robotiq set to … (Logical input: 0.00), reached …

Prompt >>> Execute tasks
🤖 Robot Response: Executed 1 tasks: 1 OK, 0 failed.
```

**How it works:**
1. Reads input from terminal
2. Creates ActionClient
3. Sends goal to `/skill/llm_app`
4. Prints live feedback while the action is running (see below)
5. Waits for result
6. Prints response

**Live feedback:** before dispatching the ROS2 service call, `skill_impl.py` publishes a
human-readable description of the resolved intent through the action's `feedback` channel (until
now unused), and `chatlive` prints it as soon as it arrives — so you see *what* is being executed,
not just the final result. This is especially useful for `execute_tasks`, which can take up to 10 minutes
with otherwise no feedback:
```
Prompt >>> Execute tasks
⚙️  Processing command...
   → ▶️  Executing saved task sequence (this can take a while)...
🤖 Robot Response: Executed 3 tasks: 3 OK, 0 failed.
```
If the deterministic classifier can't resolve the phrase and falls back to Ollama, an extra
feedback line appears first (`🤔 Interpreting command via Ollama (gemma4:12b)...`).

**Model kept loaded:** Ollama unloads an idle model after 5 minutes, and reloading Mistral 7B on a
6 GB GPU takes 30-60 s, longer than the client's 60 s timeout allows for. So the skill preloads
the model when it is configured (log: `LLM gemma4:12b loaded in ... s.`), every request keeps it
loaded with no expiry (`keep_alive: -1`), and the skill unloads it when it exits. If the skill
was killed instead, `ollama stop gemma4:12b` frees the GPU memory.

**Startup health check:** before showing the prompt, `chatlive` now checks Ollama (server reachable + `gemma4:12b` model pulled) and the ROS side (`/skill/llm_app` action server, the services of the declared skills), printing `[OK]`/`[FAIL]` for each:
```
🩺 Health check...
  [OK]   Ollama server
  [OK]   Model 'gemma4:12b'
  [OK]   /skill/llm_app (action server)
  [FAIL] /execute_saved_tasks - not found within the timeout
  [OK]   /gripper/command
  [OK]   /save_pose

⚠️  Some checks failed: the corresponding commands may not respond. Check that
'bringup.launch.py' was launched with enable_llm:=true and that all nodes had time to start up.
```
It doesn't block the chat — you can still type commands even if something failed — but it tells you *up front* which ones will likely fail, instead of silently timing out after you type them.

**Connected systems check:** right after the health check, `chatlive` automatically sends `"status"`
through the normal action pipeline (same as typing it yourself) and prints which subsystems are
actually connected: one line per declared skill (is its service up?), plus joint states and camera
when the robot's configuration names their topics (ARISE does, in `arise_arm_controller`'s
`config/llm_app/50-arise_arm.yml`):
```
   → 📡 Checking connected systems...
System status:
  [OK]   Joint states — /joint_states active
  [FAIL] Camera — no publisher on /camera/camera/color/image_raw
  [OK]   gripper — /gripper/command service ready
  ...
```
You can ask for it again at any time during the conversation, e.g. `"is everything connected?"`,
`"system status"`, `"stato sistema"` — see [Intent: `system_status`](#intent-system_status) below.

---

### 3️⃣ `Voice_command_node.py` / `audio_diagnostic.py` - Voice Control (optional)

Spoken alternative to `chatlive.py`, feeding the same `/skill/llm_app` action server — not started
by `bringup.launch.py`, run manually when wanted:
```bash
# find a working microphone device/sample-rate first
ros2 run arise_llm_app audio_diagnostic

# then, e.g. with the suggested parameters
ros2 run arise_llm_app Voice_command_node --ros-args \
  -p device_index:=0 -p sample_rate:=44100 -p whisper_model:=base -p language:=en
```
**How it works:** records the microphone continuously, uses an RMS-threshold voice activity
detector (`silence_sec`, `min_speech_sec`; the speech threshold is calibrated at startup from `calibrate_sec` seconds of background noise — stay silent — as `noise_factor` × noise, at least `rms_floor`; `calibrate_sec:=0` uses the fixed `rms_threshold`) to isolate one spoken phrase
at a time, resamples it to 16kHz and transcribes it with local [Whisper](https://github.com/openai/whisper)
(`whisper_model`, default `base`). Transcriptions that are too short or match known
noise/hallucination phrases (`"you"`, `"thanks"`, `"hmm"`, ...) are discarded before being sent to
`/skill/llm_app` — from there it goes through the exact same
`intent_classifier`/`ollama_client`/`service_dispatch` pipeline as a typed command.

Requires `pyaudio` and `openai-whisper`: not declared in `package.xml`, but already installed in
the container image (see `Dockerfile.jazzy` — `portaudio19-dev` + `pip install openai-whisper pyaudio
sounddevice librosa`), with PulseAudio wired to the host microphone by `entrypoint_jazzy.sh`. Outside that
image, install them manually (`pip install pyaudio openai-whisper`) — if either is missing the node
logs an error and stops initialising instead of crashing (the process keeps running but never listens).

---

## 💡 How the LLM Works

### Model Used
- **Provider:** Ollama (local) — started automatically by the container's `entrypoint_jazzy.sh`
  (`ollama serve`, log in `/tmp/ollama.log`), which also pulls `gemma4:12b` on first start
- **Model:** Gemma 4 12B, reasoning off (about 9 GB of GPU memory)
- **URL:** `http://localhost:11434/api/generate`

### Intelligent Prompt

Every phrase but "stop" and negated ones goes to the LLM (see [Architecture](#-architecture)). For
`"Save position relative to the marker"`, `ollama_client.ask_ollama()` sends the instructions and the
declared skills (descriptions + examples, condensed here) to Ollama:

```
You are an AI that converts natural language instructions into ROS2 service calls
for a robot arm and a gripper.

Output JSON with:
{
  "intent": "clear_poses" | "execute_tasks" | ... (the declared skills) | "system_status" | "none"
}

Skills of this robot (from their declarations: "clear_poses", "execute_tasks", "gripper", ...):
   * "save_pose": Save, record or remember where the ARM is now ...
     JSON: {"intent": "save_pose", "save_mode": <0 | 1>, "reference_frame": <string>, "task_name": <string>}

User: "Save position relative to the marker"
ONLY JSON.
```
See [`ollama_client.py`](arise_llm_app/ollama_client.py) for the exact prompt (per-intent rules)
and the skills' `package.xml` for theirs.

**Ollama Response:**
```json
{
  "intent": "save_pose",
  "save_mode": 1,
  "task_name": "save_marker_relative",
  "reference_frame": "aruco_marker"
}
```

---

## 🚀 Startup

### 1. Launch the node (Terminal 1)
```bash
# any supported robot works the same way, e.g. robot:=ur10e or robot:=fr3
ros2 launch arm_gz_bringup bringup.launch.py robot:=ur10e
```

`enable_llm` defaults to `true`, so this automatically starts `llm_app` as well (delayed 3s to let the other control nodes come up first).

### 2. Interactive Chat (Terminal 2)
```bash
ros2 run arise_llm_app chatlive
```

Or skip the second terminal entirely with `open_chat:=true` on the same launch command — it opens `chatlive` automatically in a new `terminator` window (needs X11/DISPLAY, same as RViz/Gazebo):
```bash
ros2 launch arm_gz_bringup bringup.launch.py robot:=ur10e open_chat:=true
```

### 3. Or: Send commands directly (Terminal 3)
```bash
ros2 action send_goal /skill/llm_app arise_llm_app_msgs/action/LlmApp \
  "skill_data: 'save current position'"
```

---

## 📝 Command Examples

The commands below are the ARISE arm's: its skills are declared by `arise_arm_interfaces` (and
`locate_object` by `arise_object_locator`), not by this package. Another robot has its own.

### Save Poses

| Command | Mode | Effect |
|---------|------|--------|
| `"Save home position"` | Mode 0 (Absolute) | Save fixed global position |
| `"Save grasp relative to marker"` | Mode 1 (Marker) | Save pose relative to ArUco marker |
| `"Save relative to camera"` | — | Refused with an explanation: there is no camera-relative mode (the camera moves with the arm) |

### Gripper

| Command | Effect | Note |
|---------|--------|------|
| `"Open hand"` | Gripper opens NOW | intent: "gripper" |
| `"Close hand"` | Gripper closes NOW | intent: "gripper" |
| `"Save hand open"` | Save open in sequence | intent: "save_gripper" |
| `"Save hand closed"` | Save close in sequence | intent: "save_gripper" |

### Tasks

| Command | Effect |
|---------|--------|
| `"Execute tasks"` | Execute saved sequence |
| `"Clear everything"` | Delete all poses |

### System Status

| Command | Effect |
|---------|--------|
| `"Is everything connected?"` | Report which skills, joint states and camera are up |

### Marker

| Command | Effect |
|---------|--------|
| `"Re-lock the marker"` | Re-acquire the ArUco marker pose (object was moved during teaching) |

---

## 🔧 Detailed Intents

Declared by `arise_arm_interfaces/package.xml` (descriptions, values, examples); only
`system_status` is `llm_app`'s own.

### Intent: `save_pose`

Save current arm position relative to the robot base (mode 0) or to the ArUco marker (mode 1):

**Mode 0 - Absolute (World Frame)**
```json
{
  "intent": "save_pose",
  "save_mode": 0,
  "task_name": "home",
  "reference_frame": ""
}
```
→ Save fixed coordinates relative to the robot's `base_frame` from its profile (`base_link` on ur10e, `fr3_link0` on fr3, `panda_link0` on fr3_real)

**Mode 1 - Relative to ArUco Marker**
```json
{
  "intent": "save_pose",
  "save_mode": 1,
  "task_name": "grasp_marker",
  "reference_frame": "aruco_marker"
}
```
→ Save offset relative to marker (dynamic picking!)

**No camera-relative mode.** The camera is mounted on the arm, so the gripper is always at the
same offset from it and such a pose would carry no information. Phrases that mention the
camera (`"save relative to the camera"`) are answered with an explanation and call no service,
instead of silently saving relative to the base.

---

### Intent: `save_gripper`

Save gripper action to sequence (executed with `execute_tasks`)

```json
{
  "intent": "save_gripper",
  "command": "close" | "open" | "move",
  "position": 0.0 to 1.0
}
```

**Examples:**
- `"Save hand open"` → `{"command": "open", "position": 1.0}`
- `"Save hand at 50%"` → `{"command": "move", "position": 0.5}`
- `"Save hand closed"` → `{"command": "close", "position": 0.0}`

---

### Intent: `gripper`

Move gripper **IMMEDIATELY** (no save to sequence)

```json
{
  "intent": "gripper",
  "command": "open",
  "position": 1.0
}
```

→ `"Open hand"` → Gripper opens now, without saving

---

### Intent: `system_status`

Report what is connected — no service call to the robot, just local checks:

```json
{
  "intent": "system_status"
}
```

- **One line per declared skill**: OK if its service is available.
- **Joint states** (only if `joint_states_topic` is set): OK if it published a message in the last 5 s.
- **Camera** (only if `camera_image_topic` is set): OK if something publishes on it.

```
Prompt >>> Is everything connected?
🤖 Robot Response: System status:
  [OK]   Joint states — /joint_states active
  [FAIL] Camera — no publisher on /camera/camera/color/image_raw
  [OK]   clear_poses — /clear_saved_poses service ready
  ...
```

---

### Intent: `clear_poses` & `execute_tasks`

**clear_poses:**
```bash
"Clear everything" → Delete all saved poses
```

**execute_tasks:**
```bash
"Execute tasks" → Execute all saved poses + gripper actions in order
```

---

### Intent: `relock_marker`

Re-acquires the ArUco marker pose lock, without saving anything — for when the tracked object is
moved mid-teaching (the initial lock happens automatically, this just redoes it):

```json
{
  "intent": "relock_marker"
}
```

Calls `/relock_marker` (served by `arise_arm_controller`'s `task_saving_node_complete`). Requires
a recent enough version of that node — if the service isn't available, the response says so instead
of timing out silently:
```bash
"Re-lock the marker" → /relock_marker Trigger service
```

⚠️ Not to be confused with `"save position relative to the marker"` — that's `save_pose` with
`save_mode: 1`, a different intent.

---

### Intent: `teach_mode`

Switches hand-guiding on or off, so poses can be taught by moving the arm by hand:

```json
{
  "intent": "teach_mode",
  "enable": true
}
```

Calls `/set_teach_mode` (`std_srvs/SetBool`, served by `task_executor_node_complete`), which
deactivates or reactivates the profile's `teach_mode_controller`. Only `fr3_real` has one: on the
other robots the service refuses, and it also refuses while a sequence is running
(`/execute_saved_tasks` is in turn refused while teach mode is on). A
missing service is reported instead of blocking. "teach mode" alone, without on or off, is refused
(an example in its declaration). Any phrase with "stop" stops the sequence instead: say "teach mode
off" or "disattiva la guida manuale", not "stop teach mode".

---

## 📊 Realistic Workflow: Picking

### Step 1: Start system
```bash
# Terminal 1
ros2 launch arm_gz_bringup bringup.launch.py robot:=ur10e enable_realsense:=true

# Terminal 2
ros2 run arise_llm_app chatlive
```

### Step 2: Teach picking

```
Prompt >>> Save home position
🤖 Saved 'voice_saved_pose' (absolute: tool0 w.r.t. base_link). Total entries: 1.

# Move the arm near the marker OUTSIDE the chat (there is no "move" intent):
# e.g. publish on /target_cartesian_pose, stamped with the robot's base frame

Prompt >>> Save this position relative to marker
🤖 Saved 'voice_saved_pose' (relative: tool0 w.r.t. aruco_marker). Total entries: 2. [aggancio: ...]

Prompt >>> Save hand closed
🤖 Saved gripper action: close (auto). Total entries: 3.

Prompt >>> Save home position
🤖 Saved 'voice_saved_pose' (absolute: tool0 w.r.t. base_link). Total entries: 4.
```

### Step 3: Execute automatic picking

```
Prompt >>> Execute tasks
🤖 Executed 4 tasks: 4 OK, 0 failed.
```

---

## 🛠️ Configuration

### LLM Model

Set by environment variables, read when `ollama_client.py` is imported:

| Variable | Default | Meaning |
|----------|---------|---------|
| `LLM_APP_MODEL` | `gemma4:12b` | Ollama model that reads every phrase |
| `OLLAMA_HOST` | `localhost:11434` | Ollama server (`host`, `host:port` or `http://host:port`) |

To change model:
```bash
ollama pull mistral  # download
LLM_APP_MODEL=mistral ros2 launch ...
```
On a GPU with less than about 12 GB use `mistral` (7B, about 7 GB). On 104 EN/IT phrases given
straight to the LLM (2026-12-15) `gemma4:12b` got 103 right at 0.20 s each, `mistral` 96 at 0.13 s;
Mistral mostly failed on requests the robot cannot do ("move the arm up" opened the gripper).
Without keyword rules (2026-12-21), `gemma4:12b` alone got 63 of 68 arm phrases right; the 5 misses were
ordinary speech or two-action requests, mostly to skills that ask "conferma". Prefer it over `mistral`.

If Ollama also runs on the host, it holds port 11434 and the container uses it: pull the model there.
`chatlive.py` imports the model and the server URL from `arise_llm_app/ollama_client.py`, so there is no separate copy to change.

### Required ROS2 Services

None is required: `llm_app` uses the services of the skills it finds declared, and reports a missing one
when it is used. With `arise_arm_controller` they are:

- `/save_pose` (arise_arm_interfaces/SavePose) — declared as a skill
- `/save_gripper_action` (arise_arm_interfaces/GripperCommand) — declared as a skill
- `/gripper/command` (arise_arm_interfaces/GripperCommand) — declared as a skill
- `/clear_saved_poses` (std_srvs/Trigger) — declared as a skill
- `/execute_saved_tasks` (std_srvs/Trigger) — declared as a skill
- `/relock_marker` (std_srvs/Trigger) — declared as a skill
- `/set_teach_mode` (std_srvs/SetBool) — declared as a skill
- `/stop_sequence` (std_srvs/Trigger) — declared as a skill; also called when a goal is canceled

---

## 🐛 Troubleshooting

`chatlive`'s startup health check (see above) now catches most of the rows below automatically and tells you which one failed — check its `[FAIL]` lines first.

| Error | Cause | Solution |
|-------|-------|----------|
| `LLM skill server is not available` | llm_app not launched, or still in its 3s startup delay | `ros2 launch arm_gz_bringup bringup.launch.py robot:=<ur10e\|fr3>`, wait a few seconds |
| `Ollama connection refused` | Ollama not running/reachable in the container | check `curl http://localhost:11434/api/version`; `ollama serve` if needed |
| `No valid JSON obtained from the model` | Prompt misinterpreted by the local model | Improve instructions in `ollama_client.ask_ollama()`, or try a larger model |
| `Error: /<service> not available.` | `arise_arm_controller` not active, or too old to offer it | Launch main system (`bringup.launch.py`) |
| `Voice_command_node` exits right after startup with an error | `pyaudio` or `openai-whisper` not installed, no supported microphone sample rate, or the microphone cannot be opened | `pip install pyaudio openai-whisper`; run `ros2 run arise_llm_app audio_diagnostic` to find a working `device_index`/`sample_rate` |

---

## 📖 Compile and Install

```bash
cd ~/ros2_ws
colcon build --packages-select arise_llm_app
source install/setup.bash
```

---

## Adding a robot skill

What the robot can do is not written in `llm_app`: it is declared by the robot's packages, in the
[ROS4HRI skill format](https://ros4hri.github.io/skills/index.html), and read at startup.

1. In the `package.xml` of the package that defines the service, add a `<skill>`
   (smallest example: [`lamp_robot`](../examples/lamp_robot/package.xml); a full one:
   [`arise_arm_interfaces`](https://github.com/JOiiNT-LAB/arise_arm_controller)).
2. In the `package.xml` of the package that serves it, add
   `<implements type="skill" package="<interface package>" id="<skill id>" />`.
3. Build both, restart `llm_app` and check its log line `Robot skills: ...`; a definition that
   cannot be used is ignored, with the reason.

Beyond the standard fields, `llm_app` reads: per parameter `required`, `required_if`, `only_if`
(refused unless the other parameter has that value), `values`, `range`, `pattern` (regular expression
for the whole string), `fallback` (used when the value is missing or invalid), `field` (name of the
request field, if it differs from the parameter's); per skill `confirm` (if absent, a command understood by the LLM waits for "conferma"),
`timeout_s` (10 s) and `examples`. Give examples for both directions of an action (grab and
release): with one only, Mistral tends to answer it for the other too. A request to refuse goes in
the examples, not in the description, where it makes Mistral refuse valid requests as well.

Limits: services only (no actions yet), answering with `success` and `message`. Still written in
`llm_app`: `system_status`, and the words for "stop" and for a negation (EN/IT), decided before the LLM.
Canceling a goal calls the skill named `stop`: without it the robot is not stopped.

---

## 📐 Contract

### Interface
- Action server `/skill/llm_app` (`arise_llm_app_msgs/action/LlmApp`), served by the lifecycle
  node `LlmAppSkillImpl` [arise_llm_app/skill_impl.py:LlmAppSkillImpl].
- Console scripts `start_skill`, `chatlive`, `Voice_command_node`, `audio_diagnostic` [setup.py:entry_points].
- Parameters `joint_states_topic`, `camera_image_topic` [default empty in arise_llm_app/skill_impl.py: no status line; a robot package sets them through the launch_pal resource `pal_configuration.arise_llm_app`].
- Subdirectories: [`./arise_llm_app/README.md`](arise_llm_app/README.md) (Python sources),
  [`./launch/README.md`](launch/README.md) (launch description).

### Invariants
- Failures are strings starting with `Error` (or `No valid JSON obtained from the model`) and set
  `error_code = ROS_EOTHER` [arise_llm_app/skill_impl.py:_is_failure].
- A phrase resolved by the LLM to a skill not declared `confirm: false` needs a `conferma` within 15 s,
  typed or spoken [arise_llm_app/intent_classifier.py:CONFIRM_WINDOW_S; `confirm` of the declared skills].
- module/llm_app_module.yaml is the skill module descriptor.
- Full list: [`arise_llm_app/README.md`](arise_llm_app/README.md#invariants).

### Side Effects
- Calls the `arise_arm_controller` services (moving the arm/gripper, editing the saved sequence)
  and talks to Ollama on `localhost:11434` (preload on configure, unload on exit)
  [arise_llm_app/service_dispatch.py:dispatch, arise_llm_app/ollama_client.py].

### Verification
- Run (not run here): `colcon test --packages-select arise_llm_app`

---

## 🎓 References

- **Ollama:** https://ollama.ai
- **ROS2 Lifecycle Nodes:** https://docs.ros.org/en/jazzy/Concepts/Intermediate/About-Lifecycle-Nodes.html
- **ROS2 Action:** https://docs.ros.org/en/jazzy/Tutorials/Intermediate/Writing-an-Action-Server-Client.html
- **Whisper (voice STT):** https://github.com/openai/whisper
