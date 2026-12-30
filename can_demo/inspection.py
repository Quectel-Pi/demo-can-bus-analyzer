from collections import deque
from dataclasses import astuple
from math import isfinite

from PySide6.QtCore import QPointF, QSignalBlocker, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from .decoder import ManualRule, frame_key, is_data_frame, key_label
from .j1939 import J1939_LABEL
from .style import CONSOLE_STYLE
from .trace import ROW_LIMIT, group_key


class ManualDialog(QDialog):
    def __init__(self, rules, message, text, parent):
        super().__init__(parent)
        self.t = text
        self.setStyleSheet(CONSOLE_STYLE)
        self.setWindowTitle(text("Manual protocol settings"))
        self.resize(810, 410)
        self.rule = None
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.existing = QComboBox()
        self.existing.addItem(text("New message or selected frame"), None)
        for rule in rules.values():
            self.existing.addItem(key_label(rule.key), rule)
        self.identifier = QLineEdit("321")
        self.extended = QCheckBox(text("Extended ID"))
        self.fd = QCheckBox("CAN FD")
        self.length = QSpinBox()
        self.length.setRange(1, 64)
        self.length.setValue(8)
        form.addRow(text("Message"), self.existing)
        form.addRow(text("CAN ID (hex)"), self.identifier)
        switches = QHBoxLayout()
        switches.addWidget(self.extended)
        switches.addWidget(self.fd)
        switches.addStretch()
        form.addRow(text("Frame type"), switches)
        form.addRow(text("Payload bytes"), self.length)
        layout.addLayout(form)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels([text(column) for column in
                                              ("Signal", "Start byte", "Bytes", "Order", "Type", "Scale", "Offset", "Unit")])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)
        hint = QLabel(text("Byte 0 is the first byte. Order: little or big. Type: unsigned or signed. Value = raw × scale + offset."))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        add = buttons.addButton(text("Add signal"), QDialogButtonBox.ButtonRole.ActionRole)
        remove = buttons.addButton(text("Remove signal"), QDialogButtonBox.ButtonRole.ActionRole)
        add.clicked.connect(lambda: self.add_row())
        remove.clicked.connect(lambda: self.table.removeRow(self.table.currentRow()) if self.table.currentRow() >= 0 else None)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.message = message
        self.existing.currentIndexChanged.connect(self.load_rule)
        self.existing.setCurrentIndex(max(0, self.existing.findData(rules.get(frame_key(message))) if message else 0))
        self.load_rule()

    def load_rule(self):
        rule = self.existing.currentData()
        key = rule.key if rule else frame_key(self.message) if self.message else (0x321, False, False)
        identifier, extended, fd = key
        self.identifier.setText(f"{identifier:X}")
        self.extended.setChecked(extended)
        self.fd.setChecked(fd)
        self.length.setValue(rule.length if rule else len(self.message.data) if self.message else 8)
        self.table.setRowCount(0)
        if rule:
            for field in rule.fields:
                values = list(astuple(field))
                values[4] = "signed" if field.signed else "unsigned"
                self.add_row(values)
        else:
            self.add_row()

    def add_row(self, values=("Value", 0, 1, "little", "unsigned", 1, 0, "")):
        index = self.table.rowCount()
        self.table.insertRow(index)
        for column, value in enumerate(values):
            self.table.setItem(index, column, QTableWidgetItem(str(value)))

    def save(self):
        rows = []
        try:
            for index in range(self.table.rowCount()):
                name, start, size, order, kind, scale, offset, unit = (
                    self.table.item(index, column).text().strip() for column in range(8)
                )
                if kind.lower() not in ("signed", "unsigned"):
                    raise ValueError(self.t("{name}: type must be signed or unsigned.", name=name))
                rows.append((name, int(start), int(size), order.lower(), kind.lower() == "signed", float(scale), float(offset), unit))
            self.rule = ManualRule.from_values(self.identifier.text(), self.extended.isChecked(),
                                               self.fd.isChecked(), self.length.value(), rows)
        except ValueError as exc:
            QMessageBox.warning(self, self.t("Invalid manual protocol"), self.t(str(exc)))
            return
        self.accept()


def display_value(value):
    return f"{value:.8g}" if isinstance(value, float) else str(value)


class SignalPlot(QWidget):
    def __init__(self, text):
        super().__init__()
        self.t = text
        self.samples = []
        self.setMinimumHeight(125)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), QColor("#162235"))
            painter.setPen(QColor("#aebfd4"))
            if not self.samples:
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.t("No numeric samples for this frame"))
                return
            width, height = max(1, self.width() - 24), max(1, self.height() - 50)
            samples = sorted(self.samples, key=lambda sample: sample[0])
            times, values = zip(*samples)
            low, high = min(values), max(values)
            span = times[-1] - times[0]
            spread = high - low
            painter.drawText(12, 18, self.t("Samples {count}     Min {low}     Max {high}     {span:.2f} s",
                                           count=len(samples), low=display_value(low), high=display_value(high), span=span))
            points = [QPointF(12 + width * ((stamp - times[0]) / span if span else 0.5),
                              28 + height * (1 - (value - low) / spread if spread and isfinite(spread) else 0.5))
                      for stamp, value in samples]
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor("#5eead4"), 2))
            if len(points) == 1:
                painter.setBrush(QColor("#5eead4"))
                painter.drawEllipse(points[0], 2, 2)
            else:
                painter.drawPolyline(QPolygonF(points))


