#!/usr/bin/env python3
"""Receive Raspberry Pi gamepad state and expose matching XInput controllers."""

import gc
import json
import socket
import sys
import time

PI_IP = "192.168.15.84"
PORT = 9876
RECONNECT_DELAY_SECONDS = 2

try:
    import vgamepad as vg
except ImportError:
    print("[!] Install vgamepad with: pip install vgamepad")
    print("[!] Install the ViGEmBus driver as well")
    sys.exit(1)


class GamepadBridge:
    def __init__(self):
        self.pads = {}

    def pad_for(self, controller_id):
        if controller_id not in self.pads:
            self.pads[controller_id] = vg.VX360Gamepad()
            print(f"[+] Created virtual controller {controller_id + 1}", flush=True)
        return self.pads[controller_id]

    def clear(self):
        if not self.pads:
            return
        for pad in self.pads.values():
            pad.reset()
        self.pads.clear()
        del pad
        gc.collect()
        print("[+] Removed virtual controllers", flush=True)

    def update(self, state):
        pad = self.pad_for(state["id"])
        axes = state.get("axes", [])
        buttons = state.get("buttons", [])

        if axes:
            pad.left_joystick_float(axes[0] / 32767.0, axes[1] / -32767.0)
        if len(axes) > 3:
            pad.right_joystick_float(axes[2] / 32767.0, axes[3] / -32767.0)
        if len(axes) > 4:
            pad.left_trigger_float((axes[4] + 32767) / 65534.0)
        if len(axes) > 5:
            pad.right_trigger_float((axes[5] + 32767) / 65534.0)

        button_map = {
            0: vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
            1: vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
            2: vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
            3: vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
            4: vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
            5: vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
            6: vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
            7: vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
            8: vg.XUSB_BUTTON.XUSB_GAMEPAD_GUIDE,
            9: vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_THUMB,
            10: vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_THUMB,
        }
        for button_index, button in button_map.items():
            if button_index < len(buttons) and buttons[button_index]:
                pad.press_button(button=button)
            else:
                pad.release_button(button=button)

        pad.update()


def run_session(bridge):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(5)
    try:
        sock.connect((PI_IP, PORT))
        sock.settimeout(None)
        print(f"[+] Connected to Pi {PI_IP}:{PORT}", flush=True)
        buffer = ""
        while data := sock.recv(4096):
            buffer += data.decode()
            while "\n" in buffer:
                line, buffer = buffer.split("\n", 1)
                try:
                    bridge.update(json.loads(line))
                except json.JSONDecodeError:
                    continue
    finally:
        sock.close()


def main():
    print("=== Gamepad Client (Windows) ===", flush=True)
    bridge = GamepadBridge()
    while True:
        try:
            run_session(bridge)
            print("[!] Pi disconnected", flush=True)
        except OSError as error:
            print(f"[!] Bridge unavailable: {error}", flush=True)
        except KeyboardInterrupt:
            bridge.clear()
            return
        finally:
            bridge.clear()
        time.sleep(RECONNECT_DELAY_SECONDS)


if __name__ == "__main__":
    main()
