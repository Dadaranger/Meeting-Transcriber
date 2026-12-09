"""Application-wide Qt style sheet."""

APP_STYLE = """
QWidget {
    background-color: #0b1120;
    color: #e8eef8;
    font-family: "Segoe UI";
    font-size: 14px;
}
QLabel {
    background-color: transparent;
}
QCheckBox {
    background-color: transparent;
}
QCheckBox::indicator {
    background-color: #0f192a;
    border: 2px solid #64748b;
    border-radius: 3px;
    height: 16px;
    width: 16px;
}
QCheckBox::indicator:hover {
    border-color: #5eead4;
}
QCheckBox::indicator:checked {
    background-color: #5eead4;
    border: 2px solid #5eead4;
}
QCheckBox::indicator:disabled {
    background-color: #131e31;
    border-color: #30415f;
}
QCheckBox::indicator:checked:disabled {
    background-color: #2d6f70;
    border-color: #2d6f70;
}
QFrame#sidebar {
    background-color: #101827;
    border-right: 1px solid #243148;
}
QFrame#hero, QFrame#featureCard, QFrame#diagnosticCard, QFrame#recordingCard,
QFrame#historyCard {
    background-color: #131e31;
    border: 1px solid #263550;
    border-radius: 14px;
}
QLabel#brandMark {
    background-color: #5eead4;
    color: #0b1120;
    border-radius: 10px;
    font-weight: 800;
    font-size: 16px;
}
QLabel#eyebrow {
    color: #5eead4;
    font-size: 12px;
    font-weight: 700;
}
QLabel#pageTitle {
    color: #f8fafc;
    font-size: 30px;
    font-weight: 700;
}
QLabel#sectionTitle {
    color: #f8fafc;
    font-size: 19px;
    font-weight: 650;
}
QLabel#diagnosticValue {
    color: #f8fafc;
    font-size: 14px;
    font-weight: 650;
}
QLabel#muted {
    color: #9aabc2;
}
QLabel#statusPill {
    background-color: #153c39;
    color: #8cf5e5;
    border: 1px solid #24665e;
    border-radius: 10px;
    padding: 5px 10px;
    font-size: 12px;
    font-weight: 650;
}
QLabel#captureWarning {
    color: #ffd27a;
    font-weight: 650;
}
QLabel#recordingPill {
    background-color: #4a1620;
    color: #ff9caa;
    border: 1px solid #913344;
    border-radius: 10px;
    padding: 6px 11px;
    font-size: 12px;
    font-weight: 750;
}
QPushButton {
    border: 1px solid #30415f;
    border-radius: 9px;
    padding: 10px 15px;
    text-align: left;
    background-color: #17243a;
}
QPushButton:hover {
    background-color: #1e304d;
    border-color: #47658f;
}
QPushButton:checked {
    background-color: #173c42;
    border-color: #3ba99b;
    color: #9af8e9;
}
QPushButton#primaryButton {
    background-color: #5eead4;
    color: #0b1120;
    border: none;
    font-weight: 750;
    text-align: center;
    padding: 12px 18px;
}
QPushButton#primaryButton:hover {
    background-color: #7cf3e0;
}
QPushButton#primaryButton:disabled {
    background-color: #263550;
    color: #718198;
}
QPushButton#dangerButton {
    background-color: #d83a52;
    color: #ffffff;
    border: none;
    font-weight: 750;
    text-align: center;
    padding: 12px 18px;
}
QPushButton#dangerButton:hover {
    background-color: #ec4c63;
}
QComboBox {
    background-color: #17243a;
    border: 1px solid #30415f;
    border-radius: 8px;
    padding: 9px 11px;
}
QCheckBox#consentCheckbox {
    color: #e8eef8;
    spacing: 10px;
    padding: 8px 0;
}
QProgressBar {
    background-color: #0f192a;
    border: 1px solid #30415f;
    border-radius: 6px;
    min-height: 13px;
}
QProgressBar::chunk {
    background-color: #5eead4;
    border-radius: 5px;
}
QListWidget {
    background-color: #0f192a;
    border: 1px solid #30415f;
    border-radius: 8px;
    padding: 5px;
}
QListWidget::item {
    border-bottom: 1px solid #263550;
    padding: 12px;
}
QListWidget::item:selected {
    background-color: #173c42;
    color: #9af8e9;
}
QPushButton:focus, QComboBox:focus, QLineEdit:focus, QPlainTextEdit:focus,
QListWidget:focus, QCheckBox:focus, QSpinBox:focus {
    border: 2px solid #facc15;
}
QStatusBar {
    background-color: #101827;
    color: #8fa0b8;
    border-top: 1px solid #243148;
}
QScrollArea#diagnosticsScrollArea, QScrollArea#pageScrollArea {
    background-color: #0b1120;
    border: none;
}
QWidget#diagnosticsScrollContent, QWidget#pageScrollContent {
    background-color: #0b1120;
}
QScrollBar:vertical {
    background-color: #0f192a;
    border: none;
    border-radius: 5px;
    margin: 0;
    width: 10px;
}
QScrollBar::handle:vertical {
    background-color: #30415f;
    border-radius: 5px;
    min-height: 32px;
}
QScrollBar::handle:vertical:hover {
    background-color: #47658f;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    background: transparent;
    border: none;
    height: 0;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
"""
