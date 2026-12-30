import csv
import json
import subprocess
import sys
import time
from dataclasses import astuple
from pathlib import Path
from queue import Empty

from PySide6.QtCore import QProcess, QRegularExpression, QSettings, QSize, QStringListModel, Qt, QTimer
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QCompleter, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton, QSizePolicy, QStackedWidget,
    QStyle, QStyleOptionFrame, QTableView, QVBoxLayout, QWidget,
)

from . import APP_TITLE
from .can_settings import IP, PKEXEC, CanSettingsError, configure_batch, describe_can_settings, read_can_settings
from .decoder import DbcDecoder, Decoder, ManualRule, frame_key, is_data_frame, key_label
from .inspection import FrameInspector, ManualDialog, display_value
from .j1939 import J1939_LABEL
from .language import UiLanguage
from .protocol import make_frame, parse_can_id
from .style import CONSOLE_STYLE
from .trace import HEADERS, ROW_LIMIT, SummaryModel, TraceFilter, TraceModel, TraceRecorder, group_key, read_trace_csv, row_message, trace_row
from .transport import BusWorker


def label(text, role):
    caption = QLabel(text)
    caption.setProperty("role", role)
    return caption


def card():
    panel = QWidget()
    panel.setProperty("panel", True)
    return panel


def rate_picker(rates, default, maximum):
    picker = QComboBox()
    picker.setEditable(True)
    picker.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    picker.setValidator(QIntValidator(1, maximum, picker))
    picker.addItems([str(rate) for rate in rates])
    picker.setCurrentText(str(default))
    return picker


def input_width(field, text):
    field.ensurePolished()
    option = QStyleOptionFrame()
    field.initStyleOption(option)
    metrics = field.fontMetrics()
    size = QSize(metrics.horizontalAdvance(text) + 4, metrics.height())
    return field.style().sizeFromContents(QStyle.ContentsType.CT_LineEdit, option, size, field).width()


class CanIdCompleter(QCompleter):
    def splitPath(self, path):
        return [path.strip().lower().removeprefix("0x").lstrip("0")]


