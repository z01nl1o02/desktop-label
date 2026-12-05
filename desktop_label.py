#!/home/dev/.local/share/desktop_label/venv/bin/python
# -*- coding: utf-8 -*-
"""
桌面标签 (Desktop Label) — PyQt5 版
常驻桌面顶层的无边框便签纸：置顶显示、鼠标拖动、文字输入与复制粘贴、
滚动条浏览全部内容、自动保存、透明度与背景色可调。

运行环境: uv 部署的独立 CPython + PyQt5（不依赖系统 python）
配置文件: ~/.config/desktop_label/note.json
"""

import json
import os
import re
import signal
import sys

from PyQt5.QtCore import Qt, QTimer, QEvent, QRect
from PyQt5.QtGui import QFont, QKeySequence, QTextOption
from PyQt5.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QTextEdit, QFrame,
    QSizeGrip, QMenu, QAction,
)

APP_NAME = "桌面标签"
CONF_DIR = os.path.expanduser("~/.config/desktop_label")
CONF_FILE = os.path.join(CONF_DIR, "note.json")
LOCK_FILE = os.path.join(CONF_DIR, "lock")

DEFAULTS = {
    "geometry": "300x360+120+120",
    "alpha": 1.0,
    "bg": "#FFF59D",
    "topmost": True,
    "content": "",
    "font_family": "Noto Sans CJK SC",
    "font_size": 12,
}

PALETTE = [
    ("#FFF59D", "鹅黄"),
    ("#FFCDD2", "粉红"),
    ("#C8E6C9", "嫩绿"),
    ("#B3E5FC", "天蓝"),
    ("#E1BEE7", "淡紫"),
    ("#FFFFFF", "纯白"),
]
ALPHAS = [1.0, 0.95, 0.9, 0.8, 0.7, 0.6]
FONT_SIZES = [10, 11, 12, 14, 16, 18]
FG = "#3A3A3A"


def _shade(hex_color, factor):
    """将 #RRGGBB 颜色按 factor 变暗，用于派生标题栏/选中色。"""
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    f = lambda v: max(0, min(255, int(v * factor)))
    return "#{:02X}{:02X}{:02X}".format(f(r), f(g), f(b))


