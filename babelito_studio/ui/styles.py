"""Tema visual 2027 Liquid Glass Obsidian para Babelito Studio."""

DARK_QSS = """
QMainWindow, QDialog, QWidget {
    background-color: #0B0D12;
    color: #EDF1F7;
    font-family: -apple-system, "SF Pro Display", "SF Pro Text", "Helvetica Neue", "Segoe UI Variable", "Segoe UI", Arial, sans-serif;
    font-size: 13px;
}

#Sidebar {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #111520,
        stop: 1 #0D1018
    );
    border-right: 1px solid rgba(255, 255, 255, 0.08);
}

#AppTitle {
    font-size: 21px;
    font-weight: 800;
    color: #FFFFFF;
    letter-spacing: -0.3px;
    background: transparent;
}

#AppSubtitle {
    font-size: 11px;
    color: #8F9AB2;
    background: transparent;
}

#EnginePill {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 rgba(91, 140, 255, 0.22),
        stop: 1 rgba(46, 216, 232, 0.18)
    );
    border: 1px solid rgba(91, 140, 255, 0.40);
    border-radius: 10px;
    color: #8FC8FF;
    padding: 3px 10px;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.4px;
}

#SectionLabel {
    font-size: 10px;
    font-weight: 700;
    color: #7D88A3;
    text-transform: uppercase;
    letter-spacing: 1.0px;
    background: transparent;
}

#Card {
    background-color: rgba(255, 255, 255, 0.045);
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 14px;
}

#DropZone {
    background: qradialgradient(
        cx: 0.5, cy: 0.42, radius: 0.85,
        stop: 0 rgba(91, 140, 255, 0.11),
        stop: 0.55 rgba(20, 25, 38, 0.85),
        stop: 1 rgba(12, 15, 22, 0.96)
    );
    border: 1.5px dashed rgba(123, 156, 255, 0.35);
    border-radius: 22px;
}

#DropZone[dragOver="true"] {
    background: qradialgradient(
        cx: 0.5, cy: 0.45, radius: 0.85,
        stop: 0 rgba(46, 216, 232, 0.22),
        stop: 1 rgba(25, 38, 66, 0.95)
    );
    border: 2px solid #2ED8E8;
}

#DropTitle {
    font-size: 24px;
    font-weight: 800;
    color: #FFFFFF;
    letter-spacing: -0.4px;
    background: transparent;
}

#DropHint {
    font-size: 13px;
    color: #9AA6C1;
    background: transparent;
}

#FormatChip {
    background-color: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 8px;
    padding: 3px 9px;
    font-size: 10px;
    font-weight: 700;
    color: #B7C2D8;
    letter-spacing: 0.5px;
}

QComboBox {
    background-color: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 10px;
    padding: 8px 12px;
    color: #F2F5FB;
    font-weight: 500;
}

QComboBox:hover {
    border-color: rgba(91, 140, 255, 0.65);
    background-color: rgba(255, 255, 255, 0.09);
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #151A26;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 10px;
    selection-background-color: #4A7BF7;
    color: #FFFFFF;
    padding: 4px;
}

QCheckBox {
    spacing: 9px;
    color: #D2DAEA;
    font-size: 12px;
    background: transparent;
}

QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 5px;
    border: 1px solid rgba(255, 255, 255, 0.22);
    background-color: rgba(255, 255, 255, 0.05);
}

QCheckBox::indicator:checked {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 #5B8CFF,
        stop: 1 #2ED8E8
    );
    border-color: #70D6FF;
}

QPushButton {
    background-color: rgba(255, 255, 255, 0.065);
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 10px;
    padding: 8px 14px;
    color: #EDF1F7;
    font-weight: 600;
    font-size: 12px;
}

QPushButton:hover {
    background-color: rgba(255, 255, 255, 0.12);
    border-color: rgba(255, 255, 255, 0.22);
}

QPushButton:pressed {
    background-color: rgba(255, 255, 255, 0.04);
}

QPushButton:disabled {
    color: #566076;
    background-color: rgba(255, 255, 255, 0.025);
    border-color: rgba(255, 255, 255, 0.05);
}

#PrimaryButton {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 #4D7CFE,
        stop: 0.55 #6F5EFF,
        stop: 1 #2AC9DE
    );
    border: 1px solid rgba(255, 255, 255, 0.22);
    color: #FFFFFF;
    font-weight: 700;
    font-size: 13px;
    padding: 10px 18px;
    border-radius: 12px;
}

#PrimaryButton:hover {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 #5F8CFF,
        stop: 0.55 #8170FF,
        stop: 1 #3ED8EC
    );
    border: 1px solid rgba(255, 255, 255, 0.35);
}

#PrimaryButton:disabled {
    background: rgba(77, 124, 254, 0.18);
    border-color: rgba(77, 124, 254, 0.25);
    color: rgba(255, 255, 255, 0.42);
}

#DangerButton {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 #D94862,
        stop: 1 #B83350
    );
    border: 1px solid rgba(255, 130, 150, 0.35);
    color: #FFFFFF;
    font-weight: 700;
    padding: 10px 16px;
    border-radius: 12px;
}

#DangerButton:hover {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 #EE5873,
        stop: 1 #CC3D5C
    );
}

QLineEdit {
    background-color: rgba(255, 255, 255, 0.055);
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 11px;
    padding: 9px 14px;
    color: #F4F7FC;
    font-size: 13px;
}

QLineEdit:focus {
    border: 1px solid #5B8CFF;
    background-color: rgba(91, 140, 255, 0.08);
}

QProgressBar {
    background-color: rgba(255, 255, 255, 0.08);
    border: none;
    border-radius: 5px;
    height: 8px;
    text-align: center;
    color: transparent;
}

QProgressBar::chunk {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 #4D7CFE,
        stop: 0.6 #7B61FF,
        stop: 1 #2ED8E8
    );
    border-radius: 5px;
}

QTableWidget {
    background-color: rgba(255, 255, 255, 0.025);
    alternate-background-color: rgba(255, 255, 255, 0.018);
    border: 1px solid rgba(255, 255, 255, 0.085);
    border-radius: 14px;
    gridline-color: rgba(255, 255, 255, 0.05);
    selection-background-color: rgba(91, 140, 255, 0.25);
    selection-color: #FFFFFF;
}

QTableWidget::item {
    padding: 9px 12px;
}

QHeaderView::section {
    background-color: #131826;
    color: #8E9BB5;
    font-weight: 700;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.6px;
    padding: 10px 12px;
    border: none;
    border-bottom: 1px solid rgba(255, 255, 255, 0.09);
}

QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 4px 2px 4px 0px;
}

QScrollBar::handle:vertical {
    background: rgba(255, 255, 255, 0.16);
    min-height: 32px;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover {
    background: rgba(91, 140, 255, 0.55);
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

#BadgeLabel {
    background-color: rgba(91, 140, 255, 0.16);
    border: 1px solid rgba(91, 140, 255, 0.30);
    color: #9CC0FF;
    border-radius: 9px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 700;
}

#StatusLabel {
    color: #9BA7C0;
    font-size: 12px;
    background: transparent;
}
"""
