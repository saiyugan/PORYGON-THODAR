"""K! Hacks Engine v0.3: broadcasts simulated provisional telemetry (schema 0.1) over WebSockets."""
from __future__ import annotations

import asyncio
import errno
import json
import socket
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone

try:
    from websockets.asyncio.server import ServerConnection, serve
    from websockets.exceptions import ConnectionClosed
except ImportError:
    sys.exit("The 'websockets' package is missing. Run: pip install -r requirements.txt")

import config
from simulator import BaselineSimulator


@dataclass
class ClientSession:
    """Outgoing state owned by one connected client."""

    websocket: ServerConnection
    address: object
    outgoing: asyncio.Queue[str]
    sender_task: asyncio.Task[None] | None = None
    dropped_updates: int = 0


# Each client has an independent one-message application queue and sender task.
connected_clients: dict[ServerConnection, ClientSession] = {}
total_dropped_updates = 0


def utc_now_iso() -> str:
    """Return a UTC ISO-8601 timestamp with milliseconds and a Z suffix."""
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def measurement(value: int | float, unit: str) -> dict[str, object]:
    """Build one simulated reading in the schema 0.1 shape."""
    return {"value": value, "unit": unit, "source": "simulated", "quality": "valid"}


def build_message(
    sequence: int,
    elapsed_seconds: float,
    readings: dict[str, int | float],
) -> dict[str, object]:
    """Build one telemetry message without adding transport-specific fields."""
    return {
        "message_type": "telemetry",
        "schema_version": config.SCHEMA_VERSION,
        "sequence": sequence,
        "timestamp_utc": utc_now_iso(),
        "elapsed_seconds": round(elapsed_seconds, 3),
        "measurements": {
            "heart_rate": measurement(readings["heart_rate"], "bpm"),
            "spo2": measurement(readings["spo2"], "%"),
            "temperature": measurement(readings["temperature"], "degC"),
            "resp_rate": measurement(readings["resp_rate"], "breaths/min"),
        },
    }


def queue_telemetry(session: ClientSession, text: str) -> None:
    """Queue the newest update, replacing one stale pending update if needed."""
    global total_dropped_updates

    if session.outgoing.full():
        try:
            session.outgoing.get_nowait()
        except asyncio.QueueEmpty:
            pass
        else:
            session.dropped_updates += 1
            total_dropped_updates += 1

    session.outgoing.put_nowait(text)


def _clear_pending_messages(session: ClientSession) -> None:
    """Discard queued data when its client is leaving."""
    while True:
        try:
            session.outgoing.get_nowait()
        except asyncio.QueueEmpty:
            return


async def _send_queued_messages(session: ClientSession) -> None:
    """Send one client's updates without blocking the broadcast loop or peers."""
    try:
        while True:
            text = await session.outgoing.get()
            # websockets.send() observes transport flow control. If this client is
            # slow, only this sender task waits; the broadcast loop keeps replacing
            # the one pending application-queue item with the latest message.
            await session.websocket.send(text)
    except ConnectionClosed:
        return
    except asyncio.CancelledError:
        raise
    except Exception as error:
        print(
            f"[engine] Telemetry send failed for {session.address}: "
            f"{type(error).__name__}: {error}"
        )
        try:
            await session.websocket.close(
                code=1011, reason="Telemetry delivery failed"
            )
        except Exception:
            pass


