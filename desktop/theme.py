"""Hallmark. Native study workbench with a warm paper palette and calm status hierarchy."""
TOKENS={
    'paper':'#F6F1EB', 'surface':'#FFFCF9', 'rail':'#FAF6F1', 'ink':'#281E1B',
    'muted':'#716155', 'line':'#E8DAD0', 'accent':'#A6402F', 'accentHover':'#893121',
    'hover':'#F6EBE4', 'selected':'#F5E1D8', 'white':'#FFFAF6',
    'nav':'#FFFBF6', 'navText':'#614F46', 'navSelected':'#F4E3DA',
    'mint':'#245E4B', 'mintPaper':'#E8F1E9', 'warning':'#774519', 'warningPaper':'#F7E9CF',
    'focus':'#34221D', 'focusEnd':'#492E25', 'focusText':'#FFF5EC', 'focusMuted':'#DCC7BB',
    'focusTag':'#5C3B31', 'focusTrack':'#684638', 'focusProgress':'#F0AA88',
    'font':'Microsoft YaHei UI', 'display':'Noto Serif SC', 'mono':'Consolas',
}

STYLE='''
QWidget {background:@paper;color:@ink;font-family:"@font";font-size:13px;}
QLabel {background:transparent;}
QLabel#title {font-family:"@display";font-weight:700;font-size:32px;color:@ink;padding-bottom:2px;}
QLabel#brand {font-weight:700;font-size:22px;color:@ink;}
QLabel#sub,QLabel#muted {color:@muted;}
QLabel#banner {padding:8px 12px;background:@surface;border:1px solid @line;border-radius:10px;color:@muted;}
QLabel#step {background:@rail;border:1px solid @line;border-radius:8px;padding:10px;color:@muted;font-weight:600;}
QWidget#rail {background:@nav;border-right:1px solid @line;}
QLabel#monogram {background:@accent;color:@white;font-size:22px;font-weight:700;border-radius:11px;min-width:46px;max-width:46px;min-height:46px;max-height:46px;}
QLabel#railMuted,QLabel#railCaption {color:@navText;padding:3px 0;font-size:12px;}
QLabel#railCaption {font-weight:600;padding:5px 9px;}
QListWidget#navigation {background:transparent;padding:0;border:0;}
QListWidget#navigation::item {color:@navText;padding:10px 10px;margin:2px 0;border-radius:8px;}
QListWidget#navigation::item:selected {background:@navSelected;color:@accent;border-left:3px solid @accent;font-weight:700;}
QListWidget#navigation::item:hover {background:@hover;}
QListWidget {background:@rail;border:1px solid @line;border-radius:8px;padding:5px;}
QListWidget::item {padding:12px 10px;margin:1px 0;border-radius:5px;color:@ink;}
QListWidget::item:selected {background:@selected;color:@accent;font-weight:600;}
QListWidget::item:hover {background:@hover;}
QPushButton {background:@surface;border:1px solid @line;border-radius:8px;padding:6px 13px;min-height:23px;font-weight:500;}
QPushButton#primary {background:@accent;color:@white;border:1px solid @accent;font-weight:650;}
QPushButton#primary:hover {background:@accentHover;color:@white;border-color:@accentHover;}
QPushButton:hover {background:@hover;color:@ink;border-color:@line;}
QPushButton:focus {border:2px solid @accent;}
QPushButton:pressed {background:@selected;}
QPushButton:disabled,QPushButton#primary:disabled {color:@muted;background:@rail;border-color:@line;}
QLineEdit,QPlainTextEdit,QComboBox,QSpinBox {background:@surface;border:1px solid @line;border-radius:8px;padding:7px 9px;selection-background-color:@selected;selection-color:@ink;}
QLineEdit:focus,QPlainTextEdit:focus,QComboBox:focus,QSpinBox:focus {border:2px solid @accent;}
QComboBox QAbstractItemView {background:@surface;selection-background-color:@selected;selection-color:@ink;}
QGroupBox {background:@surface;border:1px solid @line;border-radius:12px;margin-top:19px;padding:20px 14px 14px;}
QGroupBox::title {subcontrol-origin:margin;left:13px;padding:0 6px;font-weight:650;}
QHeaderView::section {background:@rail;color:@muted;padding:9px 11px;border:0;border-bottom:1px solid @line;font-weight:600;}
QTableWidget {background:@surface;alternate-background-color:@rail;border:1px solid @line;gridline-color:@line;border-radius:10px;}
QTableWidget::item {padding:8px;} QTableWidget::item:selected {background:@selected;color:@ink;}
QCheckBox {padding:6px;}
QStackedWidget,QScrollArea {border:0;background:transparent;}
QDialogButtonBox {padding-top:12px;}
QListWidget#courses {background:@surface;border:1px solid @line;border-radius:10px;}
QListWidget#courses::item {padding:12px;color:@ink;border-bottom:1px solid @line;}
QProgressBar {background:@rail;border:1px solid @line;border-radius:7px;min-height:27px;text-align:center;color:@ink;}
QProgressBar::chunk {background:@selected;border-radius:6px;}
QLabel#display {font-family:"@display";font-size:25px;font-weight:700;}
QLabel#eyebrow,QLabel#small {color:@muted;font-size:12px;}
QFrame#metric {background:@surface;border-bottom:1px solid @line;border-right:1px solid @line;}
QLabel#metricValue {font-family:"@mono";font-size:28px;font-weight:700;color:@ink;}
QFrame#focusPanel {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 @focus,stop:1 @focusEnd);border:0;border-radius:14px;min-height:160px;}
QWidget#focusMedia {background:transparent;}
QFrame#servicePanel {background:@surface;border:1px solid @line;border-radius:14px;}
QLabel#focusTitle {font-family:"@display";font-size:27px;font-weight:700;color:@focusText;}
QLabel#focusEyebrow,QLabel#focusHint {color:@focusMuted;}
QLabel#focusEyebrow {font-size:12px;}
QLabel#focusAccount {color:@focusText;background:@focusTag;border-radius:7px;padding:5px 9px;font-family:"@mono";}
QLabel#sectionTitle {font-weight:720;font-size:17px;color:@ink;}
QLabel#mediaTime {font-family:"@mono";font-size:20px;font-weight:600;color:@focusText;}
QLabel#serviceState {color:@mint;font-weight:650;}
QLabel#serviceState[tone="warning"] {color:@warning;}
QLabel#chip {color:@mint;background:@mintPaper;border-radius:7px;padding:5px 8px;font-size:12px;}
QLabel#chip[tone="warning"] {color:@warning;background:@warningPaper;}
QLabel#chip[tone="neutral"] {color:@muted;background:@rail;}
QFrame#verificationBar {background:@surface;border:1px solid @line;border-radius:10px;}
QFrame#accountRoster {background:@surface;border:1px solid @line;border-radius:11px;}
QFrame#accountStrip {background:transparent;border:0;border-bottom:1px solid @line;}
QLabel#accountBadge {background:@navSelected;color:@accent;font-family:"@mono";font-size:15px;font-weight:600;border-radius:7px;}
QPushButton#verifyAction {color:@accent;background:@navSelected;border:1px solid @navSelected;padding:4px 11px;font-weight:650;}
QPushButton#verifyAction:hover {background:@selected;border-color:@accent;}
QPushButton#focusAction {background:@focusText;color:@ink;border:1px solid @focusText;padding:6px 13px;font-weight:650;}
QPushButton#focusAction:hover {background:@focusProgress;border-color:@focusProgress;}
QPushButton#focusAction:focus {border:2px solid @focusProgress;}
QPushButton#textAction {background:transparent;border:0;padding:0;min-height:24px;text-align:left;font-weight:600;color:@ink;}
QPushButton#textAction:hover {color:@accent;}
QPushButton#textAction:focus {border:1px solid @accent;}
QProgressBar#videoMeter {background:@focusTrack;min-height:6px;max-height:6px;border:0;border-radius:3px;}
QProgressBar#videoMeter::chunk {background:@focusProgress;border-radius:3px;}
QLabel#activeModel {background:@selected;border-left:3px solid @accent;padding:12px;color:@ink;font-weight:600;}
QLabel#footer {color:@muted;font-size:11px;border-top:1px solid @line;padding-top:9px;}
QScrollBar:vertical {width:10px;background:@paper;margin:0;}
QScrollBar::handle:vertical {background:@line;border-radius:5px;min-height:28px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent;}
'''
for name in sorted(TOKENS,key=len,reverse=True):
    STYLE=STYLE.replace('@'+name,TOKENS[name])
