#!/usr/bin/env python3
"""Read connected Linux joysticks and stream their state to Windows."""

import glob
import json
import os
import socket
import struct
import sys
import threading
import time

PORT = 9876
DEVICE_POLL_SECONDS = 0.5


def controller_paths():
    return tuple(sorted(glob.glob("/dev/input/js*")))


def controller_name(device_path):
    index = os.path.basename(device_path).removeprefix("js")
    try:
        with open(f"/sys/class/input/js{index}/device/name", "r") as name_file:
            return name_file.read().strip()
    except OSError:
        return "Unknown"


def read_gamepad(device_path):
    try:
        with open(device_path, "rb") as device:
            while data := device.read(8):
                _, value, event_type, number = struct.unpack("<IhBB", data)
                yield event_type & 0x7F, number, value
    except OSError as error:
        print(f"[!] Error reading {device_path}: {error}", flush=True)


class GamepadState:
    """Track state for one controller."""

    def __init__(self, controller_id, device_path):
        self.controller_id = controller_id
        self.name = controller_name(device_path)
        self.axes = {}
        self.buttons = {}

    def update(self, event_type, number, value):
        if event_type == 1:
            self.buttons[number] = value
        elif event_type == 2:
            self.axes[number] = value

    def to_json(self):
        axes = [self.axes.get(index, 0) for index in range(8)]
        buttons = [self.buttons.get(index, 0) for index in range(32)]
        return json.dumps(
            {
                "id": self.controller_id,
                "name": self.name,
                "axes": axes,
                "buttons": buttons,
            }
        )


def restart_when_devices_change(expected_paths):
    """Re-exec so no reader remains attached to a stale /dev/input/js* node."""
    while True:
        time.sleep(DEVICE_POLL_SECONDS)
        if controller_paths() != expected_paths:
            print("[!] Controller set changed; restarting the bridge.", flush=True)
            os.execv(sys.executable, [sys.executable, *sys.argv])


def main():
    print("=== Gamepad Server (Pi -> Windows) ===", flush=True)

    while not (devices := controller_paths()):
        print(f"[!] No controllers. Waiting... ({time.strftime('%H:%M:%S')})", flush=True)
        time.sleep(3)

    print(f"[+] {len(devices)} controller(s) found:", flush=True)
    for device_path in devices:
        print(f"    {os.path.basename(device_path)}: {controller_name(device_path)}", flush=True)

    states = {}
    state_lock = threading.Lock()

    def reader_thread(device_path, controller_id):
        state = GamepadState(controller_id, device_path)
        with state_lock:
            states[controller_id] = state
        for event_type, number, value in read_gamepad(device_path):
            with state_lock:
                state.update(event_type, number, value)

    for controller_id, device_path in enumerate(devices):
        threading.Thread(
            target=reader_thread,
            args=(device_path, controller_id),
            daemon=True,
        ).start()

    threading.Thread(
        target=restart_when_devices_change,
        args=(devices,),
        daemon=True,
    ).start()

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("0.0.0.0", PORT))
    server.listen(1)
    print(f"[+] Waiting for a connection on port {PORT}...", flush=True)

    try:
        while True:
            connection, address = server.accept()
            print(f"[+] Connected: {address}", flush=True)
            try:
                while True:
                    time.sleep(0.02)
                    with state_lock:
                        messages = [state.to_json() for state in states.values()]
                    for message in messages:
                        connection.sendall((message + "\n").encode())
            except OSError:
                print("[!] Client disconnected. Waiting for reconnection...", flush=True)
            finally:
                connection.close()
    finally:
        server.close()


if __name__ == "__main__":
    main()
