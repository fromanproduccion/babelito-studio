"""Tema visual oscuro estilo MacWhisper para Babelito Studio."""

DARK_QSS = """
QMainWindow, QWidget {
    background-color: #141518;
    color: #F2F3F5;
    font-family: -apple-system, "SF Pro Text", "Helvetica Neue", "Segoe UI", Arial, sans-serif;
    font-size: 13px;
}

#Sidebar {
    background-color: #1B1D22;
    border-right: 1px solid #2A2D35;
}

#AppTitle {
    font-size: 19px;
    font-weight: 700;
    color: #FFFFFF;
}

#AppSubtitle {
    font-size: 11px;
    color: #8E95A2;
}

#SectionLabel {
    font-size: 11px;
    font-weight: 600;
    color: #9AA1AE;
    text-transform: uppercase;
    letter-spacing: 0.6px;
}

#Card {
    background-color: #21242B;
    border: 1px solid #2E323C;
    border-radius: 10px;
}

#DropZone {
    background-color: #191B20;
    border: 2px dashed #3A404D;
    border-radius: 16px;
}

#DropZone[dragOver="true"] {
    background-color: #1C2738;
    border: 2px dashed #4DA3FF;
}

#DropTitle {
    font-size: 20px;
    font-weight: 700;
    color: #FFFFFF;
}

#DropHint {
    font-size: 13px;
    color: #8E95A2;
}

QComboBox {
    background-color: #262A33;
    border: 1px solid #353A46;
    border-radius: 8px;
    padding: 7px 10px;
    color: #F2F3F5;
}

QComboBox:hover {
    border-color: #4DA3FF;
}

QComboBox QAbstractItemView {
    background-color: #22252D;
    border: 1px solid #353A46;
    selection-background-color: #2E6FD9;
    color: #F2F3F5;
}

QCheckBox {
    spacing: 8px;
    color: #D7DBE2;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #4A5160;
    background-color: #262A33;
}

QCheckBox::indicator:checked {
    background-color: #2E6FD9;
    border-color: #4DA3FF;
}

QPushButton {
    background-color: #262A33;
    border: 1px solid #353A46;
    border-radius: 8px;
    padding: 8px 14px;
    color: #F2F3F5;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #2F3440;
    border-color: #4A5160;
}

QPushButton:disabled {
    color: #636A78;
    background-color: #1D1F25;
    border-color: #282B33;
}

#PrimaryButton {
    background-color: #2E6FD9;
    border: 1px solid #4DA3FF;
    color: #FFFFFF;
    font-weight: 700;
    font-size: 13px;
    padding: 10px 16px;
    border-radius: 9px;
}

#PrimaryButton:hover {
    background-color: #3A7CEE;
}

#PrimaryButton:disabled {
    background-color: #223552;
    border-color: #2D456B;
    color: #7D95BA;
}

#DangerButton {
    background-color: #8C2D2D;
    border: 1px solid #C24646;
    color: #FFFFFF;
    font-weight: 600;
    padding: 10px 16px;
    border-radius: 9px;
}

#DangerButton:hover {
    background-color: #A63636;
}

QLineEdit {
    background-color: #20232A;
    border: 1px solid #323742;
    border-radius: 8px;
    padding: 7px 11px;
    color: #F2F3F5;
}

QLineEdit:focus {
    border-color: #4DA3FF;
}

QProgressBar {
    background-color: #262A33;
    border: none;
    border-radius: 5px;
    height: 8px;
    text-align: center;
}

QProgressBar::chunk {
    background-color: #3A82F6;
    border-radius: 5px;
}

QTableWidget {
    background-color: #181A1F;
    border: 1px solid #2A2D35;
    border-radius: 10px;
    gridline-color: #252830;
    selection-background-color: #233856;
    selection-color: #FFFFFF;
}

QTableWidget::item {
    padding: 8px 10px;
}

QHeaderView::section {
    background-color: #1F2229;
    color: #9AA1AE;
    font-weight: 600;
    font-size: 11px;
    padding: 8px 10px;
    border: none;
    border-bottom: 1px solid #2E323C;
}

QScrollBar:vertical {
    background: #181A1F;
    width: 10px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #353A46;
    min-height: 28px;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover {
    background: #4A5160;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

#BadgeLabel {
    background-color: #223552;
    color: #7BB7FF;
    border-radius: 6px;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 600;
}

#StatusLabel {
    color: #A0A8B7;
    font-size: 12px;
}
"""
