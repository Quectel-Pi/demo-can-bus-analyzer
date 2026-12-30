from dataclasses import dataclass


J1939_LABEL = "SAE J1939"
REQUEST = 0xEA00
ADDRESS_CLAIMED = 0xEE00
KNOWN_PGNS = {
    REQUEST: "Request",
    ADDRESS_CLAIMED: "Address Claimed",
    0xF003: "Electronic Engine Controller 2",
    0xF004: "Electronic Engine Controller 1",
    0xFEEE: "Engine Temperature 1",
}


def pgn_label(pgn):
    return f"0x{pgn:05X} ({pgn})"


@dataclass(frozen=True)
class J1939Frame:
    pgn: int
    priority: int
    source: int
    specific: int
    pdu1: bool

    @classmethod
    def from_message(cls, message):
        identifier = message.arbitration_id
        if (not message.is_extended_id or message.is_fd or message.is_remote_frame
                or message.is_error_frame or not 1 <= len(message.data) <= 8
                or not 0 <= identifier <= 0x1FFFFFFF or identifier & (1 << 25)):
            return None
        source = identifier & 0xFF
        pgn = (identifier >> 8) & 0x3FFFF
        specific = pgn & 0xFF
        pdu1 = ((pgn >> 8) & 0xFF) < 0xF0
        if pdu1:
            pgn &= 0x3FF00
        if source == 0xFF or (source == 0xFE and pgn not in (REQUEST, ADDRESS_CLAIMED)):
            return None
        return cls(pgn, (identifier >> 26) & 7, source, specific, pdu1)

    def requested_pgn(self, data):
        if self.pgn != REQUEST or len(data) != 3:
            return None
        pgn = int.from_bytes(data, "little")
        if pgn <= 0x1FFFF and (((pgn >> 8) & 0xFF) >= 0xF0 or not pgn & 0xFF):
            return pgn
        return None

    def matches_known_layout(self, data):
        if self.pgn == REQUEST:
            return self.requested_pgn(data) is not None
        if self.pgn == ADDRESS_CLAIMED:
            return len(data) == 8 and self.specific == 0xFF and data != bytes([0xFF]) * 8
        return self.pgn in KNOWN_PGNS and len(data) == 8

    def fields(self, data):
        fields = [
            ("PGN", pgn_label(self.pgn), ""),
            ("Priority", str(self.priority), ""),
            ("Source address", f"0x{self.source:02X}", ""),
            ("Destination address" if self.pdu1 else "Group extension", f"0x{self.specific:02X}", ""),
        ]
        if self.matches_known_layout(data):
            fields.append(("PGN name", KNOWN_PGNS[self.pgn], ""))
            if self.pgn == REQUEST:
                fields.append(("Requested PGN", pgn_label(self.requested_pgn(data)), ""))
        return tuple(fields)