class MainWindow(QMainWindow):
    def __init__(self, *, simulate=False, channel="can0", fd=False):
        super().__init__()
        self.resize(1140, 700)
        self.setStyleSheet(CONSOLE_STYLE)
        self.worker = None
        self.is_connected = False
        self.last_rx = None
        self.total_rows = 0
        self.rx_total = self.tx_total = self.error_total = 0
        self.csv_name = None
        self.configure_process = None
        self.decoder = Decoder()
        self.settings = QSettings("Quectel", "CAN Sensor Console")
        self.ui = UiLanguage(self)
        self.t = self.ui.text
        self.ui.bind(self.setWindowTitle, APP_TITLE)
        localized = self.ui.widget
        self.load_manual_rules()
        self.inspector = FrameInspector(self.ui, self)
        self.recorder = None
        self.can_link = None
        self.link_error = None
        self.last_decoded = None
        self.filter_value = None

        panel = QWidget()
        panel.setObjectName("console")
        self.setCentralWidget(panel)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 12, 18, 12)
        layout.setSpacing(8)
        header = QHBoxLayout()
        heading = QVBoxLayout()
        heading.setSpacing(1)
        brand = localized(QLabel("QUECTEL PI M2  /  HARDWARE LAB"))
        brand.setObjectName("brand")
        title = localized(QLabel(APP_TITLE))
        title.setObjectName("title")
        heading.addWidget(brand)
        heading.addWidget(title)
        header.addLayout(heading, stretch=1)
        self.bus_state = QLabel()
        self.bus_state.setObjectName("busState")
        header.addWidget(self.bus_state, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.can_settings_button = QPushButton()
        self.can_settings_button.setObjectName("canSettingsButton")
        self.can_settings_button.setCheckable(True)
        header.addWidget(self.can_settings_button)
        self.language_button = QPushButton()
        self.language_button.clicked.connect(self.toggle_language)
        header.addWidget(self.language_button)
        self.exit_button = localized(QPushButton("Exit"))
        self.exit_button.setObjectName("exitButton")
        self.ui.bind(self.exit_button.setToolTip, f"Close {APP_TITLE}")
        self.exit_button.clicked.connect(self.close)
        header.addWidget(self.exit_button)
        layout.addLayout(header)

        self.mode = QComboBox()
        self.mode.addItem("External CAN bus", False)
        self.mode.addItem("Built-in simulation", True)
        self.ui.combo(self.mode)
        simulated_source = simulate or sys.platform != "linux"
        self.mode.setCurrentIndex(int(simulated_source))
        self.profile = QComboBox()
        for title, mode in (("Raw CAN", "raw"), (J1939_LABEL, "j1939"), ("Imported DBC", "dbc"),
                            ("Manual protocol", "manual")):
            self.profile.addItem(title, mode)
        self.ui.combo(self.profile)
        self.ui.bind(self.profile.setToolTip,
                     "Choose how to interpret captured CAN frames. This does not change CAN settings.")
        self.channel = QLineEdit(channel)
        self.ui.bind(self.channel.setToolTip, "Linux SocketCAN interface, e.g. can0")
        self.channel.editingFinished.connect(self.refresh_can_settings)
        self.frame_format = QComboBox()
        self.frame_format.addItem("Classical CAN", False)
        self.frame_format.addItem("CAN FD", True)
        self.ui.combo(self.frame_format)
        self.frame_format.setCurrentIndex(int(fd))
        self.ui.bind(self.frame_format.setToolTip, "Set the frame mode before applying bus settings or connecting.")
        self.frame_format.currentIndexChanged.connect(self.update_controls)
        self.connect_button = QPushButton("Connect")
        self.connect_button.setObjectName("connectButton")
        self.connect_button.clicked.connect(self.toggle_connection)
        self.mode.currentIndexChanged.connect(self.source_changed)
        self.profile.currentIndexChanged.connect(self.profile_changed)
        source_panel = card()
        controls = QGridLayout(source_panel)
        controls.setContentsMargins(12, 9, 12, 9)
        controls.setHorizontalSpacing(12)
        controls.setVerticalSpacing(4)
        for column, (name, control) in enumerate((
            ("Data source", self.mode), ("Decoding mode", self.profile), ("Interface", self.channel),
            ("Frame format", self.frame_format),
        )):
            caption = localized(label(name, "caption"))
            caption.setBuddy(control)
            controls.addWidget(caption, 0, column)
            controls.addWidget(control, 1, column)
        controls.setColumnStretch(0, 3)
        controls.setColumnStretch(1, 3)
        controls.setColumnStretch(2, 1)
        controls.setColumnStretch(3, 2)
        controls.addWidget(self.connect_button, 1, 4)
        self.source_hint = label("", "caption")
        self.source_hint.setWordWrap(True)
        controls.addWidget(self.source_hint, 2, 0, 1, 5)
        self.settings_panel = QWidget()
        timing = QGridLayout(self.settings_panel)
        timing.setContentsMargins(0, 0, 0, 0)
        self.bitrate = rate_picker((125000, 250000, 500000, 1000000), 500000, 1000000)
        self.data_bitrate = rate_picker((500000, 1000000, 2000000, 4000000, 5000000, 8000000), 2000000, 8000000)
        for column, (name, control) in enumerate((
            ("Arbitration bitrate (bit/s)", self.bitrate), ("FD data bitrate (bit/s)", self.data_bitrate),
        )):
            caption = localized(label(name, "caption"))
            caption.setBuddy(control)
            timing.addWidget(caption, 0, column)
            timing.addWidget(control, 1, column)
        self.apply_can_button = localized(QPushButton("Apply CAN settings…"))
        self.ui.bind(self.apply_can_button.setToolTip, "Reconfigure the Linux CAN interface; administrator authorization is required")
        self.apply_can_button.clicked.connect(self.apply_can_settings)
        timing.addWidget(self.apply_can_button, 1, 2)
        controls.addWidget(self.settings_panel, 3, 0, 1, 5)
        self.settings_panel.hide()
        self.can_settings_button.toggled.connect(self.settings_panel.setVisible)
        self.can_settings_button.toggled.connect(self.update_can_settings_button)
        self.current_can_settings = label("", "caption")
        self.current_can_settings.setWordWrap(True)
        controls.addWidget(self.current_can_settings, 4, 0, 1, 5)
        layout.addWidget(source_panel)

        protocol_panel = card()
        protocol_controls = QHBoxLayout(protocol_panel)
        protocol_controls.setContentsMargins(12, 7, 12, 7)
        self.protocol_status = label("", "caption")
        self.protocol_status.setTextFormat(Qt.TextFormat.PlainText)
        self.protocol_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.protocol_status.setWordWrap(True)
        self.protocol_status.setMinimumWidth(210)
        protocol_controls.addWidget(self.protocol_status, stretch=1)
        import_dbc = localized(QPushButton("Import DBC…"))
        import_dbc.clicked.connect(self.open_dbc)
        protocol_controls.addWidget(import_dbc)
        manual = localized(QPushButton("Manual Setup…"))
        manual.clicked.connect(self.edit_manual)
        protocol_controls.addWidget(manual)
        details = localized(QPushButton("Frame Details / Plot"))
        details.clicked.connect(self.show_details)
        protocol_controls.addWidget(details)
        layout.addWidget(protocol_panel)

        filters = QHBoxLayout()
        self.view = QComboBox()
        self.view.addItems(("By ID", "Live Trace"))
        self.ui.combo(self.view)
        self.view.currentIndexChanged.connect(self.change_view)
        self.direction = QComboBox()
        self.direction.addItem("RX + TX", "")
        self.direction.addItem("RX", "RX")
        self.direction.addItem("TX", "TX")
        self.direction.currentIndexChanged.connect(self.filter_direction)
        self.follow_trace = localized(QCheckBox("Follow live"))
        self.ui.bind(self.follow_trace.setToolTip, "Pause or resume scrolling; capture and recording continue")
        self.follow_trace.setChecked(True)
        self.filter_id = QLineEdit()
        self.ui.bind(self.filter_id.setPlaceholderText, "Filter CAN ID (hex)")
        self.ui.bind(self.filter_id.setAccessibleName, "Filter CAN ID (hex)")
        self.filter_suggestions = QStringListModel(self.filter_id)
        completer = CanIdCompleter(self.filter_suggestions, self.filter_id)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setMaxVisibleItems(8)
        self.filter_id.setCompleter(completer)
        self.filter_id.textEdited.connect(self.refresh_id_suggestions)
        self.filter_error = False
        self.filter_id.textChanged.connect(self.apply_filter)
        clear = localized(QPushButton("Clear"))
        clear.clicked.connect(self.clear_trace)
        self.open_csv_button = localized(QPushButton("Open CSV…"))
        self.open_csv_button.clicked.connect(self.open_csv)
        export = localized(QPushButton("Export CSV…"))
        export.clicked.connect(self.export_csv)
        self.record_button = QPushButton("Record…")
        self.record_button.clicked.connect(self.toggle_recording)
        for item in (self.view, self.direction, self.filter_id, self.follow_trace, clear,
                     self.open_csv_button, export, self.record_button):
            filters.addWidget(item, stretch=int(item is self.filter_id))
        layout.addLayout(filters)

        self.model = TraceModel(self.t, self)
        self.proxy = TraceFilter(self)
        self.proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(27)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(80)
        self.table.doubleClicked.connect(lambda _index: self.show_details())
        self.summary = SummaryModel(self.t, self)
        self.summary_table = QTableView()
        self.summary_table.setModel(self.summary)
        self.summary_table.setAlternatingRowColors(True)
        self.summary_table.setShowGrid(False)
        self.summary_table.verticalHeader().hide()
        self.summary_table.verticalHeader().setDefaultSectionSize(27)
        self.summary_table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.summary_table.setWordWrap(False)
        self.summary_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.summary_table.doubleClicked.connect(self.show_group_trace)
        self.trace_views = QStackedWidget()
        self.trace_views.addWidget(self.summary_table)
        self.trace_views.addWidget(self.table)
        layout.addWidget(self.trace_views, stretch=1)

        send_group = card()
        send_box = QHBoxLayout(send_group)
        send_box.setContentsMargins(12, 7, 12, 7)
        send_box.addWidget(localized(label("Send frame", "section")))
        self.tx_id = QLineEdit("123")
        self.tx_data = QLineEdit("01 02 03 04")
        self.ui.bind(self.tx_data.setPlaceholderText, "Hex payload")
        self.tx_extended = localized(QCheckBox("Extended"))
        self.tx_fd = QCheckBox("FD")
        self.tx_brs = QCheckBox("BRS")
        self.tx_fd.toggled.connect(self.update_controls)
        self.send_button = localized(QPushButton("Send"))
        self.ui.bind(self.send_button.setToolTip, "Send one test frame on an isolated bench bus only")
        self.send_button.clicked.connect(self.send_frame)
        for item in (QLabel("CAN ID"), self.tx_id, localized(QLabel("Data")), self.tx_data,
                     self.tx_extended, self.tx_fd, self.tx_brs, self.send_button):
            send_box.addWidget(item, stretch=int(item is self.tx_data))
        layout.addWidget(send_group)

        self.stats = QLabel()
        self.statusBar().setSizeGripEnabled(False)
        self.statusBar().addPermanentWidget(self.stats)
        self.statusBar().messageChanged.connect(lambda text: self.statusBar().setToolTip(text))
        self.show_status("Disconnected")
        self.link_monitor = QProcess(self)
        self.link_monitor.finished.connect(self.link_report)
        self.health_timer = QTimer(self)
        self.health_timer.timeout.connect(self.poll_link)
        self.health_timer.start(1000)
        self.summary_dirty = False
        self.summary_tick = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_trace)
        self.timer.start(80)
        self.auto_connect = QTimer(self)
        self.auto_connect.setSingleShot(True)
        self.auto_connect.timeout.connect(self.toggle_connection)
        self.profile_changed()
        self.change_view()
        self.update_controls()
        self.refresh_can_settings()
        self.set_language(self.settings.value("language", "EN", type=str))
        if simulate:
            self.auto_connect.start(0)

    def toggle_language(self):
        self.set_language("EN" if self.ui.code == "CH" else "CH")
        self.settings.setValue("language", self.ui.code)

    def set_language(self, code):
        self.ui.change("CH" if code == "CH" else "EN")
        self.update_can_settings_button()
        chinese = self.ui.code == "CH"
        self.language_button.setText("ZH/en" if chinese else "zh/EN")
        self.language_button.setToolTip("切换到英文" if chinese else "Switch to Chinese")
        self.update_source_hint()
        self.update_controls()
        self.update_protocol_status()
        self.update_link_label()
        self.update_record_status()
        self.update_stats()
        self.update_filter_hint()
        self.model.retranslate()
        self.summary.retranslate()
        self.resize_columns()
        self.filter_id.setMinimumWidth(input_width(self.filter_id, self.filter_id.placeholderText()))
        self.tx_id.setFixedWidth(input_width(self.tx_id, "0x1FFFFFFF"))
        self.inspector.retranslate_frame()
        self.render_status()

    def resize_columns(self):
        trace_samples = ("2026-12-24T12:34:56.789+08:00", "RX", "0x1FFFFFFF",
                         self.t("Extended") + " FD+BRS", "64", None, self.t("Built-in simulation"))
        summary_samples = (key_label((0x1FFFFFFF, True, True)), "RX", "999999", "99999.9",
                           "12:34:56.789", None, "0, 2, 4, 6, 8, 10, 12, 14")
        for table, samples in ((self.table, trace_samples), (self.summary_table, summary_samples)):
            header = table.horizontalHeader()
            table.ensurePolished()
            header.ensurePolished()
            for column, sample in enumerate(samples):
                if sample is not None:
                    width = table.fontMetrics().horizontalAdvance(sample) + 12
                    header.resizeSection(column, max(header.sectionSizeHint(column), width))

    def update_can_settings_button(self):
        self.can_settings_button.setText(self.t("Hide CAN Settings" if self.can_settings_button.isChecked()
                                                else "Show CAN Settings"))

    def show_status(self, source, timeout=0, **values):
        self.status_notice = source, values, time.monotonic() + timeout / 1000 if timeout else None
        self.render_status()

    def render_status(self):
        source, values, expires = self.status_notice
        remaining = max(0, int((expires - time.monotonic()) * 1000)) if expires else 0
        if expires and not remaining:
            self.statusBar().clearMessage()
        else:
            self.statusBar().showMessage(self.t(source, **values), remaining)

    def show_worker_issue(self, issue):
        prefix, _, detail = issue.partition(": ")
        self.show_status(prefix + ": {detail}" if detail else "{detail}", detail=detail or issue)

    def source_changed(self):
        self.clear_trace()
        self.update_source_hint()
        self.update_controls()
        self.refresh_can_settings()

    def update_source_hint(self):
        self.source_hint.setText(self.t("Built-in frames only; the CAN port is not used." if self.mode.currentData() else
                                        "Connect the wired sensor or test adapter, match its bitrate in CAN Settings, then select Connect."))

    def set_profile(self, mode):
        index = self.profile.findData(mode)
        if self.profile.currentIndex() == index:
            self.profile_changed()
        else:
            self.profile.setCurrentIndex(index)

    def profile_changed(self):
        self.decoder.mode = self.profile.currentData()
        self.decoder.reset()
        self.last_decoded = None
        for row in self.model.rows:
            self.consume_protocol(row_message(row))
        if self.inspector.isVisible() and self.inspector.message is not None:
            message = self.inspector.message
            latest = self.decoder.latest.get(frame_key(message))
            if self.inspector.follow.isChecked() and message.is_rx and latest:
                message = latest[0]
            self.inspect_frame(message)
        self.update_source_hint()
        self.update_protocol_status()

    def consume_protocol(self, message):
        result = self.decoder.observe(message)
        if result is not None:
            self.last_decoded = message, result
        return result

    def update_protocol_status(self):
        mode = self.decoder.mode
        recent = self.csv_name or (self.is_connected and self.last_rx is not None and time.monotonic() - self.last_rx <= 2)
        if mode == "raw":
            text = self.t("Raw CAN · signal decoding disabled.")
        elif mode == "dbc" and self.decoder.dbc is None:
            text = self.t("Select Import DBC to load your sensor's message definitions.")
        elif mode == "manual" and not self.decoder.manual:
            text = self.t("Select Manual Setup to define one or more CAN messages.")
        else:
            name = self.decoder.dbc.name if mode == "dbc" else self.profile.currentText()
            if self.last_decoded is not None and (self.csv_name or (recent and time.time() - self.last_decoded[0].timestamp <= 2)):
                message, (decoded_name, values) = self.last_decoded
                readings = "  ·  ".join(f"{self.t(key) if mode == 'j1939' else key} {display_value(value)} {unit}".rstrip()
                                        for key, value, unit in values[:3])
                text = f"{name} · 0x{message.arbitration_id:X} · {readings or decoded_name}"
            else:
                availability = self.t("No recent matching frames" if self.is_connected else "No matching frames")
                text = f"{name} · {availability}"
        if text != self.protocol_status.toolTip():
            self.protocol_status.setToolTip(text)
            self.protocol_status.setText(text)

    def load_manual_rules(self):
        try:
            definitions = json.loads(self.settings.value("manual_rules", "[]", type=str))
            for identifier, extended, fd, length, fields in definitions:
                rule = ManualRule.from_values(identifier, extended, fd, length, fields)
                self.decoder.manual[rule.key] = rule
        except (ValueError, TypeError):
            pass

    def edit_manual(self):
        message = self.selected_message()
        if message is not None and (not is_data_frame(message) or not message.data):
            message = None
        dialog = ManualDialog(self.decoder.manual, message, self.t, self)
        if dialog.exec():
            rule = dialog.rule
            self.decoder.manual[rule.key] = rule
            self.settings.setValue("manual_rules", json.dumps([
                (f"{identifier:X}", extended, fd, definition.length, [astuple(field) for field in definition.fields])
                for (identifier, extended, fd), definition in self.decoder.manual.items()
            ]))
            self.set_profile("manual")

    def open_dbc(self):
        path, _ = QFileDialog.getOpenFileName(self, self.t("Import CAN database"), "", self.t("CAN database (*.dbc)"))
        if not path:
            return
        try:
            self.decoder.dbc = DbcDecoder(path)
        except ImportError:
            QMessageBox.warning(self, self.t("DBC decoder unavailable"),
                                self.t("Install the cantools dependency and restart the console."))
            return
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, self.t("Could not import DBC"), str(exc))
            return
        except Exception as exc:
            QMessageBox.warning(self, self.t("Could not parse DBC"), str(exc))
            return
        self.set_profile("dbc")
        dbc = self.decoder.dbc
        self.show_status("Loaded {name}: {count} messages; {skipped} ambiguous definitions skipped", 7000,
                         name=dbc.name, count=len(dbc.messages), skipped=len(dbc.duplicates))

    def update_bus_state(self):
        receiving = self.is_connected and self.last_rx is not None and time.monotonic() - self.last_rx <= 2
        info = (self.can_link or {}).get("linkinfo", {}).get("info_data", {})
        fault = info.get("state") in ("BUS-OFF", "ERROR-PASSIVE", "ERROR-WARNING")
        down = self.can_link is not None and "UP" not in self.can_link.get("flags", [])
        external = not self.mode.currentData() and not self.csv_name
        if not self.is_connected:
            if self.configure_process is not None:
                text = "Applying CAN settings"
            elif self.worker is not None:
                text = "Connecting / closing"
            else:
                text = "Offline CSV" if self.csv_name else "CAN interface down" if external and down else "Disconnected"
        elif external and (fault or down):
            text = "CAN interface down" if down else info["state"]
        elif receiving:
            text = "Simulation active" if self.worker.simulated else "CAN traffic detected"
        elif self.last_rx is None:
            text = "Waiting for frames"
        else:
            text = "No recent frames"
        text = self.t(text)
        if self.bus_state.text() != text:
            self.bus_state.setText(text)
        healthy = receiving and not (external and (fault or down))
        alert = external and (fault or down)
        if self.bus_state.property("receiving") != healthy or self.bus_state.property("alert") != alert:
            self.bus_state.setProperty("receiving", healthy)
            self.bus_state.setProperty("alert", alert)
            self.bus_state.style().unpolish(self.bus_state)
            self.bus_state.style().polish(self.bus_state)

    def update_controls(self):
        idle = self.worker is None and self.configure_process is None
        configurable = idle and not self.mode.currentData() and sys.platform == "linux"
        self.mode.setEnabled(idle)
        self.channel.setEnabled(idle and not self.mode.currentData())
        self.frame_format.setEnabled(idle)
        self.bitrate.setEnabled(configurable)
        self.data_bitrate.setEnabled(configurable and self.frame_format.currentData())
        self.apply_can_button.setEnabled(configurable)
        self.open_csv_button.setEnabled(idle)
        self.record_button.setEnabled(self.is_connected or self.recorder is not None)
        self.connect_button.setText(self.t("Disconnect" if self.is_connected else "Cancel" if self.worker else "Connect"))
        self.connect_button.setEnabled(self.configure_process is None and
                                       (self.worker is None or not self.worker.isInterruptionRequested()))
        self.send_button.setEnabled(self.is_connected)
        self.tx_fd.setEnabled(self.is_connected and self.frame_format.currentData())
        self.tx_brs.setEnabled(self.tx_fd.isEnabled() and self.tx_fd.isChecked())
        self.update_bus_state()

    def toggle_connection(self):
        if self.configure_process is not None:
            return
        if self.worker is not None:
            self.is_connected = False
            self.worker.requestInterruption()
            self.connect_button.setEnabled(False)
            self.show_status("Disconnecting…")
        else:
            self.clear_trace()
            self.worker = BusWorker(self.mode.currentData(), self.channel.text().strip(),
                                    self.frame_format.currentData(), self)
            self.worker.ready.connect(self.on_connected)
            self.worker.issue.connect(self.show_worker_issue)
            self.worker.finished.connect(self.on_disconnected)
            self.show_status("Connecting…")
            self.worker.start()
        self.update_controls()

    def on_connected(self):
        if self.worker is None or self.worker.isInterruptionRequested():
            return
        self.is_connected = True
        if self.worker.simulated:
            self.show_status("Connected: Built-in simulation")
        else:
            self.show_status("Connected: {device}", device=self.worker.channel)
        self.update_controls()

    def on_disconnected(self):
        self.drain_trace()
        self.stop_recording()
        if self.worker is not None:
            self.worker.deleteLater()
            self.worker = None
        self.is_connected = False
        self.last_rx = None
        if not self.status_notice[0].startswith("Connection interrupted"):
            self.show_status("Disconnected (system interface unchanged)")
        self.update_controls()

    def update_trace(self):
        if self.worker is not None:
            source = "Built-in simulation" if self.worker.simulated else self.worker.channel
            rows = []
            for _ in range(512):
                try:
                    message = self.worker.frames.get_nowait()
                except Empty:
                    break
                rows.append(trace_row(message, source))
                self.observe_frame(message)
            self.model.append(rows)
            if rows and self.follow_trace.isChecked() and self.view.currentIndex() == 1:
                self.table.scrollToBottom()
            self.total_rows += len(rows)
            if self.recorder is not None:
                try:
                    self.recorder.append(rows)
                except (OSError, csv.Error) as exc:
                    self.stop_recording(self.t("Recording stopped: {reason}", reason=exc))
                else:
                    self.update_record_status()
        if self.summary_dirty and self.view.currentIndex() == 0:
            self.summary_tick += 1
            if self.summary_tick >= 4:
                self.refresh_summary()
        self.inspector.refresh()
        self.update_bus_state()
        self.update_protocol_status()
        self.update_stats()

    def update_stats(self):
        dropped = self.worker.dropped if self.worker is not None else 0
        suffix = (self.t(" · Preview {shown:,}/{total:,}", shown=len(self.model.rows), total=self.total_rows)
                  if self.csv_name else self.t(" · Queue drops {count:,}", count=dropped))
        self.stats.setText(self.t("RX {rx:,}  ·  TX {tx:,}  ·  Error frames {errors:,}",
                                  rx=self.rx_total, tx=self.tx_total, errors=self.error_total) + suffix)

    def drain_trace(self):
        if self.worker is not None:
            while not self.worker.frames.empty():
                self.update_trace()

    def observe_frame(self, message):
        if message.is_error_frame:
            self.error_total += 1
        elif message.is_rx:
            self.rx_total += 1
            self.last_rx = time.monotonic()
        else:
            self.tx_total += 1
        self.summary.observe(message)
        self.summary_dirty = True
        result = self.consume_protocol(message)
        if self.inspector.follows(message):
            self.inspector.observe(message, result if message.is_rx else self.decoder.decode(message))

    def refresh_summary(self):
        self.summary.refresh(self.filter_value, self.direction.currentData() or "")
        self.summary_dirty = False
        self.summary_tick = 0

    def change_view(self):
        index = self.view.currentIndex()
        self.trace_views.setCurrentIndex(index)
        self.follow_trace.setEnabled(index == 1)
        if index == 0:
            self.proxy.set_group(None)
            self.refresh_summary()
        elif self.follow_trace.isChecked():
            self.table.scrollToBottom()

    def filter_direction(self):
        self.proxy.set_group(None)
        self.proxy.set_direction(self.direction.currentData() or "")
        self.refresh_summary()

    def show_group_trace(self, index):
        key = self.summary.rows[index.row()]
        self.filter_id.setText(f"{key[0]:X}")
        self.direction.setCurrentText("RX" if key[3] else "TX")
        self.proxy.set_group(key)
        self.view.setCurrentIndex(1)
        self.show_status("History: {frame} · {direction}", 6000,
                         frame=key_label(key[:3]), direction=self.direction.currentText())

    def selected_message(self):
        if self.view.currentIndex() == 0:
            index = self.summary_table.currentIndex()
            if index.isValid():
                record = self.summary.records.get(self.summary.rows[index.row()])
                if record:
                    return record[0]
        else:
            index = self.proxy.mapToSource(self.table.currentIndex())
            if index.isValid():
                return row_message(self.model.rows[index.row()])
        return None

    def show_details(self):
        message = self.selected_message()
        if message is None and self.last_decoded is not None:
            message = self.last_decoded[0]
        if message is None:
            self.show_status("Select a frame in By ID or Live Trace first.", 6000)
            return
        self.inspect_frame(message)
        self.inspector.show()
        self.inspector.raise_()

    def inspect_frame(self, message):
        self.inspector.start(message, self.decoder.decode(message), self.plot_history(message))

    def plot_history(self, message):
        if not is_data_frame(message):
            return
        key = group_key(message)
        direction = "RX" if message.is_rx else "TX"
        for row in self.model.rows:
            if row[1] == direction and int(row[2], 16) == message.arbitration_id:
                previous = row_message(row)
                if is_data_frame(previous) and group_key(previous) == key:
                    yield previous, self.decoder.decode(previous)

    def toggle_recording(self):
        if self.recorder is not None:
            self.stop_recording()
            return
        if not self.is_connected:
            return
        default = time.strftime("can-recording-%Y%m%d-%H%M%S.csv")
        path, _ = QFileDialog.getSaveFileName(self, self.t("Record all captured frames"), default, "CSV (*.csv)",
                                              options=QFileDialog.Option.DontConfirmOverwrite)
        if not path or not self.is_connected:
            return
        try:
            self.recorder = TraceRecorder(path if path.lower().endswith(".csv") else path + ".csv")
        except OSError as exc:
            QMessageBox.warning(self, self.t("Could not start recording"), str(exc))
            return
        self.recorder.started = time.monotonic()
        self.update_record_status()
        self.show_status("Recording all captured frames to {name}", 6000, name=self.recorder.path.name)

    def update_record_status(self):
        if self.recorder is None:
            self.record_button.setText(self.t("Record…"))
            self.record_button.setToolTip(self.t("Continuously save captured frames; display filters do not affect recording"))
        else:
            elapsed = int(time.monotonic() - self.recorder.started)
            self.record_button.setText(self.t("Stop ({elapsed})", elapsed=f"{elapsed // 60}:{elapsed % 60:02}"))
            self.record_button.setToolTip(self.t("{path} · {count:,} frames", path=self.recorder.path, count=self.recorder.count))

    def stop_recording(self, error=""):
        if self.recorder is None:
            return False
        recorder, self.recorder = self.recorder, None
        try:
            recorder.close()
        except OSError as exc:
            error = error or self.t("Could not close the recording: {reason}", reason=exc)
        self.update_record_status()
        if error:
            self.show_status("Recording stopped", 8000)
            QMessageBox.warning(self, self.t("Recording stopped"), error)
        else:
            self.show_status("Recorded {count:,} frames · {path}", 8000, count=recorder.count, path=recorder.base)
        return True

    def clear_trace(self):
        self.model.clear()
        self.summary.clear()
        self.filter_suggestions.setStringList([])
        self.decoder.reset()
        self.last_decoded = self.last_rx = None
        self.rx_total = self.tx_total = self.error_total = 0
        self.total_rows = 0
        self.inspector.close()
        self.inspector.clear()
        self.proxy.set_group(None)
        if self.csv_name:
            self.csv_name = None
            self.show_status("Disconnected")
            self.update_bus_state()
        self.update_protocol_status()

    def refresh_can_settings(self):
        self.can_link = None
        self.link_error = None
        if not self.mode.currentData() and sys.platform == "linux":
            try:
                self.can_link = read_can_settings(self.channel.text().strip())
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                self.link_error = exc
        self.update_link_label()
        self.update_bus_state()

    def can_error_text(self, error):
        return self.t(error.message, **error.values) if isinstance(error, CanSettingsError) else self.t(str(error))

    def update_link_label(self):
        if self.mode.currentData():
            description = self.t("Built-in simulation does not change CAN interface settings.")
        elif sys.platform != "linux":
            description = self.t("CAN interface settings are available on Linux.")
        elif self.can_link is not None:
            description = describe_can_settings(self.can_link, self.t)
        else:
            description = self.can_error_text(self.link_error) if self.link_error else ""
        self.current_can_settings.setText(description)

    def set_link(self, link):
        self.can_link = link
        self.link_error = None
        self.update_link_label()

    def poll_link(self):
        if (sys.platform != "linux" or self.mode.currentData() or self.csv_name or self.configure_process is not None
                or self.link_monitor.state() != QProcess.ProcessState.NotRunning):
            return
        channel = self.channel.text().strip()
        self.link_monitor.start(IP, ["-j", "-details", "-statistics", "link", "show", "dev", channel])

    def link_report(self, code, status):
        output = self.link_monitor.readAllStandardOutput()
        self.link_monitor.readAllStandardError()
        if self.mode.currentData() or self.csv_name or self.configure_process is not None:
            return
        try:
            links = json.loads(bytes(output)) if code == 0 and status == QProcess.ExitStatus.NormalExit else []
            link = links[0]
            if link["ifname"] != self.channel.text().strip() or link["linkinfo"]["info_kind"] != "can":
                return
        except (ValueError, KeyError, IndexError):
            self.can_link = None
            return
        self.set_link(link)
        self.update_bus_state()

    def apply_can_settings(self):
        if not self.apply_can_button.isEnabled():
            return
        channel = self.channel.text().strip()
        fd = self.frame_format.currentData()
        try:
            bitrate = int(self.bitrate.currentText())
            data_bitrate = int(self.data_bitrate.currentText()) if fd else None
            if not 1 <= bitrate <= 1000000 or (fd and not bitrate <= data_bitrate <= 8000000):
                raise ValueError("Enter valid bitrates. The FD data bitrate must be at least the arbitration bitrate.")
            read_can_settings(channel)
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            QMessageBox.warning(self, self.t("Invalid CAN settings"), self.can_error_text(exc))
            return
        rate = f"{bitrate:,} bit/s / " + (f"FD {data_bitrate:,} bit/s" if fd else self.t("Classical CAN"))
        choice = QMessageBox.question(
            self, self.t("Apply CAN settings"),
            self.t("Restart {channel} with {rate}? This briefly interrupts communication on this interface.",
                   channel=channel, rate=rate),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if choice != QMessageBox.StandardButton.Yes:
            return
        batch = configure_batch(channel, bitrate, data_bitrate, fd)
        process = QProcess(self)
        self.configure_process = process
        process.started.connect(lambda: self.send_can_settings(process, batch))
        process.errorOccurred.connect(self.can_settings_process_error)
        process.finished.connect(self.can_settings_finished)
        self.show_status("Applying CAN settings; authorize the operation if prompted…")
        self.update_controls()
        process.start(PKEXEC, ["--disable-internal-agent", IP, "-batch", "-"])

    def send_can_settings(self, process, batch):
        process.write(batch)
        process.closeWriteChannel()

    def can_settings_process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.complete_can_settings("Could not start administrator authorization (pkexec).")

    def can_settings_finished(self, code, status):
        if code == 0 and status == QProcess.ExitStatus.NormalExit:
            self.complete_can_settings("")
            return
        details = bytes(self.configure_process.readAllStandardError()).decode("utf-8", errors="replace").strip()
        if code in (126, 127) and status == QProcess.ExitStatus.NormalExit:
            self.complete_can_settings(details or "Administrator authorization was cancelled or unavailable.")
        else:
            self.complete_can_settings((details or self.t("The CAN driver did not apply these settings.")) +
                                       "\n" + self.t("Check the current interface status before connecting."))

    def complete_can_settings(self, error):
        self.configure_process.deleteLater()
        self.configure_process = None
        self.update_controls()
        self.refresh_can_settings()
        if error:
            self.show_status("CAN settings were not applied")
            QMessageBox.warning(self, self.t("CAN settings failed"), self.t(error))
        else:
            self.show_status("CAN settings applied")

    def update_filter_hint(self):
        hint = ("Invalid CAN ID; previous filter remains active" if self.filter_error else
                "Type a CAN ID prefix to see suggestions from captured frames")
        self.filter_id.setToolTip(self.t(hint))

    def refresh_id_suggestions(self):
        direction = self.direction.currentData()
        if self.view.currentIndex() == 0:
            identifiers = {key[0] for key in self.summary.records
                           if not direction or key[3] == (direction == "RX")}
        else:
            identifiers = {int(row[2], 16) for row in self.model.rows if not direction or row[1] == direction}
        suggestions = [f"{identifier:X}" for identifier in sorted(identifiers)]
        if suggestions != self.filter_suggestions.stringList():
            self.filter_suggestions.setStringList(suggestions)

    def apply_filter(self, text):
        try:
            identifier = parse_can_id(text) if text.strip() else None
        except ValueError:
            self.filter_id.setStyleSheet("border: 1px solid #c33;")
            self.filter_error = True
            self.update_filter_hint()
            return
        self.filter_id.setStyleSheet("")
        self.filter_error = False
        self.update_filter_hint()
        self.filter_value = identifier
        self.proxy.set_group(None)
        self.proxy.setFilterRegularExpression(QRegularExpression(f"^0x0*{identifier:X}$" if identifier is not None else ""))
        self.refresh_summary()

    def send_frame(self):
        if not self.is_connected or self.worker is None:
            return
        fd = self.tx_fd.isEnabled() and self.tx_fd.isChecked()
        try:
            message = make_frame(self.tx_id.text(), self.tx_data.text(),
                                 self.tx_extended.isChecked(), fd, fd and self.tx_brs.isChecked())
        except ValueError as exc:
            self.show_status(str(exc), 6000)
            return
        if not self.worker.send_frame(message):
            self.show_status("Send queue is full; try again", 6000)

    def open_csv(self):
        if self.worker is not None or self.configure_process is not None:
            return
        path, _ = QFileDialog.getOpenFileName(self, self.t("Open trace CSV"), "", "CSV (*.csv)")
        if not path:
            return
        try:
            rows, count = read_trace_csv(path)
        except (OSError, ValueError, csv.Error) as exc:
            QMessageBox.warning(self, self.t("Could not open CSV"), self.t(str(exc)))
            return
        self.clear_trace()
        self.filter_id.clear()
        self.direction.setCurrentIndex(0)
        self.model.append(rows)
        self.total_rows = count
        self.csv_name = Path(path).name
        for row in rows:
            self.observe_frame(row_message(row))
        self.refresh_summary()
        self.update_protocol_status()
        self.show_status("Offline: {name} · showing {shown:,} of {total:,} frames", name=self.csv_name, shown=len(rows), total=count)
        self.update_bus_state()

    def export_csv(self):
        snapshot = [self.model.rows[self.proxy.mapToSource(self.proxy.index(index, 0)).row()]
                    for index in range(self.proxy.rowCount())]
        if not snapshot:
            self.show_status("No frames to export", 5000)
            return
        path, _ = QFileDialog.getSaveFileName(self, self.t("Export current filtered frames"), "can-trace.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(HEADERS)
                writer.writerows(snapshot)
        except OSError as exc:
            QMessageBox.warning(self, self.t("Export failed"), str(exc))
        else:
            self.show_status("Exported {count} frames", 5000, count=len(snapshot))

    def closeEvent(self, event):
        if self.configure_process is not None:
            self.show_status("Finish or cancel CAN settings authorization before closing")
            event.ignore()
            return
        self.auto_connect.stop()
        if self.worker is not None and self.worker.isRunning():
            self.worker.requestInterruption()
            if not self.worker.wait(1000):
                self.statusBar().showMessage("Closing CAN interface; try again shortly")
                event.ignore()
                return
        self.drain_trace()
        self.stop_recording()
        self.health_timer.stop()
        if self.link_monitor.state() != QProcess.ProcessState.NotRunning:
            self.link_monitor.kill()
            self.link_monitor.waitForFinished(200)
        self.inspector.close()
        super().closeEvent(event)