class SingleInstance:
    """基于 flock 的单实例保护。"""
    def __init__(self):
        import fcntl
        self._fh = open(LOCK_FILE, "w")
        try:
            fcntl.flock(self._fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._fh.write(str(os.getpid()))
            self._fh.flush()
        except OSError:
            self._fh.close()
            self._fh = None

    @property
    def ok(self):
        return self._fh is not None


class StickyNote(QWidget):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self._bg = cfg["bg"]
        self._alpha = float(cfg["alpha"])
        self._topmost = bool(cfg["topmost"])
        self._font_family = cfg["font_family"]
        self._font_size = int(cfg["font_size"])
        self._save_job = None
        self._drag_off = None

        # 自动保存：输入防抖 1.2s，移动/缩放防抖 0.8s，失活即存
        # （必须先于 UI 创建：恢复内容时会触发 textChanged）
        self._save_debounce = QTimer(self, singleShot=True, interval=1200)
        self._save_debounce.timeout.connect(self.save)
        self._move_debounce = QTimer(self, singleShot=True, interval=800)
        self._move_debounce.timeout.connect(self.save)

        self.setObjectName("root")
        self.setWindowTitle(APP_NAME)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window
                            | (Qt.WindowStaysOnTopHint if self._topmost else 0))
        self.setMinimumSize(200, 160)
        self._apply_alpha()

        self._build_ui()
        self._build_menu()
        self._recolor()
        self._restore()

        # 让 Python 信号处理器得以执行（Qt 事件循环空转唤醒）
        self._heartbeat = QTimer(self, interval=1500)
        self._heartbeat.timeout.connect(lambda: None)
        self._heartbeat.start()
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda s, f: self._request_quit())

    # ------------------------------------------------------------ UI
    def _build_ui(self):
        from PyQt5.QtWidgets import QVBoxLayout, QHBoxLayout
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)

        # ---- 顶部窄条：拖动区 + 置顶/关闭按钮 ----
        self.header = QFrame(self, objectName="header")
        self.header.setFixedHeight(24)
        h = QHBoxLayout(self.header)
        h.setContentsMargins(4, 0, 4, 0)
        h.setSpacing(2)

        self.pin_btn = QPushButton("▲", self.header, flat=True)
        self.pin_btn.setFixedSize(24, 20)
        self.pin_btn.setCursor(Qt.PointingHandCursor)
        self.pin_btn.setToolTip("置顶开/关")
        self.pin_btn.clicked.connect(self._toggle_topmost)

        self.title_lbl = QLabel(APP_NAME, self.header, objectName="title")
        self.title_lbl.setCursor(Qt.OpenHandCursor)

        self.close_btn = QPushButton("\u00d7", self.header, flat=True,
                                     objectName="close")
        self.close_btn.setFixedSize(24, 20)
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.clicked.connect(self.close)

        h.addWidget(self.pin_btn)
        h.addWidget(self.title_lbl, 1)
        h.addWidget(self.close_btn)
        box.addWidget(self.header)

        # ---- 编辑区（自带按需出现的滚动条）----
        self.text = QTextEdit(self, objectName="editor")
        self.text.setFrameShape(QFrame.NoFrame)
        self.text.setWordWrapMode(QTextOption.WrapAnywhere)
        self.text.setAcceptRichText(False)
        self.text.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.text.textChanged.connect(self._on_text_changed)
        self.text.installEventFilter(self)          # Alt+拖动
        box.addWidget(self.text, 1)

        # ---- 右下角缩放把手（Qt 原生支持无边框缩放）----
        self.grip = QSizeGrip(self)
        self.grip.setFixedSize(16, 16)

        # ---- 顶条拖动 ----
        for w in (self.header, self.title_lbl):
            w.setCursor(Qt.OpenHandCursor)
            w.mousePressEvent = self._header_press
            w.mouseMoveEvent = self._header_move
            w.mouseReleaseEvent = lambda e: self.unsetCursor()

        self.text.setContextMenuPolicy(Qt.CustomContextMenu)
        self.text.customContextMenuRequested.connect(self._popup_menu)

    # ------------------------------------------------------------ 菜单
    def _build_menu(self):
        self.menu = QMenu(self)
        menu = self.menu
        t = self.text

        m_edit = menu.addMenu("编辑")
        for label, slot, seq in (("剪切", t.cut, "Ctrl+X"),
                                 ("复制", t.copy, "Ctrl+C"),
                                 ("粘贴", t.paste, "Ctrl+V"),
                                 ("全选", t.selectAll, "Ctrl+A")):
            a = QAction(label, menu)
            a.triggered.connect(self._focus_and(slot))
            a.setShortcut(QKeySequence(seq))
            m_edit.addAction(a)
        m_edit.addSeparator()
        a_clear = QAction("清空内容", menu)
        a_clear.triggered.connect(self._clear)
        m_edit.addAction(a_clear)

        m_bg = menu.addMenu("背景颜色")
        for color, name in PALETTE:
            m_bg.addAction(name, lambda c=color: self._set_bg(c))
        m_bg.addSeparator()
        m_bg.addAction("自定义颜色...", self._pick_custom_bg)

        m_alpha = menu.addMenu("透明度")
        for a in ALPHAS:
            m_alpha.addAction("{}%".format(int(a * 100)),
                              lambda v=a: self._set_alpha(v))

        m_font = menu.addMenu("字号")
        for s in FONT_SIZES:
            m_font.addAction("{} 号".format(s),
                             lambda v=s: self._set_font_size(v))

        menu.addSeparator()
        menu.addAction("置顶：开/关", self._toggle_topmost)
        menu.addAction("保存并退出  Ctrl+Q", self.close)

    def _popup_menu(self, pos):
        self.text.setFocus()
        self.menu.exec_(self.text.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------ 行为
    def _focus_and(self, slot):
        def run():
            self.text.setFocus()
            slot()
        return run

    def _clear(self):
        if self.text.toPlainText().strip():
            from PyQt5.QtWidgets import QMessageBox
            if QMessageBox.question(
                    self, APP_NAME, "确定清空便签上的全部内容？") == QMessageBox.Yes:
                self.text.setPlainText("")

    def _pick_custom_bg(self):
        from PyQt5.QtWidgets import QColorDialog
        c = QColorDialog.getColor(_shade(self._bg, 1.0), self, "选择背景颜色")
        if c.isValid():
            self._set_bg(c.name())

    def _set_bg(self, color):
        self._bg = color
        self._recolor()
        self._debounce_save()

    def _set_alpha(self, v):
        self._alpha = v
        self._apply_alpha()
        self._debounce_save()

    def _apply_alpha(self):
        self.setWindowOpacity(self._alpha)

    def _set_font_size(self, n):
        self._font_size = n
        self._apply_font()
        self._debounce_save()

    def _apply_font(self):
        self.text.setFont(QFont(self._font_family, self._font_size))
        self.title_lbl.setFont(QFont(self._font_family, 9))

    def _toggle_topmost(self):
        self._topmost = not self._topmost
        self.setWindowFlag(Qt.WindowStaysOnTopHint, self._topmost)
        self.show()                      # 改 flag 需重新映射窗口
        self._apply_alpha()
        self._update_pin()
        self._debounce_save()

    def _update_pin(self):
        # ▲=置顶中(橙色) △=非置顶(灰色)；避免使用 emoji（无 emoji 字体时为豆腐块）
        self.pin_btn.setText("▲" if self._topmost else "△")
        self.pin_btn.setStyleSheet(
            "QPushButton{border:none;background:transparent;font-size:12px;"
            "color:%s;}" % ("#E67E22" if self._topmost else "#9E9E9E"))

    def _recolor(self):
        darker = _shade(self._bg, 0.80)
        hbg = _shade(self._bg, 0.88)
        self.setStyleSheet(
            "QWidget#root{{background:{};}}".format(self._bg))
        self.header.setStyleSheet(
            "QFrame#header{{background:{};}}".format(hbg))
        self.title_lbl.setStyleSheet(
            "color:{};background:transparent;".format(_shade(self._bg, 0.45)))
        self.close_btn.setStyleSheet(
            "QPushButton{border:none;background:transparent;color:%s;"
            "font-size:14px;font-weight:bold;}" % FG)
        self._update_pin()
        self.text.setStyleSheet(
            "QTextEdit{{background:{};color:{};border:none;"
            "selection-background-color:{};selection-color:{};"
            "padding:8px 10px;}}".format(self._bg, FG, darker, FG))

    # ------------------------------------------------------------ 拖动/缩放
    def _header_press(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_off = (event.globalPos() - self.frameGeometry().topLeft())
            QApplication.setOverrideCursor(Qt.ClosedHandCursor)

    def _header_move(self, event):
        if self._drag_off and event.buttons() & Qt.LeftButton:
            self.move(event.globalPos() - self._drag_off)
            self._move_debounce.start()

    def eventFilter(self, obj, ev):
        # Alt+左键 在纸面任意处拖动
        if obj is self.text:
            if (ev.type() == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton
                    and ev.modifiers() & Qt.AltModifier):
                self._drag_off = ev.globalPos() - self.frameGeometry().topLeft()
                return True
            if (ev.type() == QEvent.MouseMove and self._drag_off
                    and ev.buttons() & Qt.LeftButton
                    and ev.modifiers() & Qt.AltModifier):
                self.move(ev.globalPos() - self._drag_off)
                self._move_debounce.start()
                return True
        return super().eventFilter(obj, ev)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.grip.move(self.width() - 16, self.height() - 16)
        self._move_debounce.start()

    def moveEvent(self, ev):
        super().moveEvent(ev)
        self._move_debounce.start()

    # ------------------------------------------------------------ 保存
    def _on_text_changed(self):
        self._save_debounce.start()

    def changeEvent(self, ev):
        super().changeEvent(ev)
        if ev.type() == QEvent.WindowDeactivate:
            self._save_debounce.start()      # 失活即存（防抖合并）

    def _debounce_save(self):
        self._save_debounce.start()

    def save(self):
        g = self.frameGeometry()
        self.cfg.update({
            "geometry": "{}x{}+{}+{}".format(g.width(), g.height(), g.x(), g.y()),
            "alpha": self._alpha,
            "bg": self._bg,
            "topmost": self._topmost,
            "content": self.text.toPlainText(),
            "font_family": self._font_family,
            "font_size": self._font_size,
        })
        try:
            os.makedirs(CONF_DIR, exist_ok=True)
            tmp = CONF_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=1)
            os.replace(tmp, CONF_FILE)
        except OSError:
            pass

    def _restore(self):
        if self.cfg["content"]:
            self.text.setPlainText(self.cfg["content"])
        self.text.moveCursor(self.text.textCursor().End)
        m = re.match(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", self.cfg["geometry"])
        if m:
            w, h, x, y = map(int, m.groups())
            self.setGeometry(QRect(x, y, w, h))
        self._apply_font()
        self.text.setFocus()

    # ------------------------------------------------------------ 生命周期
    def _request_quit(self):
        QTimer.singleShot(0, self.close)

    def closeEvent(self, ev):
        if self._save_debounce.isActive():
            self._save_debounce.stop()
        self.save()
        super().closeEvent(ev)
        ev.accept()


def main():
    reset = "--reset" in sys.argv
    os.makedirs(CONF_DIR, exist_ok=True)

    lock = SingleInstance()
    if not lock.ok:
        from PyQt5.QtWidgets import QMessageBox
        app = QApplication([])
        QMessageBox.information(None, APP_NAME, "桌面标签已经在运行中。")
        return

    cfg = dict(DEFAULTS)
    if not reset and os.path.exists(CONF_FILE):
        try:
            with open(CONF_FILE, encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName("DesktopLabel")
    app.setApplicationDisplayName("")
    app.setQuitOnLastWindowClosed(True)
    note = StickyNote(cfg)
    note.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
