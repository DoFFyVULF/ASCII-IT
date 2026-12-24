import math
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QFontDatabase,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QShortcut,
)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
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

from engine import ASSETS, COLORS, PRESETS, RAMPS, Source, render
from gallery import Gallery, icon
from giphy import Gif, download, looks_like_link
from output import save

GREEN = "#c1fc6b"


def button(title, action, name="flat", tip="", symbol=None):
    b = QPushButton(title)
    b.setObjectName(name)
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.TabFocus)
    if symbol:
        b.setIcon(icon(symbol))
        b.setIconSize(QSize(16, 16))
        b.setAccessibleName(title or tip)
    if not title:
        b.setFixedSize(32, 32)
    b.clicked.connect(action)
    return b


def label(text, name=""):
    l = QLabel(text)
    l.setObjectName(name)
    l.setTextFormat(Qt.PlainText)
    return l


def row(layout, *items):
    line = QHBoxLayout()
    line.setSpacing(8)
    layout.addLayout(line)
    for x in items:
        if x is None:
            line.addStretch()
        else:
            line.addWidget(x)
    return line


def bar(height, name):
    widget = QFrame()
    widget.setObjectName(name)
    widget.setFixedHeight(height)
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(16, 0, 16, 0)
    return widget, layout


class Logo(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(144, 28)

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
                            i * 18 + x * 3,
                            4 + y * 3,
                            3,
                            2,
                            QColor(GREEN if i >= 5 else "#f7f7ff"),
                        )


