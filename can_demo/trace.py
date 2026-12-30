import csv
from collections import OrderedDict, deque
from datetime import datetime, timezone
from pathlib import Path

import can
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor

from . import APP_TITLE
from .decoder import frame_key, is_data_frame, key_label
from .protocol import FD_LENGTHS, parse_can_id


HEADERS = ("Timestamp", "Direction", "CAN ID", "Frame type", "Length", "Payload (hex)", "Source")
ROW_LIMIT = 2000
CSV_SIZE_LIMIT = 20 * 1024 * 1024
SUMMARY_LIMIT = 2048


def read_trace_csv(path):
    if Path(path).stat().st_size > CSV_SIZE_LIMIT:
        raise ValueError("CSV exceeds the 20 MiB limit.")
    rows = deque(maxlen=ROW_LIMIT)
    count = 0
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if tuple(next(reader, ())) != HEADERS:
            raise ValueError(f"Choose a CSV exported by {APP_TITLE} (trace columns do not match).")
        for row in reader:
            if not row:
                continue
            if len(row) != len(HEADERS) or row[1] not in ("RX", "TX"):
                raise ValueError(f"Invalid trace row at CSV line {reader.line_num}.")
            try:
                row_message(row)
            except (ValueError, OverflowError, OSError) as exc:
                raise ValueError(f"Invalid trace frame at CSV line {reader.line_num}.") from exc
            rows.append(tuple(row))
            count += 1
    if not count:
        raise ValueError("The CSV contains no trace frames.")
    return list(rows), count


def trace_row(message, source):
    timestamp = datetime.fromtimestamp(message.timestamp, timezone.utc).astimezone()
    identifier = f"0x{message.arbitration_id:08X}" if message.is_extended_id else f"0x{message.arbitration_id:03X}"
    frame_type = "Extended" if message.is_extended_id else "Standard"
    if message.is_error_frame:
        frame_type = "Error"
    elif message.is_remote_frame:
        frame_type += " RTR"
    elif message.is_fd:
        frame_type += " FD+BRS" if message.bitrate_switch else " FD"
    return (timestamp.isoformat(timespec="milliseconds"), "RX" if message.is_rx else "TX",
            identifier, frame_type, message.dlc, message.data.hex(" ").upper(), source)


def row_message(row):
    timestamp, direction, identifier, kind, length, payload, _source = row
    extended = kind.startswith("Extended") or (kind == "Error" and len(identifier) > 5)
    error, remote, fd = kind == "Error", kind.endswith(" RTR"), " FD" in kind
    prefix = "Extended" if extended else "Standard"
    if kind not in ("Error", prefix, prefix + " RTR", prefix + " FD", prefix + " FD+BRS"):
        raise ValueError("Invalid frame type")
    data = bytes.fromhex(payload)
    length = int(length)
    if (length not in (FD_LENGTHS if fd else range(9)) or
            (not remote and length != len(data)) or (remote and data)):
        raise ValueError("Invalid payload length")
    return can.Message(timestamp=datetime.fromisoformat(timestamp).timestamp(), is_rx=direction == "RX",
                       arbitration_id=parse_can_id(identifier, extended), is_extended_id=extended,
                       is_error_frame=error, is_remote_frame=remote, is_fd=fd,
                       bitrate_switch=kind.endswith("+BRS"), dlc=length, data=data)


def group_key(message):
    return (*frame_key(message), message.is_rx)


def payload_tooltip(payload):
    octets = payload.split()
    return "\n".join(" ".join(octets[start:start + 16]) for start in range(0, len(octets), 16))


def changed_byte_ranges(positions):
    if not positions:
        return "—"
    spans = []
    first = last = positions[0]
    for position in positions[1:]:
        if position != last + 1:
            spans.append(str(first) if first == last else f"{first}–{last}")
            first = position
        last = position
    spans.append(str(first) if first == last else f"{first}–{last}")
    return ", ".join(spans)


