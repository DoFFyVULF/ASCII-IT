from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QMovie, QPainter
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from engine import ASSETS
from giphy import PAGE, fetch, looks_like_link, search


def icon(name):
    return QIcon(str(ASSETS / "icons" / (name + ".svg")))


class Tile(QPushButton):
    def __init__(self, item):
        super().__init__("…")
        self.item = item
        self.setToolTip(item.title)
        self.setAccessibleName(item.title)
        self.setObjectName("tile")
        self.setAutoDefault(False)
        self.setMinimumSize(88, 64)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.PointingHandCursor)
        self.movie = None

    def animate(self, data):
        self.buffer = QBuffer(self)
        self.buffer.setData(data)
        self.buffer.open(QIODevice.ReadOnly)
        self.movie = QMovie(self.buffer, b"gif", self)
        if not self.movie.isValid():
            self.setText("Открыть GIF")
            return
        self.setText("")
        self.movie.frameChanged.connect(lambda _: self.update())
        self.movie.start()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.movie and not self.movie.currentPixmap().isNull():
            p = QPainter(self)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            pix = self.movie.currentPixmap()
            area = self.rect().adjusted(4, 4, -4, -4)
            size = pix.size().scaled(area.size(), Qt.KeepAspectRatio)
            area.setSize(size)
            area.moveCenter(self.rect().center())
            p.drawPixmap(area, pix)


class Gallery(QDialog):
    def __init__(self, parent):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self.setWindowTitle("GIPHY")
        self.resize(min(744, parent.width() - 32), min(656, parent.height() - 32))
        self.pool = ThreadPoolExecutor(5)
        self.tasks = {}
        self.selection = None
        self.query = ""
        self.page = 0
        self.items = []
        self.total = 0
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 20, 20, 20)
        outer.setSpacing(12)
        top = QHBoxLayout()
        outer.addLayout(top)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Поиск GIF или ссылка GIPHY")
        self.edit.setMaxLength(4096)
        self.edit.addAction(icon("search"), QLineEdit.LeadingPosition)
        self.edit.returnPressed.connect(self.start)
        top.addWidget(self.edit)

        def control(layout, title, handler, symbol=None):
            b = QPushButton(title)
            b.setAutoDefault(False)
            b.setCursor(Qt.PointingHandCursor)
            if symbol:
                b.setIcon(icon(symbol))
                b.setIconSize(QSize(16, 16))
                b.setAccessibleName(title)
                b.setToolTip(title)
                b.setText("")
            b.clicked.connect(handler)
            layout.addWidget(b)
            return b

        self.submit = control(top, "Найти", self.start)
        self.submit.setObjectName("primary")
        self.edit.textChanged.connect(
            lambda text: self.submit.setText(
                "Открыть" if looks_like_link(text) else "Найти"
            )
        )
        control(top, "Закрыть", self.reject, "x")
        self.grid = QGridLayout()
        self.grid.setSpacing(8)
        for i in range(3):
            self.grid.setRowStretch(i, 1)
            self.grid.setColumnStretch(i, 1)
        outer.addLayout(self.grid, 1)
        foot = QHBoxLayout()
        outer.addLayout(foot)
        foot.addWidget(QLabel("Powered by GIPHY"))
        foot.addStretch()
        self.message = QLabel()
        self.message.setObjectName("muted")
        foot.addWidget(self.message)
        self.back = control(
            foot, "Назад", lambda: self.show_page(self.page - 1), "chevron-left"
        )
        self.next = control(
            foot, "Далее", lambda: self.show_page(self.page + 1), "chevron-right"
        )
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(40)
        self.edit.setFocus()
        self.start()

    def start(self):
        self.query = self.edit.text().strip()
        if looks_like_link(self.query):
            self.choose(self.query)
            return
        if len(self.query) > 50:
            self.message.setText("Запрос до 50 символов")
            return
        self.items = []
        self.total = 0
        self.show_page(0)

    def show_page(self, page):
        self.page = page
        for future in self.tasks:
            future.cancel()
        self.tasks.clear()
        while self.grid.count():
            widget = self.grid.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        self.back.setEnabled(page > 0)
        self.next.setEnabled(False)
        if not self.items or len(self.items) != self.total:
            self.message.setText("Поиск…")
            self.tasks[self.pool.submit(search, self.query, page)] = None
        else:
            self.populate()

    def populate(self):
        start = self.page * PAGE
        subset = (
            self.items[start : start + PAGE]
            if len(self.items) == self.total
            else self.items
        )
        self.next.setEnabled(start + len(subset) < self.total and bool(subset))
        self.message.setText(
            f"{start + 1}–{start + len(subset)} из {self.total}"
            if subset
            else "Ничего не найдено"
        )
        for i, item in enumerate(subset):
            tile = Tile(item)
            tile.clicked.connect(lambda checked=False, g=item: self.choose(g))
            self.grid.addWidget(tile, i // 3, i % 3)
            self.tasks[self.pool.submit(fetch, item.preview)] = tile

    def poll(self):
        for f, tile in list(self.tasks.items()):
            if not f.done():
                continue
            del self.tasks[f]
            if tile is None:
                if f.exception():
                    self.message.setText("Ошибка поиска. Повторите запрос")
                else:
                    self.items, self.total = f.result()
                    self.populate()
            elif f.exception():
                tile.setText("Открыть GIF")
            else:
                tile.animate(f.result())

    def choose(self, item):
        self.selection = item
        self.accept()

    def done(self, result):
        self.timer.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        super().done(result)
