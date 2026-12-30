import re
import can


FD_LENGTHS = frozenset(range(9)) | {12, 16, 20, 24, 32, 48, 64}


def parse_can_id(text: str, extended: bool = True) -> int:
    digits = text.strip().lower().removeprefix("0x")
    if not re.fullmatch(r"[0-9a-f]{1,8}", digits):
        raise ValueError("CAN ID must be hexadecimal, e.g. 123 or 0x123")
    identifier = int(digits, 16)
    if identifier > (0x1FFFFFFF if extended else 0x7FF):
        raise ValueError("CAN ID is out of range for this frame format")
    return identifier


def make_frame(identifier: str, payload: str, extended: bool,
               fd: bool, brs: bool) -> can.Message:
    try:
        data = bytes.fromhex(payload)
    except ValueError as exc:
        raise ValueError("Enter full hex bytes, e.g. 01 AB FF") from exc
    if fd and len(data) not in FD_LENGTHS:
        raise ValueError("CAN FD payload must be 0–8, 12, 16, 20, 24, 32, 48 or 64 bytes")
    if not fd and len(data) > 8:
        raise ValueError("Classical CAN payload is limited to 8 bytes")
    return can.Message(arbitration_id=parse_can_id(identifier, extended), data=data,
                       is_extended_id=extended, is_fd=fd, bitrate_switch=brs, check=True)


def simulation_frame(counter: int, fd: bool) -> can.Message:
    data = bytes((counter + index) % 256 for index in range(12 if fd else 8))
    return can.Message(arbitration_id=0x322 if fd else 0x321,
                       is_extended_id=False, data=data, is_fd=fd, bitrate_switch=fd, check=True)
