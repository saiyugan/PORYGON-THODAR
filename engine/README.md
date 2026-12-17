# K! Hacks Engine — v0.3 simulation scenarios (schema 0.1)

## What it does

The Engine sends the same provisional telemetry JSON to every connected program over a WebSocket. It targets 10 messages per second (10 Hz). Its four simulated measurements begin at fixed baseline values and then change gradually within illustrative bounds. They are demonstration data, not medical data.

Each client has an independent sender task and a one-message queue. If a client falls behind, the Engine replaces its stale queued update with the newest one and counts the replacement. A message already being sent cannot be replaced. The websockets send call observes its transport write flow control, so a slow sender waits in its own task while other clients continue. Sequence gaps show clients that missed queued updates.

## Files

| File | Purpose |
|---|---|
| server.py | Accepts clients and sends telemetry |
| config.py | Reads and validates host, port, and frequency |
| simulator.py | Produces smooth, bounded measurements for the normal, deteriorating and recovering scenarios |
| test_client.py | Validates telemetry, checks sequence continuity, and measures arrival rate |
| test_engine.py | Regression and WebSocket integration tests |
| requirements.txt | Pins websockets==15.0.1 |

## Baseline simulation

The first telemetry message in each server run uses the baseline values below. Each tick adds a small normally distributed random change and a gentle pull toward the baseline (a simple mean-reverting process). The internal step is capped and the state is clamped to its bounds, so a random draw cannot create a large jump or an out-of-range value. Internal fractional movements are retained between messages, then rounded only for display. The simulator advances exactly once for each generated telemetry message, before the next message is prepared.

| Measurement | First value | Illustrative bounds | Display precision | Maximum internal step per update |
|---|---:|---:|---:|---:|
| heart_rate | 82 bpm | 72–92 bpm | whole bpm | 0.65 bpm |
| spo2 | 97% | 95–99% | whole percent | 0.22 percentage points |
| temperature | 36.4 degC | 36.0–36.8 degC | one decimal place | 0.018 degC |
| resp_rate | 16 breaths/min | 12–20 breaths/min | whole breaths/min | 0.18 breaths/min |

The step limits above are for the default 10 Hz. If you change `ENGINE_HZ`, the simulator automatically resizes each step to the new time between messages, so the values drift at the same speed per second at any rate (the pull toward baseline scales with time; the random part and its cap scale with the square root of time, as in a random walk). At 20 Hz, for example, each step is about 0.71 times the 10 Hz size.

**How it behaves, in plain words.** Think of each value as a ball on a gently sloped bowl whose lowest point is the baseline. Every 0.1 s the ball gets a small random nudge (the noise) and rolls slightly back toward the middle (the pull). It wanders up and down but never runs away, and the step cap stops any single nudge from being a big jump. In a seeded 5-minute run (3,000 messages) heart rate stayed between 78 and 85 bpm, SpO2 between 96 and 98%, temperature between 36.2 and 36.5 degC, and respiratory rate between 15 and 18 breaths/min.

These ranges are illustrative values for a software demo. They are not clinically validated reference ranges, medical advice, or a model of real sensor readings. The `temperature` field does not specify an anatomical measurement site. The display rounds small internal movements to the precision shown in the table.

The simulator uses Python's standard-library `random` module. Each server run starts at the same baselines, but its later path is random. Tests can inject `random.Random(seed)` into `BaselineSimulator` to reproduce a path exactly. The model does not represent a real person, sensor, or clinical process.

## Simulation scenarios (new in v0.3)

The Engine can play one of three illustrative scenarios. You choose it **when the server starts**, with the `ENGINE_SCENARIO` setting. The default is `normal`. To change scenario, stop the server (Ctrl+C) and start it again with a different value. Switching live from the dashboard is not built yet.

| Scenario | What happens |
|---|---|
| `normal` | Exactly the v0.2 behaviour: values wander gently around their baselines. |
| `deteriorating` | Starts at the baselines, then drifts smoothly toward the illustrative targets below over **120 seconds**, then wanders around those targets. |
| `recovering` | The reverse: starts at the targets, then drifts back to the baselines over **120 seconds**, then wanders normally. |

| Measurement | Normal baseline | Deteriorating target | Recovering start | Minimum | Maximum | Unit |
|---|---:|---:|---:|---:|---:|---|
| heart_rate | 82 | 90 | 90 | 72 | 92 | bpm |
| spo2 | 97 | 95.5 (shown as 95–96) | 95.5 (first shown as 96) | 95 | 99 | % |
| temperature | 36.4 | 36.1 | 36.1 | 36.0 | 36.8 | degC |
| resp_rate | 16 | 19 | 19 | 12 | 20 | breaths/min |

The bounds and the maximum change per update are the same as in the normal table above, in every scenario.

**How it works, in plain words.** Remember the "ball in a bowl": in a scenario, the bowl itself slides slowly from the start values to the end values, and the ball follows it. The slide uses a *smoothstep* curve, `3p² − 2p³`, where `p` goes from 0 to 1 over the 120 seconds. It starts slowly, moves fastest in the middle, and settles gently at the end, so nothing jumps. During the first 20–30 seconds you will barely see any change; most of the movement happens between about 30 s and 90 s. The transition is timed in real seconds, so it takes 120 s whether `ENGINE_HZ` is 10 or 20.

