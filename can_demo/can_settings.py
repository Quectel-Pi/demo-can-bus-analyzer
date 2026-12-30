import json
import re
import subprocess


IP = "/usr/bin/ip"
PKEXEC = "/usr/bin/pkexec"


class CanSettingsError(ValueError):
    def __init__(self, message, **values):
        super().__init__(message.format(**values))
        self.message = message
        self.values = values


def read_can_settings(channel):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,14}", channel):
        raise CanSettingsError("Enter a valid CAN interface name, e.g. can0.")
    try:
        result = subprocess.run([IP, "-j", "-details", "link", "show", "dev", channel],
                                capture_output=True, text=True, timeout=2, check=True)
    except subprocess.CalledProcessError as exc:
        raise CanSettingsError("Cannot read CAN interface {channel}.", channel=channel) from exc
    links = json.loads(result.stdout)
    if not links or links[0].get("linkinfo", {}).get("info_kind") != "can":
        raise CanSettingsError("{channel} is not a configurable CAN interface.", channel=channel)
    return links[0]


def describe_can_settings(link, text):
    info = link["linkinfo"].get("info_data", {})
    bitrate = info.get("bittiming", {}).get("bitrate")
    data_bitrate = info.get("data_bittiming", {}).get("bitrate")
    status = text("UP" if "UP" in link.get("flags", []) else "DOWN")
    rate = f"{bitrate:,} bit/s" if bitrate else text("bitrate not set")
    fd = text("FD off")
    if "FD" in info.get("ctrlmode", []):
        fd = f"FD {data_bitrate:,} bit/s" if data_bitrate else text("FD on")
    state = info.get("state")
    counters = info.get("berr_counter", {})
    errors = f"  |  TEC {counters['tx']} / REC {counters['rx']}" if {"tx", "rx"} <= counters.keys() else ""
    current = text("Current {interface}: {status}  |  {rate}  |  {fd}",
                   interface=link["ifname"], status=status, rate=rate, fd=fd)
    return current + (f"  |  {text(state)}" if state else "") + errors


def configure_batch(channel, bitrate, data_bitrate, fd):
    timing = f"dbitrate {data_bitrate} fd on" if fd else "fd off"
    return (f"link set dev {channel} down\n"
            f"link set dev {channel} type can bitrate {bitrate} {timing}\n"
            f"link set dev {channel} up\n").encode("ascii")