class TraceFilter(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.direction = ""
        self.group = None
        self.setFilterKeyColumn(2)

    def set_group(self, group):
        self.group = group
        self.invalidateRowsFilter()

    def set_direction(self, direction):
        self.direction = direction
        self.invalidateRowsFilter()

    def filterAcceptsRow(self, row, parent):
        record = self.sourceModel().rows[row]
        if self.direction and record[1] != self.direction:
            return False
        if self.group is not None:
            if record[3].endswith(" RTR") or record[3] == "Error":
                return False
            actual = int(record[2], 16), record[3].startswith("Extended"), " FD" in record[3], record[1] == "RX"
            if actual != self.group:
                return False
        return super().filterAcceptsRow(row, parent)


class SummaryModel(QAbstractTableModel):
    headers = ("CAN ID / Frame", "Dir", "Count", "Est. Hz", "Last seen", "Latest payload (hex)", "Changed bytes")

    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.t = text
        self.records = OrderedDict()
        self.rows = []

    def observe(self, message):
        if not is_data_frame(message):
            return
        key = group_key(message)
        previous, count, interval, changed = self.records.get(key, (None, 0, None, ()))
        if previous is not None:
            delta = message.timestamp - previous.timestamp
            if delta > 0:
                interval = delta if interval is None else interval * 0.75 + delta * 0.25
            changed = tuple(index for index in range(max(len(previous.data), len(message.data)))
                            if previous.data[index:index + 1] != message.data[index:index + 1]) or changed
        self.records[key] = (message, count + 1, interval, changed)
        if len(self.records) > SUMMARY_LIMIT:
            self.records.popitem(last=False)

    def refresh(self, identifier=None, direction=""):
        keys = [key for key in self.records if (identifier is None or identifier == key[0])
                and (not direction or (direction == "RX") == key[3])]
        if keys != self.rows:
            self.beginResetModel()
            self.rows = keys
            self.endResetModel()
        elif keys:
            self.dataChanged.emit(self.index(0, 0), self.index(len(keys) - 1, len(self.headers) - 1))

    def clear(self):
        self.beginResetModel()
        self.records.clear()
        self.rows.clear()
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.t(self.headers[section])
        return super().headerData(section, orientation, role)

    def retranslate(self):
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(self.headers) - 1)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self.rows)):
            return None
        key = self.rows[index.row()]
        record = self.records.get(key)
        if record is None:
            return None
        message, count, interval, changed = record
        if role == Qt.ItemDataRole.ForegroundRole and index.column() == 6 and changed:
            return QColor("#5eead4")
        if role == Qt.ItemDataRole.ToolTipRole:
            if index.column() == 5:
                return payload_tooltip(message.data.hex(" ").upper())
            if index.column() == 6:
                description = self.t("Byte positions in the most recent change, starting at 0")
                return f"{description}\n{changed_byte_ranges(changed)}"
        if role == Qt.ItemDataRole.DisplayRole:
            stamp = datetime.fromtimestamp(message.timestamp, timezone.utc).astimezone().strftime("%H:%M:%S.%f")[:-3]
            return (key_label(key[:3]), "RX" if key[3] else "TX", count, f"{1 / interval:.1f}" if interval else "—",
                    stamp, message.data.hex(" ").upper(), changed_byte_ranges(changed))[index.column()]
        return None


class TraceRecorder:
    def __init__(self, path):
        self.base = self.path = Path(path)
        self.segment = 1
        self.count = 0
        self.started = None
        self.open_file()

    def open_file(self):
        self.stream = self.path.open("x", encoding="utf-8-sig", newline="")
        try:
            self.writer = csv.writer(self.stream)
            self.writer.writerow(HEADERS)
            self.stream.flush()
        except OSError:
            self.stream.close()
            raise

    def append(self, rows):
        if not rows:
            return
        if self.stream.tell() >= 16 * 1024 * 1024:
            self.stream.close()
            self.segment += 1
            self.path = self.base.with_name(f"{self.base.stem}-{self.segment:03}{self.base.suffix}")
            self.open_file()
        self.writer.writerows(rows)
        self.stream.flush()
        self.count += len(rows)

    def close(self):
        self.stream.close()


class TraceModel(QAbstractTableModel):
    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.t = text
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(HEADERS)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if index.isValid() and role == Qt.ItemDataRole.ToolTipRole and index.column() == 5:
            return payload_tooltip(self.rows[index.row()][5])
        if index.isValid() and role == Qt.ItemDataRole.DisplayRole:
            value = self.rows[index.row()][index.column()]
            if index.column() == 3:
                kind, separator, flags = value.partition(" ")
                return self.t(kind) + separator + flags
            if index.column() == 6 and value == "Built-in simulation":
                return self.t(value)
            return value
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.t(HEADERS[section])
        return super().headerData(section, orientation, role)

    def retranslate(self):
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(HEADERS) - 1)
        if self.rows:
            self.dataChanged.emit(self.index(0, 3), self.index(len(self.rows) - 1, 6), [Qt.ItemDataRole.DisplayRole])

    def append(self, rows):
        if not rows:
            return
        rows = rows[-ROW_LIMIT:]
        overflow = len(self.rows) + len(rows) - ROW_LIMIT
        if overflow > 0:
            self.beginRemoveRows(QModelIndex(), 0, overflow - 1)
            del self.rows[:overflow]
            self.endRemoveRows()
        self.beginInsertRows(QModelIndex(), len(self.rows), len(self.rows) + len(rows) - 1)
        self.rows.extend(rows)
        self.endInsertRows()

    def clear(self):
        self.beginResetModel()
        self.rows.clear()
        self.endResetModel()