class FrameInspector(QDialog):
    def __init__(self, ui, parent):
        super().__init__(parent)
        self.t = ui.text
        self.setStyleSheet(CONSOLE_STYLE)
        ui.bind(self.setWindowTitle, "Frame Details & Signals")
        self.resize(710, 395)
        self.message = None
        self.result = None
        self.pending = None
        self.last_bytes = b""
        self.history = deque(maxlen=ROW_LIMIT)
        self.decoded_names = {}
        self.byte_count = 0
        layout = QVBoxLayout(self)
        self.heading = QLabel()
        self.heading.setTextFormat(Qt.TextFormat.PlainText)
        self.heading.setWordWrap(True)
        layout.addWidget(self.heading)
        self.payload = QLabel()
        self.payload.setTextFormat(Qt.TextFormat.RichText)
        self.payload.setWordWrap(True)
        self.payload.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.payload)
        self.table = QTableWidget(0, 3)
        for column, title in enumerate(("Signal", "Value", "Unit")):
            item = QTableWidgetItem()
            self.table.setHorizontalHeaderItem(column, item)
            ui.bind(item.setText, title)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 205)
        self.table.setColumnWidth(2, 88)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table)
        controls = QHBoxLayout()
        self.follow = ui.widget(QCheckBox("Follow this CAN ID"))
        self.follow.setChecked(True)
        ui.bind(self.follow.setToolTip, "Add new frames with the same ID, format and direction to the plot")
        self.signal = QComboBox()
        self.signal.currentIndexChanged.connect(self.rebuild_plot)
        controls.addWidget(self.follow)
        controls.addWidget(ui.widget(QLabel("Plot signal")))
        controls.addWidget(self.signal, stretch=1)
        layout.addLayout(controls)
        self.plot = SignalPlot(self.t)
        layout.addWidget(self.plot)

    def rebuild_plot(self):
        name = self.signal.currentData()
        if isinstance(name, int):
            self.plot.samples = [(message.timestamp, message.data[name]) for message, _values in self.history
                                 if name < len(message.data)]
        else:
            self.plot.samples = [(message.timestamp, values[name]) for message, values in self.history if name in values]
        self.plot.update()

    def reset_history(self):
        self.pending = None
        self.last_bytes = b""
        self.history.clear()
        self.decoded_names.clear()
        self.byte_count = 0

    def clear(self):
        self.message = self.result = None
        self.reset_history()
        self.update_signal_choices()
        self.rebuild_plot()

    def start(self, message, result, history):
        self.reset_history()
        for previous, decoded in history:
            self.remember(previous, decoded)
        if not self.history and is_data_frame(message):
            self.remember(message, result)
        self.update_frame(message, result)
        self.update_signal_choices()
        self.rebuild_plot()

    def remember(self, message, result):
        heading, fields = result if result is not None else (None, ())
        values = {name: value for name, value, _unit in fields
                  if isinstance(value, (int, float)) and isfinite(value)}
        if values:
            self.decoded_names.update(dict.fromkeys(values, heading == J1939_LABEL))
        self.byte_count = max(self.byte_count, len(message.data))
        self.history.append((message, values))

    def update_signal_choices(self, *, translate=False):
        keys = [*self.decoded_names, *range(self.byte_count)]
        if not translate and keys == [self.signal.itemData(index) for index in range(self.signal.count())]:
            return
        previous = self.signal.currentData()
        with QSignalBlocker(self.signal):
            self.signal.clear()
            for name, localized in self.decoded_names.items():
                self.signal.addItem(self.t(name) if localized else name, name)
            for index in range(self.byte_count):
                self.signal.addItem(self.t("Byte {index}", index=index), index)
            self.signal.setCurrentIndex(max(0, self.signal.findData(previous)))

    def follows(self, message):
        return (self.isVisible() and self.follow.isChecked() and self.message is not None
                and is_data_frame(self.message) and is_data_frame(message)
                and group_key(message) == group_key(self.message))

    def observe(self, message, result):
        self.pending = message, result
        self.remember(message, result)

    def refresh(self):
        if self.pending is not None:
            message, result = self.pending
            self.pending = None
            self.update_frame(message, result)
            self.update_signal_choices()
            self.rebuild_plot()

    def update_frame(self, message, result):
        self.message = message
        self.result = result
        self.payload.setText(" ".join(
            f'<b style="color:#5eead4">{value:02X}</b>'
            if index < len(self.last_bytes) and value != self.last_bytes[index] else f"{value:02X}"
            for index, value in enumerate(message.data)
        ))
        self.last_bytes = bytes(message.data)
        self.render_frame_labels()

    def retranslate_frame(self):
        if self.message is not None:
            self.render_frame_labels()
            self.update_signal_choices(translate=True)
        self.plot.update()

    def render_frame_labels(self):
        message, result = self.message, self.result
        heading, fields = result if result is not None else ("Raw data · no matching decoder", ())
        j1939 = heading == J1939_LABEL
        self.heading.setText(self.t("{frame} · {direction} · {count} bytes · {heading}", frame=key_label(frame_key(message)),
                                    direction="RX" if message.is_rx else "TX", count=len(message.data), heading=self.t(heading)))
        if not message.data:
            self.payload.setText(self.t("No payload"))
        self.table.setRowCount(len(fields))
        for row, (name, value, unit) in enumerate(fields):
            shown_value = self.t(value) if j1939 and name == "PGN name" else display_value(value)
            for column, text in enumerate((self.t(name) if j1939 else name, shown_value, unit)):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.table.setItem(row, column, item)
