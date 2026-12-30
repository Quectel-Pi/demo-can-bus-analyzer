from collections import OrderedDict
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

from .j1939 import J1939_LABEL, J1939Frame
from .protocol import FD_LENGTHS, parse_can_id


def frame_key(message):
    return message.arbitration_id, message.is_extended_id, message.is_fd


def is_data_frame(message):
    return not (message.is_error_frame or message.is_remote_frame)


def key_label(key):
    identifier, extended, fd = key
    return f"0x{identifier:0{8 if extended else 3}X} · {'Extended' if extended else 'Standard'}" + (" FD" if fd else " CAN")


@dataclass(frozen=True)
class Field:
    name: str
    start: int
    length: int
    order: str
    signed: bool
    scale: float
    offset: float
    unit: str

    def decode(self, payload):
        value = int.from_bytes(payload[self.start:self.start + self.length], self.order, signed=self.signed)
        return value * self.scale + self.offset


@dataclass(frozen=True)
class ManualRule:
    key: tuple
    length: int
    fields: tuple

    @classmethod
    def from_values(cls, identifier, extended, fd, length, rows):
        key = (parse_can_id(identifier, extended), extended, fd)
        if length not in (FD_LENGTHS if fd else range(9)) or not length:
            raise ValueError("Choose a valid non-zero payload length for the frame type.")
        fields = []
        names = set()
        for name, start, size, order, signed, scale, offset, unit in rows:
            name, unit = name.strip(), unit.strip()
            if not name or name in names:
                raise ValueError("Each signal needs a unique name.")
            if not 0 <= start < length or not 1 <= size <= 8 or start + size > length:
                raise ValueError(f"{name}: byte range exceeds the payload (byte numbering starts at 0).")
            if order not in ("little", "big") or not isfinite(scale) or not isfinite(offset):
                raise ValueError(f"{name}: enter a valid byte order, scale and offset.")
            names.add(name)
            fields.append(Field(name, start, size, order, signed, scale, offset, unit))
        if not fields:
            raise ValueError("Add at least one signal.")
        return cls(key, length, tuple(fields))


class DbcDecoder:
    def __init__(self, path):
        from cantools import database

        path = Path(path)
        if path.stat().st_size > 5 * 1024 * 1024:
            raise ValueError("DBC exceeds the 5 MiB limit.")
        definition = database.load_file(str(path), database_format="dbc")
        self.messages = {}
        self.duplicates = set()
        for spec in definition.messages:
            key = spec.frame_id, spec.is_extended_frame, spec.is_fd or spec.length > 8
            if key in self.messages:
                self.duplicates.add(key)
            self.messages[key] = spec
        for key in self.duplicates:
            del self.messages[key]
        if not self.messages:
            raise ValueError("No unambiguous CAN messages in this DBC.")
        self.name = path.name

    def decode(self, message):
        from cantools.database.errors import DecodeError

        spec = self.messages.get(frame_key(message))
        if spec is None or spec.length != len(message.data):
            return None
        try:
            values = spec.decode(message.data)
        except (DecodeError, ValueError):
            return None
        units = {signal.name: signal.unit or "" for signal in spec.signals}
        return spec.name, tuple((name, value, units[name]) for name, value in values.items())


class Decoder:
    def __init__(self):
        self.mode = "raw"
        self.manual = {}
        self.dbc = None
        self.reset()

    def reset(self):
        self.latest = OrderedDict()

    def observe(self, message):
        if not message.is_rx:
            return None
        result = self.decode(message)
        if result is not None:
            key = frame_key(message)
            self.latest[key] = message, result
            self.latest.move_to_end(key)
            if len(self.latest) > 256:
                self.latest.popitem(last=False)
        return result

    def decode(self, message):
        if not is_data_frame(message):
            return None
        if self.mode == "j1939":
            frame = J1939Frame.from_message(message)
            if frame is not None:
                return J1939_LABEL, frame.fields(message.data)
        if self.mode == "dbc" and self.dbc is not None:
            return self.dbc.decode(message)
        if self.mode == "manual":
            rule = self.manual.get(frame_key(message))
            if rule is not None and len(message.data) == rule.length:
                return "Manual protocol", tuple((field.name, field.decode(message.data), field.unit) for field in rule.fields)
        return None
