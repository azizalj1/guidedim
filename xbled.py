#!/usr/bin/env python3
r"""Control the Xbox guide-button LED on GIP controllers (e.g. GameSir G7 Pro) on Windows.

Talks to Microsoft's xboxgip.sys driver via the \\.\XboxGIP device — no driver
swaps, no admin required in most setups, fully reversible (setting is volatile;
the LED resets to default on unplug/power-cycle).

Protocol: GIP command 0x0A, payload {sub=0x00, mode, brightness 0..47}.
Windows transport: 20-byte GipHeader (with deviceId) + 3-byte payload = 23 bytes,
written with WriteFile after registering via IOCTL 0x40001CD0 and reading
device-announce messages to learn the deviceId.

References: Linux xpad/xone drivers, MS-GIPUSB open spec,
https://github.com/Leclowndu93150/xbledctl (docs/RESEARCH.md).

Usage:
  python xbled.py off               # LED fully off
  python xbled.py dim [0-47]        # dim (default 6)
  python xbled.py on [0-47]         # on (default 20 = stock-ish)
  python xbled.py list              # list detected GIP controllers
"""

import ctypes
import struct
import sys
from ctypes import wintypes

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
FILE_ATTRIBUTE_NORMAL = 0x80
FILE_FLAG_OVERLAPPED = 0x40000000
ERROR_IO_PENDING = 997
WAIT_TIMEOUT = 0x102
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

GIP_DEVICE_PATH = "\\\\.\\XboxGIP"
GIP_REENUMERATE = 0x40001CD0
GIP_CMD_LED = 0x0A
GIP_OPT_INTERNAL = 0x20
GIP_HEADER_SIZE = 20

MODE_OFF = 0x00
MODE_ON = 0x01

BRIGHTNESS_MAX = 47
BRIGHTNESS_DEFAULT = 20
BRIGHTNESS_DIM = 6

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class OVERLAPPED(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_void_p),
        ("InternalHigh", ctypes.c_void_p),
        ("Offset", wintypes.DWORD),
        ("OffsetHigh", wintypes.DWORD),
        ("hEvent", wintypes.HANDLE),
    ]


def open_gip_or_none():
    """Like open_gip() but returns None instead of exiting when the device is absent."""
    h = kernel32.CreateFileW(
        GIP_DEVICE_PATH,
        GENERIC_READ | GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL | FILE_FLAG_OVERLAPPED,
        None,
    )
    return None if h == INVALID_HANDLE_VALUE else h


def open_gip():
    h = kernel32.CreateFileW(
        GIP_DEVICE_PATH,
        GENERIC_READ | GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL | FILE_FLAG_OVERLAPPED,
        None,
    )
    if h == INVALID_HANDLE_VALUE:
        err = ctypes.get_last_error()
        sys.exit(
            f"Cannot open {GIP_DEVICE_PATH} (WinError {err}). "
            "Is an Xbox/GIP controller connected via USB (wired or GIP dongle)? "
            "xboxgip.sys only creates this device when a GIP controller is present."
        )
    return h


def overlapped_io(h, func, buf, nbytes, timeout_ms):
    """Run ReadFile/WriteFile with OVERLAPPED; return bytes transferred or None on timeout."""
    ov = OVERLAPPED()
    ov.hEvent = kernel32.CreateEventW(None, True, False, None)
    try:
        transferred = wintypes.DWORD(0)
        ok = func(h, buf, nbytes, ctypes.byref(transferred), ctypes.byref(ov))
        if not ok:
            err = ctypes.get_last_error()
            if err != ERROR_IO_PENDING:
                raise OSError(f"I/O failed, WinError {err}")
            wait = kernel32.WaitForSingleObject(ov.hEvent, timeout_ms)
            if wait == WAIT_TIMEOUT:
                kernel32.CancelIo(h)
                kernel32.WaitForSingleObject(ov.hEvent, 100)
                return None
            kernel32.GetOverlappedResult(h, ctypes.byref(ov), ctypes.byref(transferred), False)
        return transferred.value
    finally:
        kernel32.CloseHandle(ov.hEvent)


