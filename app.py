import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFontDatabase,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from engine import ASSETS, COLORS, RAMPS, Source, render
from giphy import download
from output import save

GREEN = "#c1fc6b"


def button(title, action, name="", tip=""):
    b = QPushButton(title)
    b.setObjectName(name)
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    b.clicked.connect(action)
    return b


def label(text, name=""):
    l = QLabel(text)
    l.setObjectName(name)
    l.setTextFormat(Qt.PlainText)
    return l


def row(layout, *items):
    line = QHBoxLayout()
    line.setSpacing(9)
    layout.addLayout(line)
    for x in items:
        if x is None:
            line.addStretch()
        else:
            line.addWidget(x)
    return line


def panel(layout, pad=18):
    p = QFrame()
    p.setObjectName("panel")
    box = QVBoxLayout(p)
    box.setContentsMargins(pad, pad, pad, pad)
    box.setSpacing(12)
    layout.addWidget(p)
    return box


class Logo(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(184, 36)

    def paintEvent(self, event):
        p = QPainter(self)
        for i, letter in enumerate(
            [
                "0e11111f111111",
                "0f10100e01011e",
                "0f10101010100f",
                "1f04040404041f",
                "1f04040404041f",
                "0000001f000000",
                "1f04040404041f",
                "1f040404040404",
            ]
        ):
            for y, b in enumerate(bytes.fromhex(letter)):
                for x in range(5):
                    if b & (16 >> x):
                        p.fillRect(
                            i * 23 + x * 4,
                            4 + y * 4,
                            4,
                            3,
                            QColor(GREEN if i >= 5 else "#f7f7ff"),
                        )


class Stage(QWidget):
    frame = None

    def __init__(self):
        super().__init__()
        self.setMinimumSize(250, 160)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def paintEvent(self, e):
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#07080a"))
        p.setPen(QColor("#282934"))
        for x in range(10, w, 20):
            for y in range(10, h, 20):
                p.drawPoint(x, y)
        if self.frame:
            size = self.frame.size().scaled(w - 34, h - 34, Qt.KeepAspectRatio)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(
                QRect(QPoint((w - size.width()) // 2, (h - size.height()) // 2), size),
                self.frame,
            )
        p.setPen(QColor("#727480"))
        for x, dx in [(14, 12), (w - 14, -12)]:
            for y, dy in [(14, 12), (h - 14, -12)]:
                p.drawLine(x, y, x + dx, y)
                p.drawLine(x, y, x, y + dy)


def preview(src, t, settings, original):
    im = src.frame(t) if original else src.preview_sample(t, settings[0])
    if not original:
        im = render(im, t, settings, sampled=bool(src.grid))
    return QImage(
        im.tobytes(), im.width, im.height, im.width * 3, QImage.Format_RGB888
    ).copy()


def stamp(t):
    return f"{int(t) // 60:02}:{int(t) % 60:02}.{int(t * 10) % 10}"


class Studio(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ASCII-IT")
        self.setObjectName("root")
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAcceptDrops(True)
        self.pool = ThreadPoolExecutor(1)
        self.temp = tempfile.TemporaryDirectory()
        self.src = Source()
        self.job = self.pending = self.previous = None
        self.position = 0
        self.playing = True
        self.clock = time.monotonic()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 18, 24, 12)
        outer.setSpacing(16)
        self.head = QWidget()
        top = QHBoxLayout(self.head)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(10)
        for obj in [
            Logo(),
            None,
            button("+  Открыть", self.pick, tip="Ctrl+O  /  Перетащите файл в окно"),
            button("GIPHY ↗", self.giphy),
            button("↓  Экспорт", self.export, "primary", "Ctrl+S"),
            button(" — ", self.showMinimized, "flat", "Свернуть"),
            button(" □ ", self.full, "flat", "F11"),
            button(" × ", self.close, "flat", "Закрыть"),
        ]:
            top.addWidget(obj) if obj else top.addStretch()
        outer.addWidget(self.head)
        body = QHBoxLayout()
        body.setSpacing(16)
        outer.addLayout(body, 1)
        canvas = panel(body, 12)
        self.title = label("  ◈  Torus Knot   /   DEMO")
        self.compare = button("Оригинал", self.refresh, tip="Сравнить с исходником")
        self.compare.setCheckable(True)
        self.focus = button("[ + ]", self.zen, "flat", "Только изображение  /  F")
        self.info = label("", "muted")
        row(canvas, self.title, None, self.info, self.compare, self.focus)
        self.stage = Stage()
        canvas.addWidget(self.stage, 1)
        self.play = button(" II ", self.toggle, "primary", "Пробел")
        self.seek = QSlider(Qt.Horizontal)
        self.seek.setRange(0, 10000)
        self.seek.sliderMoved.connect(self.scrub)
        self.seek.sliderReleased.connect(lambda: self.scrub(self.seek.value()))
        self.timer_label = label("", "muted")
        self.rewind = button("|<", lambda: self.scrub(0), "flat")
        row(canvas, self.rewind, self.play, self.seek, self.timer_label)
        self.side = QFrame()
        self.side.setFixedWidth(310)
        self.side.setObjectName("panel")
        body.addWidget(self.side)
        side = QVBoxLayout(self.side)
        side.setContentsMargins(16, 14, 16, 16)
        row(side, label("Параметры"), None, button("Сброс", self.reset, "flat"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        wrap = QWidget()
        scroll.setWidget(wrap)
        side.addWidget(scroll)
        controls = QVBoxLayout(wrap)
        controls.setContentsMargins(4, 8, 6, 6)
        controls.setSpacing(11)
        controls.addWidget(label("01   /   СИМВОЛЫ", "section"))
        self.ramp = QComboBox()
        self.ramp.addItems(RAMPS + ["Свой набор…"])
        self.custom = QLineEdit(RAMPS[0])
        self.custom.setMaxLength(80)
        self.custom.hide()
        self.ramp.currentIndexChanged.connect(
            lambda i: self.custom.setVisible(i == len(RAMPS))
        )
        controls.addWidget(self.ramp)
        controls.addWidget(self.custom)
        self.sliders = []

        def slider(title, lo, hi):
            value = label("", "green")
            row(controls, label(title), None, value)
            bar = QSlider(Qt.Horizontal)
            bar.setRange(lo, hi)
            bar.valueChanged.connect(lambda v: value.setText(str(v)))
            bar.setValue(lo)
            value.setText(str(lo))
            controls.addWidget(bar)
            self.sliders.append(bar)

        slider("Столбцы", 44, 280)
        controls.addSpacing(8)
        self.color_label = label("", "green")
        row(controls, label("02   /   ЦВЕТ", "section"), None, self.color_label)
        self.swatches = []
        chips = row(controls)
        for i, c in enumerate(COLORS):
            color = (
                QColor(*c).name()
                if c
                else "qlineargradient(x1:0,y1:1,x2:1,y2:0,stop:0 #64ffd3,stop:0.5 #8d78ff,stop:1 #ff8275)"
            )
            b = button("", lambda checked=False, n=i: self.palette_set(n))
            b.setFixedSize(42, 32)
            b.setCheckable(True)
            b.setStyleSheet(
                "QPushButton {background:"
                + color
                + ";padding:0;border:4px solid #14151b;border-radius:9px;} QPushButton:checked {border:2px solid white;}"
            )
            chips.addWidget(b)
            self.swatches.append(b)
        slider("Контраст", 20, 240)
        slider("Яркость", -100, 100)
        slider("Усиление цвета", 0, 120)
        self.inv = button("Инверсия", self.refresh)
        self.inv.setCheckable(True)
        controls.addWidget(self.inv)
        controls.addSpacing(8)
        controls.addWidget(label("03   /   ДВИЖЕНИЕ", "section"))
        self.motion = QComboBox()
        self.motion.addItems(["Без эффекта", "Световая волна", "Искажение", "Пульс"])
        controls.addWidget(self.motion)
        controls.addStretch()
        self.foot = QWidget()
        bottom = QVBoxLayout(self.foot)
        bottom.setContentsMargins(0, 0, 0, 0)
        self.status = label("●  ГОТОВО", "green")
        row(
            bottom,
            self.status,
            None,
            label(
                "SPACE  Пауза     F  Просмотр     F11  Экран     ESC  Назад", "muted"
            ),
        )
        outer.addWidget(self.foot)
        self.reset()
        for key, fn in [
            ("Space", self.toggle),
            ("F11", self.full),
            ("F", self.zen),
            ("Esc", self.escape),
            ("Ctrl+O", self.pick),
            ("Ctrl+S", self.export),
            ("Ctrl+V", self.paste),
        ]:
            QShortcut(QKeySequence(key), self, activated=fn)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(12)

    def reset(self):
        for bar, v in zip(self.sliders, [144, 115, 0, 38]):
            bar.setValue(v)
        self.inv.setChecked(False)
        self.palette_set(0)
        self.ramp.setCurrentIndex(0)
        self.motion.setCurrentIndex(0)

    def palette_set(self, i):
        self.palette = i
        self.color_label.setText(["Оригинал", "Белый", "Лайм", "Ирис", "Янтарь"][i])
        for j, b in enumerate(self.swatches):
            b.setChecked(i == j)

    def settings(self):
        cols, contrast, light, boost = [bar.value() for bar in self.sliders]
        chars = (
            self.custom.text() or RAMPS[0]
            if self.ramp.currentIndex() == len(RAMPS)
            else self.ramp.currentText()
        )
        return (
            cols,
            contrast,
            light,
            self.palette,
            chars,
            self.inv.isChecked(),
            self.motion.currentIndex(),
            boost,
        )

    def mousePressEvent(self, event):
        if not self.isFullScreen() and event.position().y() < 70:
            self.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, event):
        if self.side.isHidden():
            self.zen()

    def full(self):
        if self.isFullScreen():
            self.showNormal()
            self.resize(1100, 720)
        else:
            self.showFullScreen()

    def zen(self):
        visible = self.side.isHidden()
        for item in (
            self.side,
            self.head,
            self.foot,
            self.title,
            self.compare,
            self.info,
            self.play,
            self.seek,
            self.timer_label,
            self.rewind,
        ):
            item.setVisible(visible)
        self.focus.setVisible(visible)

    def escape(self):
        if self.side.isHidden():
            self.zen()
        elif self.isFullScreen():
            self.full()
        else:
            self.close()

    def toggle(self):
        self.playing = not self.playing
        self.play.setText(" II " if self.playing else " > ")

    def scrub(self, n):
        self.position = min(
            n / 10000 * self.src.duration, max(0, self.src.duration - 0.001)
        )
        self.refresh()

    def refresh(self):
        self.previous = None

    def tick(self):
        now = time.monotonic()
        elapsed, self.clock = now - self.clock, now
        if self.pending:
            future, callback, dialog = self.pending
            if future.done():
                self.pending = None
                dialog.close()
                dialog.deleteLater()
                try:
                    callback(future.result())
                except Exception as e:
                    QMessageBox.warning(self, "ASCII-IT", str(e)[:400])
            return
        if self.playing and not self.seek.isSliderDown():
            self.position = (self.position + elapsed) % self.src.duration
        if self.job:
            if not self.job.done():
                return
            job, self.job = self.job, None
            try:
                self.stage.frame = job.result()
                self.stage.update()
            except Exception as e:
                if self.playing:
                    self.toggle()
                self.status.setText("Ошибка  /  " + str(e)[:65])
                return
        if not self.seek.isSliderDown():
            self.seek.setValue(round(self.position / self.src.duration * 10000))
        self.timer_label.setText(
            stamp(self.position) + " / " + stamp(self.src.duration)
        )
        opts = self.settings()
        static = self.src.pic is not None and not self.src.times and not opts[6]
        key = (0 if static else int(self.position * 30), opts, self.compare.isChecked())
        if key != self.previous:
            self.previous = key
            self.info.setText(
                f"{opts[0]} × {round(opts[0] * self.src.size[1] / self.src.size[0] * 0.72)}"
            )
            self.job = self.pool.submit(preview, self.src, self.position, opts, key[-1])

    def run_job(self, title, work, callback, export=False):
        if self.pending:
            return
        dialog = QProgressDialog(title, "Отмена", 0, 100 if export else 0, self)
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setMinimumWidth(360)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        if not export:
            dialog.setCancelButton(None)
        dialog.show()
        self.cancelled = False
        dialog.canceled.connect(lambda: setattr(self, "cancelled", True))
        self.pending = self.pool.submit(work), callback, dialog

    def pick(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Открыть файл",
            "",
            "Медиа (*.gif *.jpg *.jpeg *.png *.webp *.bmp *.tiff *.mp4 *.mkv *.webm *.mov *.avi *.m4v);;Все файлы (*)",
        )
        if path:
            self.load(Path(path))

    def load(self, path):
        def opened(source):
            self.job = None
            self.src.close()
            self.src = source
            self.position = 0
            self.title.setText("  ◈  " + source.path.name[:26])
            self.status.setText(
                "●  " + str(source.size[0]) + " × " + str(source.size[1])
            )
            self.compare.setChecked(False)
            if not self.playing:
                self.toggle()
            self.refresh()

        self.run_job(
            "Открываю…",
            lambda: Source(
                download(path, self.temp.name) if isinstance(path, str) else path
            ),
            opened,
        )

    def paste(self):
        text = QApplication.clipboard().text().strip()
        if text.startswith("https://"):
            self.load(text)

    def giphy(self):
        d = QDialog(self)
        d.setWindowTitle("GIPHY")
        layout = QVBoxLayout(d)
        layout.setContentsMargins(26, 26, 26, 26)
        layout.setSpacing(18)
        layout.addWidget(label("GIPHY   /   Импорт по ссылке", "green"))
        layout.addWidget(label("Найдите GIF на сайте и вставьте ссылку на неё."))
        link = QLineEdit()
        link.setPlaceholderText("https://giphy.com/gifs/…")
        if "giphy.com/" in QApplication.clipboard().text():
            link.setText(QApplication.clipboard().text())
        layout.addWidget(link)
        row(
            layout,
            button(
                "Поиск на GIPHY ↗",
                lambda: QDesktopServices.openUrl(QUrl("https://giphy.com/")),
            ),
            None,
            button("Открыть", d.accept, "primary"),
        )
        link.returnPressed.connect(d.accept)
        if d.exec() and link.text():
            self.load(link.text())

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        url = e.mimeData().urls()[0]
        self.load(Path(url.toLocalFile()) if url.isLocalFile() else url.toString())

    progress = Signal(int)

    def export(self):
        formats = ["MP4 (*.mp4)", "GIF (*.gif)", "PNG (*.png)", "TXT (*.txt)"]
        dest, kind = QFileDialog.getSaveFileName(
            self, "Экспорт", "ASCII-IT", ";;".join(formats)
        )
        if not dest:
            return
        path = Path(dest)
        if path.suffix.lower() not in (".gif", ".mp4", ".png", ".txt"):
            path = Path(dest + [".mp4", ".gif", ".png", ".txt"][formats.index(kind)])
            if (
                path.exists()
                and QMessageBox.question(self, "Экспорт", "Заменить файл?")
                != QMessageBox.Yes
            ):
                return
        if self.src.path and path.resolve() == self.src.path.resolve():
            QMessageBox.warning(self, "Экспорт", "Выберите другое имя для результата.")
            return
        settings, t, source = self.settings(), self.position, self.src.path

        def report(n):
            self.progress.emit(n)
            return not self.cancelled

        def done(_):
            self.status.setText(
                "Отменено" if self.cancelled else "●  Сохранено  /  " + path.name[:28]
            )

        self.run_job(
            "Экспорт  /  " + path.name,
            lambda: save(path, source, settings, t, report),
            done,
            True,
        )
        self.progress.connect(self.pending[2].setValue, Qt.QueuedConnection)

    def closeEvent(self, event):
        self.timer.stop()
        self.cancelled = True
        self.pool.shutdown(wait=True, cancel_futures=True)
        self.src.close()
        self.temp.cleanup()
        event.accept()


def create():
    app = QApplication(sys.argv)
    QFontDatabase.addApplicationFont(str(ASSETS / "mono.ttf"))
    app.setStyle("Fusion")
    app.setStyleSheet(
        (ASSETS / "style.qss")
        .read_text(encoding="utf-8")
        .replace("ARROW_PATH", (ASSETS / "arrow.png").as_posix())
    )
    app.setWindowIcon(QIcon(str(ASSETS / "icon.png")))
    return app


if __name__ == "__main__":
    app = create()
    window = Studio()
    window.showFullScreen()
    if len(sys.argv) > 1 and Path(sys.argv[1]).is_file():
        window.load(Path(sys.argv[1]))
    sys.exit(app.exec())
