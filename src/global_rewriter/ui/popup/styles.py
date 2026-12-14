"""Popup colors, text styles and Qt stylesheet."""

WINDOW_BORDER_RGB = (55, 57, 62)
OUTPUT_FONT_STACK = "'Segoe UI', 'Microsoft YaHei UI', sans-serif"

POPUP_DARK_STYLESHEET = """
QWidget#PopupRoot {
    background-color: #212224;
    border: 1px solid #37393E;
    border-radius: 10px;
}
QWidget {
    color: #ECEEF0;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QToolTip {
    background-color: #2B2D31;
    color: #E2E4E8;
    border: 1px solid #454850;
    border-radius: 5px;
    padding: 4px 8px;
    font-size: 12px;
}
QFrame#TabContainer {
    background-color: #212224;
    border: 1px solid #3E4046;
    border-radius: 8px;
}
QPushButton#SegTabBtn {
    background-color: transparent;
    color: #D9DCE1;
    border: none;
    border-radius: 6px;
    padding: 6px 13px;
    font-size: 13px;
    font-weight: 500;
}
QPushButton#SegTabBtn:hover {
    background-color: #2D2F34;
    color: #FFFFFF;
}
QPushButton#SegTabBtn[active="true"] {
    background-color: #1262D6;
    color: #FFFFFF;
    font-weight: 600;
}
QPushButton#HeaderIconBtn {
    background-color: transparent;
    border: none;
    border-radius: 6px;
    min-width: 30px;
    max-width: 30px;
    min-height: 30px;
    max-height: 30px;
}
QPushButton#HeaderIconBtn:hover {
    background-color: #2E3035;
}
QComboBox {
    background-color: #242528;
    color: #F2F3F5;
    border: 1px solid #404248;
    border-radius: 7px;
    padding: 5px 4px 5px 10px;
    min-height: 24px;
    font-size: 13px;
    font-weight: 500;
}
QComboBox:hover {
    background-color: #2B2D31;
    border-color: #54575F;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox::down-arrow {
    image: none;
    border: none;
}
QComboBox QAbstractItemView {
    background-color: #25262A;
    color: #ECEEF0;
    border: 1px solid #42444B;
    border-radius: 6px;
    padding: 3px;
    selection-background-color: #1262D6;
    selection-color: #FFFFFF;
    outline: none;
}
QLabel#DirectionHint {
    color: #8E929A;
    font-size: 12px;
    padding-left: 2px;
}
QPushButton#MiniPillBtn {
    background-color: #26272B;
    color: #CFD3DA;
    border: 1px solid #3A3C42;
    border-radius: 6px;
    padding: 4px 7px;
    font-size: 12px;
}
QPushButton#MiniPillBtn:hover {
    background-color: #32343A;
    color: #FFFFFF;
    border-color: #4D5058;
}
QPushButton#MiniPillBtn:checked {
    background-color: #1262D6;
    color: #FFFFFF;
    border-color: #2575EA;
}
QPushButton#StarBtn {
    background-color: #26272B;
    border: 1px solid #3A3C42;
    border-radius: 6px;
    min-width: 28px;
    max-width: 28px;
    min-height: 26px;
    max-height: 26px;
}
QPushButton#StarBtn:hover {
    background-color: #32343A;
    border-color: #4D5058;
}
QLineEdit#CustomInstructionInput {
    background-color: #242528;
    color: #ECEEF0;
    border: 1px solid #3A3C42;
    border-radius: 7px;
    padding: 5px 10px;
    font-size: 12.5px;
}
QLineEdit#CustomInstructionInput:focus {
    border-color: #1262D6;
}
QTextEdit#OutputView {
    background-color: #26272A;
    color: #F4F5F7;
    border: 1px solid #3E4046;
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 15px;
    selection-background-color: #1262D6;
    selection-color: #FFFFFF;
}
QTextEdit#OutputView:focus {
    border-color: #53565E;
}
QScrollBar:vertical {
    background: transparent;
    width: 6px;
    margin: 4px 1px;
}
QScrollBar::handle:vertical {
    background: #44474E;
    border-radius: 3px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #5B5E67;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
    background: none;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none;
}
QFrame#ErrorBanner {
    background-color: #332022;
    border: 1px solid #6E3036;
    border-radius: 7px;
}
QLabel#ErrorText {
    color: #F4B0B6;
    font-size: 12px;
}
QPushButton#InlineActionBtn {
    background-color: #6E3036;
    color: #FDE8EA;
    border: none;
    border-radius: 5px;
    padding: 4px 9px;
    font-size: 12px;
}
QPushButton#InlineActionBtn:hover {
    background-color: #863B42;
}
QPushButton#FooterBtn {
    background-color: #2B2C30;
    color: #E2E4E8;
    border: 1px solid #3A3C42;
    border-radius: 7px;
    padding: 6px 12px;
    font-size: 12.5px;
}
QPushButton#FooterBtn:hover {
    background-color: #34363B;
    color: #FFFFFF;
    border-color: #4D5058;
}
QPushButton#FooterBtn:pressed {
    background-color: #242529;
}
QPushButton#FooterBtn:disabled {
    background-color: #252629;
    color: #65686F;
    border-color: #313338;
}
QPushButton#ReplaceBtn {
    background-color: #2D2F34;
    color: #EAECEF;
    border: 1px solid #42454C;
    border-radius: 7px;
    padding: 6px 14px;
    font-size: 12.5px;
    font-weight: 500;
}
QPushButton#ReplaceBtn:hover {
    background-color: #1262D6;
    color: #FFFFFF;
    border-color: #2575EA;
}
QPushButton#ReplaceBtn:pressed {
    background-color: #0E50B0;
}
QPushButton#ReplaceBtn:disabled {
    background-color: #252629;
    color: #62656C;
    border-color: #313338;
}
QLabel#StatusHint {
    color: #7E828A;
    font-size: 11.5px;
}
"""