def enumerate_devices(h, attempts=16, read_timeout_ms=300, stop_on_first=False):
    """Trigger re-enumeration and collect devices from announce messages (cmd 0x01/0x02).

    Returns a list of dicts: {"id": deviceId, "vid": int|None, "pid": int|None}.
    VID/PID come from the cmd 0x02 announce payload (offset 8: u16 vid, u16 pid).
    """
    bytes_ret = wintypes.DWORD(0)
    kernel32.DeviceIoControl(h, GIP_REENUMERATE, None, 0, None, 0, ctypes.byref(bytes_ret), None)

    devices = {}
    buf = ctypes.create_string_buffer(1024)
    quiet_reads_after_hit = 0
    for _ in range(attempts):
        ctypes.memset(buf, 0, len(buf))
        rd = overlapped_io(h, kernel32.ReadFile, buf, len(buf), read_timeout_ms)
        if rd is None or rd < GIP_HEADER_SIZE:
            if stop_on_first and devices:
                quiet_reads_after_hit += 1
                if quiet_reads_after_hit >= 2:
                    break
            continue
        device_id, command_id = struct.unpack_from("<QB", buf.raw, 0)
        if command_id not in (0x01, 0x02):
            continue
        dev = devices.setdefault(device_id, {"id": device_id, "vid": None, "pid": None})
        if command_id == 0x02 and rd >= GIP_HEADER_SIZE + 12:
            dev["vid"], dev["pid"] = struct.unpack_from("<HH", buf.raw, GIP_HEADER_SIZE + 8)
    return list(devices.values())


# GameSir 2.4GHz dongle: accepts LED writes but does not forward them over the radio.
WIRELESS_DONGLE_PIDS = {(0x3537, 0x109C)}


def is_wireless_dongle(dev):
    return (dev["vid"], dev["pid"]) in WIRELESS_DONGLE_PIDS


def set_led(h, device_id, mode, brightness, sequence=1):
    brightness = max(0, min(BRIGHTNESS_MAX, brightness))
    payload = bytes([0x00, mode, brightness])
    header = struct.pack(
        "<QBBBBLL",
        device_id,          # deviceId
        GIP_CMD_LED,        # commandId 0x0A
        GIP_OPT_INTERNAL,   # clientFlags 0x20
        sequence,           # sequence
        0,                  # unknown1
        len(payload),       # length
        0,                  # unknown2
    )
    pkt = header + payload
    written = overlapped_io(h, kernel32.WriteFile, pkt, len(pkt), 1000)
    if written != len(pkt):
        raise OSError(f"WriteFile sent {written} of {len(pkt)} bytes")


def main():
    args = sys.argv[1:]
    if not args or args[0] not in ("off", "dim", "on", "list"):
        print(__doc__.split("Usage:")[1])
        sys.exit(2)

    cmd = args[0]
    h = open_gip()
    try:
        devices = enumerate_devices(h)
        if not devices:
            sys.exit(
                "XboxGIP device opened, but no controller announced itself.\n"
                "Make sure the controller is ON and connected via USB cable or its "
                "2.4GHz dongle in Xbox mode, then retry."
            )
        if cmd == "list":
            for d in devices:
                vidpid = (f"{d['vid']:04x}:{d['pid']:04x}" if d["vid"] is not None else "????:????")
                extra = "  (wireless dongle - LED control needs a USB cable)" if is_wireless_dongle(d) else ""
                print(f"deviceId: {d['id']:#018x}  [{vidpid}]{extra}")
            return

        if cmd == "off":
            mode, brightness = MODE_OFF, 0
        elif cmd == "dim":
            mode = MODE_ON
            brightness = int(args[1]) if len(args) > 1 else BRIGHTNESS_DIM
        else:  # on
            mode = MODE_ON
            brightness = int(args[1]) if len(args) > 1 else BRIGHTNESS_DEFAULT

        actioned = 0
        for d in devices:
            if is_wireless_dongle(d):
                print(f"device {d['id']:#018x} is a wireless dongle - it does not forward "
                      "LED commands to the controller. Connect via USB cable instead.")
                continue
            set_led(h, d["id"], mode, brightness)
            actioned += 1
            print(f"LED {cmd} (mode={mode:#04x}, brightness={brightness}) -> device {d['id']:#018x}")
        if actioned == 0:
            # only wireless dongle(s) present: nothing was actually changed
            sys.exit(1)
        print("Note: setting is volatile - it resets when the controller power-cycles.")
    finally:
        kernel32.CloseHandle(h)


if __name__ == "__main__":
    main()