These are synthetic, illustrative trajectories for a software demo. They are not clinical thresholds, predictions, or a model of any real patient. The small temperature fall is an arbitrary demonstration choice, and `temperature` does not refer to any particular measurement site.

### Choosing a scenario

Command Prompt:

    set ENGINE_SCENARIO=deteriorating
    python -B server.py

PowerShell:

    $env:ENGINE_SCENARIO = 'deteriorating'
    python -B server.py

Use `normal`, `deteriorating`, or `recovering`. The server prints the chosen scenario when it starts:

    [engine] Server started. Listening on ws://127.0.0.1:8765 at 10 messages/second. Press Ctrl+C to stop.
    [engine] Scenario: deteriorating

Any other value stops the server before it starts, with an error like
`ENGINE_SCENARIO must be one of: normal, deteriorating, recovering (got 'sick').`

In Command Prompt a `set` value stays for that window, so run `set ENGINE_SCENARIO=normal` (or open a new window) to go back to normal. In PowerShell, use `$env:ENGINE_SCENARIO = 'normal'` or `Remove-Item Env:ENGINE_SCENARIO`.

To watch a scenario, run the test client in a second window. It now shows all four values:

    python -B test_client.py --count 1500

That is 150 seconds at 10 Hz, enough to see a whole deteriorating or recovering transition.

## Requirements

Use Python 3.10 or newer. The only third-party dependency is websockets==15.0.1.

## Install on Windows

### Command Prompt

    cd engine
    py -3 -m venv .venv
    .venv\Scripts\activate.bat
    python -m pip install -r requirements.txt

### PowerShell

    Set-Location .\engine
    py -3 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install -r requirements.txt

If PowerShell blocks script activation, call the virtual-environment interpreter directly instead of changing the machine's execution policy:

    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe -B -u server.py

Check the selected Python version with python --version (or .\.venv\Scripts\python.exe --version).

## Run with defaults

Open two terminals in the engine directory.

Terminal 1, start the Engine:

    python server.py

Terminal 2, run the checker:

    python test_client.py --count 200

The client can connect after the Engine has started; it continues from the next sequence value it receives. Stop either program with Ctrl+C.

Run the local regression tests (47 tests as of v0.3) with:

    python -B -m unittest -v test_engine

## Change host, port, or frequency

Valid settings are:
- ENGINE_HOST: an IP address or hostname; default 127.0.0.1.
- ENGINE_PORT: an integer from 1 through 65535; default 8765.
- ENGINE_HZ: a finite number greater than 0 and no greater than 100; default 10.
- ENGINE_SCENARIO: normal, deteriorating, or recovering; default normal (see "Simulation scenarios").

Environment variables are scoped to the terminal that sets them. Set them in the Engine terminal before starting the server.

### Command Prompt example

    set ENGINE_HOST=0.0.0.0
    set ENGINE_PORT=9000
    set ENGINE_HZ=20
    python server.py

In the client terminal, point the checker at the same port:

    python test_client.py --url ws://127.0.0.1:9000 --count 200

### PowerShell example

    $env:ENGINE_HOST = '0.0.0.0'
    $env:ENGINE_PORT = '9000'
    $env:ENGINE_HZ = '20'
    python .\server.py

In the client terminal:

    python .\test_client.py --url ws://127.0.0.1:9000 --count 200

The host 0.0.0.0 makes the server listen on all network interfaces. Other devices must connect to the laptop's IPv4 address and the configured port, for example ws://192.168.1.23:9000. Use ipconfig to find the IPv4 address. Windows Firewall may ask you to allow Python on private networks.

## Provisional message schema 0.1

The Engine continues to send exactly these application fields:

    {
      "message_type": "telemetry",
      "schema_version": "0.1",
      "sequence": 1,
      "timestamp_utc": "2026-12-09T12:00:00.000Z",
      "elapsed_seconds": 0.1,
      "measurements": {
        "heart_rate":  {"value": 82,   "unit": "bpm",         "source": "simulated", "quality": "valid"},
        "spo2":        {"value": 97,   "unit": "%",           "source": "simulated", "quality": "valid"},
        "temperature": {"value": 36.4, "unit": "degC",        "source": "simulated", "quality": "valid"},
        "resp_rate":   {"value": 16,   "unit": "breaths/min", "source": "simulated", "quality": "valid"}
      }
    }

The schema remains provisional. Sequence numbers increment once per generated update; clients can start at a later sequence if they connect after the server starts. All clients receive the same generated message. Timestamps are UTC. Elapsed time uses a monotonic clock.

## Troubleshooting

| Problem | Fix |
|---|---|
| websockets package is missing | Activate the virtual environment and run python -m pip install -r requirements.txt |
| Configuration error | Check ENGINE_HOST, ENGINE_PORT (1–65535), ENGINE_HZ (0 < value <= 100), and ENGINE_SCENARIO (normal, deteriorating, recovering) |
| Port is already in use | Stop the other program or select a different ENGINE_PORT |
| Client cannot connect | Check that the server is running and that the client URL uses the same port |
| Another device cannot connect | Listen on 0.0.0.0, use the laptop IPv4 and configured port, allow Python on the private Windows Firewall profile, and use the same Wi-Fi |
| Wi-Fi blocks device-to-device traffic | Try a phone hotspot with both devices connected |