async def handle_client(websocket: ServerConnection) -> None:
    """Track one client, read its input, and own its sender task."""
    address = websocket.remote_address
    session = ClientSession(
        websocket=websocket,
        address=address,
        outgoing=asyncio.Queue(maxsize=1),
    )
    connected_clients[websocket] = session
    session.sender_task = asyncio.create_task(
        _send_queued_messages(session),
        name=f"engine-sender-{address}",
    )
    print(
        f"[engine] Client connected: {address} "
        f"(total: {len(connected_clients)})"
    )

    try:
        async for incoming in websocket:
            if isinstance(incoming, bytes):
                print(
                    f"[engine] Rejected binary data from {address}; "
                    "v0.1 clients must send text frames."
                )
                await websocket.close(
                    code=1003, reason="Binary messages are not supported"
                )
                break

            try:
                json.loads(incoming)
                print(
                    f"[engine] Ignored a message from {address} "
                    "(commands arrive in a later version)"
                )
            except (json.JSONDecodeError, TypeError):
                print(f"[engine] Ignored malformed data from {address}")
    except ConnectionClosed:
        pass  # A clean or abrupt client disconnect is handled below.
    finally:
        connected_clients.pop(websocket, None)
        _clear_pending_messages(session)

        try:
            # Close first so a sender blocked by flow control can finish before
            # its task is cancelled. close() is safe after a peer has closed.
            await websocket.close(code=1001, reason="Client connection ended")
        except Exception as error:
            print(
                f"[engine] Connection cleanup failed for {address}: "
                f"{type(error).__name__}: {error}"
            )
        finally:
            if session.sender_task is not None:
                if not session.sender_task.done():
                    session.sender_task.cancel()
                await asyncio.gather(session.sender_task, return_exceptions=True)

        print(
            f"[engine] Client disconnected: {address} "
            f"(total: {len(connected_clients)}; "
            f"dropped updates: {session.dropped_updates})"
        )


async def broadcast_loop(
    settings: config.EngineSettings,
    simulator: BaselineSimulator | None = None,
) -> None:
    """Broadcast on a fixed timetable without catch-up bursts or accumulated drift."""
    period = 1.0 / settings.broadcast_hz
    # One simulator step per message, sized to the real time between messages.
    if simulator is not None:
        active_simulator = simulator
    else:
        active_simulator = BaselineSimulator(dt=period)
        active_simulator.start_scenario(settings.scenario)
    start = time.monotonic()
    sequence = 0
    next_tick = start
    next_status = start + config.STATUS_EVERY_SECONDS

    while True:
        next_tick += period
        delay = next_tick - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
        else:
            # Restart from now rather than sending a burst after a missed tick.
            next_tick = time.monotonic()

        sequence += 1
        readings = active_simulator.next_readings()
        text = json.dumps(
            build_message(sequence, time.monotonic() - start, readings),
            allow_nan=False,
        )
        for session in tuple(connected_clients.values()):
            queue_telemetry(session, text)

        if time.monotonic() >= next_status:
            print(
                f"[engine] Sent {sequence} messages, "
                f"{len(connected_clients)} client(s) connected, "
                f"{total_dropped_updates} total queued update(s) replaced"
            )
            next_status += config.STATUS_EVERY_SECONDS


async def main() -> None:
    try:
        settings = config.load_settings()
    except config.ConfigError as error:
        raise SystemExit(f"[engine] Configuration error: {error}") from None

    try:
        server = await serve(handle_client, settings.host, settings.port)
    except OSError as error:
        if error.errno in (errno.EADDRINUSE, 10048):  # 10048 is Windows WSAEADDRINUSE
            raise SystemExit(
                f"[engine] Port {settings.port} is already in use. "
                "Close the other program or set ENGINE_PORT to another number."
            ) from None
        if isinstance(error, socket.gaierror):
            raise SystemExit(
                f"[engine] ENGINE_HOST '{settings.host}' could not be resolved. "
                "Check the host name and try again."
            ) from None
        detail = error.strerror or str(error)
        raise SystemExit(
            f"[engine] Could not listen on {settings.host}:{settings.port}: {detail}"
        ) from None
    except ValueError as error:
        raise SystemExit(
            f"[engine] Invalid server address or port: {error}"
        ) from None

    async with server:
        print(
            f"[engine] Server started. Listening on ws://{settings.host}:{settings.port} "
            f"at {settings.broadcast_hz:g} messages/second. Press Ctrl+C to stop."
        )
        print(f"[engine] Scenario: {settings.scenario}")
        if settings.host == "0.0.0.0":
            print(
                "[engine] Other devices connect using this laptop's IP address, "
                "not 0.0.0.0."
            )
        await broadcast_loop(settings)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    print("[engine] Server stopped.")

