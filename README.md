# arise_llm_app

Command a ROS 2 robot by chat or voice, in English or Italian, with an LLM that runs locally. `llm_app` is only the
interpreter: what the robot can do is **declared by the robot's own packages**, so connecting another robot needs no
change here.

| Package | Content |
|---|---|
| [`arise_llm_app`](arise_llm_app/README.md) | the interpreter, the chat and the voice node |
| [`arise_llm_app_msgs`](arise_llm_app_msgs/README.md) | the action `/skill/llm_app`, for programs that send commands to it |
| [`examples/lamp_robot`](examples/lamp_robot/package.xml) | the smallest robot that can be connected (not built by default) |

## Quick start, without a robot

Needs ROS 2 Jazzy (tested on Vulcanexus Jazzy) and [Ollama](https://ollama.com) running with the model:
`ollama pull gemma4:12b` (about 12 GB of GPU memory; [smaller model](arise_llm_app/README.md)).

```bash
cd ~/ros2_ws/src
git clone -b arise-v2 https://github.com/JOiiNT-LAB/arise_llm_app.git
vcs import < arise_llm_app/llm_app.repos
cd ..
colcon build --base-paths src src/arise_llm_app/examples/lamp_robot --packages-up-to arise_llm_app lamp_robot
source install/setup.bash
```

Then, one terminal each:

```bash
ros2 run lamp_robot lamp                  # the robot
ros2 launch arise_llm_app llm_app.launch.py     # log: "Robot skills: lamp, stop"
ros2 run arise_llm_app chatlive                 # type "accendi la luce", then "conferma" (or "sì")
```

The voice node also needs `pip install openai-whisper pyaudio`.

## The contract

```
ROBOT'S PACKAGES                                      llm_app (unchanged)
package.xml
  <skill>       service, parameters, limits,  ─────►  reads them at startup, describes them to the LLM
                confirmation, examples                sentence -> skill + values
  <implements>  "this package serves it"              checks the values, asks to confirm if needed
ROS 2 service  ◄───────────────────────────────────   calls it
  success, message  ───────────────────────────────►  reports the outcome
```

| The robot's side provides | `llm_app` guarantees |
|---|---|
| a ROS 2 service whose reply has `success` and `message` | it only calls declared skills |
| a `<skill>` in the [ROS4HRI format](https://ros4hri.github.io/skills/index.html) and its `<implements>` | it never sends a missing value or one outside the declared limits |
| `confirm`: whether a command understood by the LLM must be confirmed | if `confirm` is absent, it asks |
| a skill named `stop` | canceling a command calls `stop` |

Start from [`lamp_robot/package.xml`](examples/lamp_robot/package.xml); every field is explained in
[Adding a robot skill](arise_llm_app/README.md#adding-a-robot-skill). Programs can skip the language part and send a JSON
intent, e.g. `{"intent": "lamp", "lit": true}`. It is checked in the same way, but **not confirmed**: the sender must do it.

## Tested with

- `lamp_robot`, the example above.
- [`arise_arm_controller`](https://github.com/JOiiNT-LAB/arise_arm_controller) with a Franka FR3 in Gazebo and on the
  real robot. See [`ros2_arise_v2`](https://github.com/JOiiNT-LAB/ros2_arise_v2) for the complete system (ROS 2 Jazzy).

## Known limits

- **The software stop is not a safety function.** Keep the hardware emergency stop within reach. The voice node does not
  listen while its own command runs, so it cannot stop it.
- Without a `stop` skill, canceling a command does not stop the robot.
- Services only, no actions yet.
- `confirm`, `range`, `values`, `examples` and a few other fields are our additions to the ROS4HRI format.
- A wrong declaration cannot be detected: `llm_app` trusts the description and the risk it states.
- Only "stop" and negated phrases are decided before the LLM: every other phrase waits for it (about 0.3 s with
  `gemma4:12b`), and a wrong guess of a skill with `confirm: false` runs without asking.
- A phrase with "stop" in it always stops ("stop teach mode" too).

## Licence

[Apache-2.0](LICENSE), copyright 2026 Intellimech. Maintainer: Leandro Pitturelli. Changes: [CHANGELOG.md](CHANGELOG.md).