class Stage(QWidget):
    frame = None

    def __init__(self):
        super().__init__()
        self.setMinimumSize(250, 160)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self.immersive = False
        self.zoom = 1.0
        self.offset = QPointF()
        self.notice = QLabel(self)
        self.notice.setStyleSheet(
            "background:#171719;color:#eeeeef;padding:6px 12px;border-radius:6px;"
        )
        self.notice.hide()
        self.hide_timer = QTimer(self, singleShot=True)
        self.hide_timer.timeout.connect(self.hide_notice)
        self.setMouseTracking(True)

    def hide_notice(self):
        self.notice.hide()
        if self.immersive:
            self.setCursor(Qt.BlankCursor)

    def mouseMoveEvent(self, event):
        if self.immersive:
            self.setCursor(Qt.ArrowCursor)
            self.hide_timer.start(1000)
        super().mouseMoveEvent(event)

    def show_notice(self, text):
        self.notice.setText(text)
        self.notice.adjustSize()
        self.notice.move(
            (self.width() - self.notice.width()) // 2,
            self.height() - self.notice.height() - 32,
        )
        self.notice.show()
        self.hide_timer.start(1000)

    def reset_zoom(self):
        self.zoom = 1.0
        self.offset = QPointF()
        self.hide_notice()
        self.update()

    def frame_rect(self):
        w, h = self.width(), self.height()
        mode = Qt.KeepAspectRatioByExpanding if self.immersive else Qt.KeepAspectRatio
        base = self.frame.size().scaled(w, h, mode)
        scale = self.zoom if self.immersive else 1.0
        width, height = base.width() * scale, base.height() * scale

        def start(view, span, offset):
            limit = max(0, (span - view) / 2)
            return (view - span) / 2 + max(-limit, min(limit, offset))

        return QRectF(
            start(w, width, self.offset.x()),
            start(h, height, self.offset.y()),
            width,
            height,
        )

    def wheelEvent(self, event):
        if not (
            self.immersive and self.frame and event.modifiers() & Qt.ControlModifier
        ):
            return super().wheelEvent(event)
        event.accept()
        steps = (event.angleDelta().y() or event.pixelDelta().y()) / 120
        if not steps:
            return
        before = self.frame_rect()
        old = self.zoom
        self.zoom = max(0.1, min(8, old * math.pow(1.15, max(-32, min(steps, 32)))))
        # Scale the distance from the pointer to the image center, then clamp at the edges.
        anchor = event.position()
        center = QRectF(self.rect()).center()
        self.offset = anchor + (before.center() - anchor) * (self.zoom / old) - center
        self.offset = self.frame_rect().center() - center
        self.setCursor(Qt.ArrowCursor)
        self.show_notice(f"{self.zoom:.0%}")
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#07080a"))
        if self.frame:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(self.frame_rect(), self.frame)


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
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFocus()
        self.head, top = bar(64, "header")
        self.window_mode = button("", self.full, tip="Оконный режим", symbol="minimize")
        row(
            top,
            Logo(),
            None,
            button("Открыть", self.pick, tip="Ctrl+O", symbol="folder-open"),
            button("GIPHY", self.giphy, tip="Поиск GIF  ·  Ctrl+G", symbol="search"),
            button("Экспорт", self.export, "primary", "Ctrl+S"),
            button("", self.showMinimized, tip="Свернуть", symbol="minus"),
            self.window_mode,
            button("", self.close, tip="Закрыть", symbol="x"),
        )
        outer.addWidget(self.head)
        body = QHBoxLayout()
        body.setSpacing(0)
        outer.addLayout(body, 1)
        canvas = QVBoxLayout()
        canvas.setSpacing(0)
        body.addLayout(canvas, 1)
        self.tools, tools = bar(48, "tools")
        self.title = label("Узел тора", "filename")
        self.title.setMinimumWidth(44)
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.compare = button(
            "Оригинал", self.refresh, tip="Сравнить с исходником", symbol="columns-2"
        )
        self.compare.setCheckable(True)
        self.focus = button("", self.zen, tip="На весь экран  ·  F11", symbol="expand")
        self.info = label("", "mono")
        actions = row(tools, self.title, self.info, self.compare, self.focus)
        actions.setStretch(0, 1)
        canvas.addWidget(self.tools)
        self.stage = Stage()
        canvas.addWidget(self.stage, 1)
        self.transport, transport = bar(60, "transport")
        self.play = button("", self.toggle, tip="Пауза  ·  Пробел", symbol="pause")
        self.seek = QSlider(Qt.Horizontal)
        self.seek.setObjectName("timeline")
        self.seek.setRange(0, 10000)
        self.seek.valueChanged.connect(self.scrub)
        self.timer_label = label("", "mono")
        self.rewind = button(
            "", lambda: self.scrub(0), tip="В начало", symbol="skip-back"
        )
        self.sound = button(
            "", self.toggle_sound, tip="Включить звук · M", symbol="volume-x"
        )
        self.sound.hide()
        self.player = QMediaPlayer(self)
        self.output = QAudioOutput(self)
        self.player.setAudioOutput(self.output)
        self.player.setLoops(QMediaPlayer.Infinite)
        self.player.mediaStatusChanged.connect(self.audio_status)
        self.player.errorOccurred.connect(self.audio_failed)
        self.sound_on = False
        self.audio_ready = False
        self.seek.sliderPressed.connect(self.player.pause)
        self.seek.sliderReleased.connect(self.sync_audio)
        row(transport, self.rewind, self.play, self.sound, self.seek, self.timer_label)
        canvas.addWidget(self.transport)
        self.side = QFrame()
        self.side.setFixedWidth(280)
        self.side.setObjectName("panel")
        body.addWidget(self.side)
        side = QVBoxLayout(self.side)
        side.setContentsMargins(16, 8, 16, 16)
        side.setSpacing(8)
        row(
            side,
            label("Настройки", "heading"),
            None,
            button("", self.reset, tip="Сбросить настройки", symbol="rotate-ccw"),
        )
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        wrap = QWidget()
        scroll.setWidget(wrap)
        side.addWidget(scroll)
        controls = QVBoxLayout(wrap)
        controls.setContentsMargins(0, 8, 4, 0)
        controls.setSpacing(8)
        controls.addWidget(label("Символы", "section"))
        self.ramp = QComboBox()
        self.ramp.addItems(list(PRESETS) + ["Свой набор…"])
        self.ramp.setMaxVisibleItems(12)
        for i, chars in enumerate(RAMPS):
            self.ramp.setItemData(i, chars, Qt.ToolTipRole)
        self.scale = label("", "scale")
        self.scale.setAlignment(Qt.AlignCenter)
        self.scale.setFixedHeight(36)
        self.custom = QLineEdit(RAMPS[0])
        self.custom.setMaxLength(80)
        self.custom.hide()
        self.ramp.currentIndexChanged.connect(
            lambda i: self.custom.setVisible(i == len(RAMPS))
        )
        controls.addWidget(self.ramp)
        controls.addWidget(self.custom)
        controls.addWidget(self.scale)
        self.ramp.currentIndexChanged.connect(self.update_scale)
        self.custom.textChanged.connect(self.update_scale)
        self.sliders = []

        def slider(title, lo, hi):
            controls.addSpacing(4)
            value = label("", "mono")
            row(controls, label(title), None, value)
            bar = QSlider(Qt.Horizontal)
            bar.setFixedHeight(16)
            bar.setRange(lo, hi)
            bar.valueChanged.connect(lambda v: value.setText(str(v)))
            bar.setValue(lo)
            value.setText(str(lo))
            controls.addWidget(bar)
            self.sliders.append(bar)

        slider("Столбцы", 44, 280)
        controls.addSpacing(16)
        self.color_label = label("", "muted")
        row(controls, label("Цвет", "section"), None, self.color_label)
        self.swatches = []
        chips = row(controls)
        for i, c in enumerate(COLORS):
            b = button(
                "RGB" if not i else "●",
                lambda checked=False, n=i: self.palette_set(n),
                "chip",
                ["Оригинал", "Белый", "Лайм", "Ирис", "Янтарь"][i],
            )
            b.setFixedSize(40, 32)
            b.setCheckable(True)
            if c:
                b.setStyleSheet("color:" + QColor(*c).name() + ";font-size:20px;")
            chips.addWidget(b)
            self.swatches.append(b)
        slider("Контраст", 20, 240)
        slider("Яркость", -100, 100)
        slider("Усиление цвета", 0, 120)
        self.inv = button("Инверсия", self.refresh, "toggle")
        self.inv.setCheckable(True)
        controls.addWidget(self.inv)
        controls.addSpacing(16)
        controls.addWidget(label("Движение", "section"))
        self.motion = QComboBox()
        self.motion.addItems(["Без эффекта", "Световая волна", "Искажение", "Пульс"])
        controls.addWidget(self.motion)
        controls.addStretch()
        self.foot, bottom = bar(36, "footer")
        self.status = label("Демонстрация", "muted")
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        hints = row(
            bottom,
            self.status,
            label("Space", "key"),
            label("Пауза", "muted"),
            label("F", "key"),
            label("На весь экран", "muted"),
            label("Esc", "key"),
            label("Назад", "muted"),
        )
        hints.setStretch(0, 1)
        outer.addWidget(self.foot)
        self.reset()
        self.update_scale()
        for key, fn in [
            ("Space", self.toggle),
            ("M", self.toggle_sound),
            ("Ctrl+0", self.stage.reset_zoom),
            ("F11", self.zen),
            ("Ctrl+G", self.giphy),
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

    def update_scale(self):
        chars = self.settings()[4]
        self.scale.setText(
            "".join(chars[round(i * (len(chars) - 1) / 21)] for i in range(22))
        )

    def settings(self):
        cols, contrast, light, boost = [bar.value() for bar in self.sliders]
        chars = (
            self.custom.text() or RAMPS[0]
            if self.ramp.currentIndex() == len(RAMPS)
            else RAMPS[self.ramp.currentIndex()]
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
        if (
            self.stage.geometry().contains(event.position().toPoint())
            or self.stage.immersive
        ):
            self.zen()

    def full(self):
        if self.isFullScreen():
            self.showNormal()
            self.resize(1100, 720)
            self.window_mode.setIcon(icon("maximize"))
            self.window_mode.setToolTip("Развернуть редактор")
        else:
            self.showFullScreen()
            self.window_mode.setIcon(icon("minimize"))
            self.window_mode.setToolTip("Оконный режим")

    def zen(self):
        entering = not self.stage.immersive
        self.stage.immersive = entering
        self.stage.reset_zoom()
        if entering:
            self.restore_window = not self.isFullScreen()
            self.showFullScreen()
        for item in (self.side, self.head, self.foot, self.tools, self.transport):
            item.setVisible(not entering)
        self.stage.setCursor(Qt.BlankCursor if entering else Qt.ArrowCursor)
        if not entering and self.restore_window:
            self.showNormal()
        self.stage.update()

    def escape(self):
        if self.side.isHidden():
            self.zen()
        elif self.isFullScreen():
            self.full()
        else:
            self.close()

    def set_sound(self, enabled):
        self.sound_on = enabled
        self.sound.setIcon(icon("volume-2" if enabled else "volume-x"))
        tip = "Выключить звук · M" if enabled else "Включить звук · M"
        self.sound.setToolTip(tip)
        self.sound.setAccessibleName(tip)
        if not enabled:
            self.player.pause()

    def toggle_sound(self):
        if self.sound.isHidden():
            if self.stage.immersive:
                self.stage.show_notice("Нет аудиодорожки")
            return
        self.set_sound(not self.sound_on)
        if self.stage.immersive:
            self.stage.show_notice("Звук включён" if self.sound_on else "Звук выключен")
        if self.sound_on and self.player.error() != QMediaPlayer.NoError:
            self.player.setSource(QUrl())
        if self.sound_on and self.player.source().isEmpty():
            self.player.setSource(QUrl.fromLocalFile(str(self.src.path.resolve())))
        else:
            self.sync_audio()

    def audio_failed(self, *args):
        self.set_sound(False)
        self.audio_ready = False
        self.status.setText("Не удалось воспроизвести звук")
        if self.stage.immersive:
            self.stage.show_notice(self.status.text())

    def audio_status(self, status):
        if status == QMediaPlayer.LoadedMedia and not self.audio_ready:
            self.audio_ready = True
            self.player.setActiveVideoTrack(-1)
            self.sync_audio()

    def sync_audio(self):
        if (
            not self.sound_on
            or not self.audio_ready
            or self.seek.isSliderDown()
            or self.pending
        ):
            return
        self.player.setPosition(round(self.position * 1000))
        if self.playing:
            self.player.play()
        else:
            self.player.pause()

    def toggle(self):
        self.playing = not self.playing
        self.sync_audio()
        self.play.setIcon(icon("pause" if self.playing else "play"))
        self.play.setToolTip("Пауза" if self.playing else "Воспроизвести")

    def scrub(self, n):
        self.position = min(
            n / 10000 * self.src.duration, max(0, self.src.duration - 0.001)
        )
        self.sync_audio()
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
                self.sync_audio()
            return
        if self.playing and not self.seek.isSliderDown():
            if self.sound_on and self.audio_ready and self.player.isPlaying():
                self.position = (self.player.position() / 1000) % self.src.duration
            else:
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
            self.seek.blockSignals(True)
            self.seek.setValue(round(self.position / self.src.duration * 10000))
            self.seek.blockSignals(False)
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
        self.player.pause()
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
            self.set_sound(False)
            self.audio_ready = False
            self.player.setSource(QUrl())
            self.sound.setVisible(bool(source.video and source.meta.get("audio_codec")))
            self.stage.reset_zoom()
            self.src = source
            self.position = 0
            self.title.setText(
                path.title if isinstance(path, Gif) else source.path.name
            )
            self.status.setText(str(source.size[0]) + " × " + str(source.size[1]))
            self.compare.setChecked(False)
            if not self.playing:
                self.toggle()
            self.refresh()

        self.run_job(
            "Открываю…",
            lambda: Source(
                download(path, self.temp.name) if isinstance(path, (str, Gif)) else path
            ),
            opened,
        )

    def paste(self):
        text = QApplication.clipboard().text().strip()
        if looks_like_link(text):
            self.load(text)

    def giphy(self):
        self.player.pause()
        dialog = Gallery(self)
        self.timer.stop()
        try:
            if dialog.exec() and dialog.selection:
                self.load(dialog.selection)
        finally:
            dialog.deleteLater()
            self.clock = time.monotonic()
            self.timer.start()
            self.sync_audio()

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
                "Отменено" if self.cancelled else "Сохранено · " + path.name[:28]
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
        self.player.stop()
        self.pool.shutdown(wait=True, cancel_futures=True)
        self.src.close()
        self.temp.cleanup()
        event.accept()


def create():
    app = QApplication(sys.argv)
    QFontDatabase.addApplicationFont(str(ASSETS / "regular.ttf"))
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
