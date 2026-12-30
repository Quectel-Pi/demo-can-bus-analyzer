from pathlib import Path


CHECK_MARK = Path(__file__).with_name("check-mark.svg").resolve().as_posix()

CONSOLE_STYLE = """
QMainWindow, QDialog, QWidget#console {
    background: #0e1726;
}
QWidget {
    color: #e8eff8;
    font-size: 14px;
}
QWidget[panel="true"] {
    background: #162235;
    border: 1px solid #2b3b52;
    border-radius: 10px;
}
QLabel#brand {
    color: #5eead4;
    font-size: 12px;
    font-weight: 700;
}
QLabel#title {
    font-size: 30px;
    font-weight: 700;
}
QLabel[role="section"] {
    font-size: 16px;
    font-weight: 700;
}
QLabel[role="caption"] {
    color: #aebfd4;
    font-size: 13px;
}
QLabel[role="metric"] {
    color: #b3fff3;
    font-size: 26px;
    font-weight: 700;
}
QLabel#busState {
    background: #24354e;
    color: #d0e0f4;
    border-radius: 7px;
    padding: 7px 11px;
    font-weight: 600;
}
QLabel#busState[receiving="true"] {
    background: #123c3b;
    color: #99f6e4;
}
QLabel#busState[alert="true"] {
    background: #572c40;
    color: #fecdd3;
}
QLineEdit, QSpinBox, QComboBox, QPushButton {
    background: #1e3048;
    border: 1px solid #3b506c;
    border-radius: 6px;
    padding: 6px 10px;
    min-height: 20px;
}
QComboBox {
    padding-right: 24px;
}
QComboBox::drop-down {
    width: 23px;
    border: none;
}
QComboBox QAbstractItemView {
    background: #1e3048;
    selection-background-color: #225c76;
    selection-color: #ffffff;
}
QLineEdit:focus, QComboBox:focus {
    border-color: #5eead4;
}
QPushButton:hover {
    border-color: #8ba7c7;
}
QPushButton:focus {
    border-color: #5eead4;
    border-style: dashed;
}
QPushButton:pressed {
    background: #102138;
}
QPushButton#canSettingsButton:checked {
    background: #164942;
    color: #b3fff3;
    border-color: #5eead4;
}
QPushButton#canSettingsButton:checked:hover {
    border-color: #99f6e4;
}
QPushButton#canSettingsButton:checked:pressed {
    background: #0d3733;
}
QPushButton#connectButton {
    background: #5eead4;
    color: #0b2526;
    border-color: #5eead4;
    font-weight: 700;
}
QPushButton#connectButton:hover {
    border-color: #0f766e;
}
QPushButton#connectButton:focus {
    border-color: #ffffff;
}
QPushButton#connectButton:pressed {
    background: #2dd4bf;
}
QPushButton#exitButton {
    color: #fecdd3;
    border-color: #694558;
}
QPushButton#exitButton:hover {
    border-color: #fda4af;
}
QPushButton#exitButton:pressed {
    background: #572c40;
}
QPushButton:disabled, QPushButton#connectButton:disabled, QLineEdit:disabled,
QComboBox:disabled, QCheckBox:disabled {
    color: #879ab3;
    background: #182638;
    border-color: #2b3b52;
}
QCheckBox {
    spacing: 7px;
}
QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border: 2px solid #879ab3;
    border-radius: 4px;
    background: #0e1726;
}
QCheckBox::indicator:hover, QCheckBox::indicator:focus {
    border-color: #e8eff8;
}
QCheckBox::indicator:checked {
    background: #5eead4;
    border-color: #5eead4;
    image: url("$CHECK_MARK");
}
QCheckBox::indicator:checked:hover, QCheckBox::indicator:checked:focus {
    border-color: #ffffff;
}
QCheckBox::indicator:disabled {
    background: #182638;
    border-color: #5a6e89;
}
QCheckBox::indicator:checked:disabled {
    background: #739894;
    border-color: #739894;
}
QTableView {
    background: #121e2f;
    alternate-background-color: #19273b;
    border: 1px solid #2b3b52;
    border-radius: 7px;
    selection-background-color: #225c76;
    selection-color: #ffffff;
}
QHeaderView::section {
    background: #20324a;
    color: #d0e0f4;
    border: none;
    border-right: 1px solid #334761;
    padding: 7px;
    font-weight: 600;
}
QStatusBar {
    background: #162235;
    color: #aebfd4;
}
QStatusBar::item {
    border: 0;
}
""".replace("$CHECK_MARK", CHECK_MARK)
