#!/usr/bin/env python3
"""Gravador: o Memos de Voz do macOS (Sequoia/Tahoe) para o Pomar OS.

- Barra lateral: Todas as Gravações, Favoritas, Apagadas Recentemente (30 dias) e as pastas do usuário.
- Lista com título ("Nova Gravação 2"), data e duração; duplo clique renomeia; arrastar para fora leva uma cópia.
- Detalhe: forma de onda com régua e agulha, tocar/pausar, ±15 s, velocidade, Pular Silêncio e Melhorar Gravação.
- Botão vermelho grava (forma de onda ao vivo, tempo, Pausar/Retomar, Concluído).
- Editar: Cortar (alças amarelas: Cortar ou Apagar o trecho) e Substituir (grava por cima a partir da agulha).
O som é gravado pelo pw-record (PipeWire) e tocado pelo QtMultimedia (GStreamer), como na Música.
Claro/escuro seguem ~/.config/macbook-aparencia. Os dados ficam em gravador_dados.py.
"""
import json
import math
import os
import shutil
import subprocess
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.join(AQUI, '..', 'comum'), '/usr/local/share/pomar/gravador', AQUI):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import gravador_dados as D            # noqa: E402

try:
    import marca                      # comum/marca.py: nomes da marca ativa
except ImportError:
    marca = None
try:
    import som                        # comum/som.py: sons do sistema (Ajustes ▸ Som)
except ImportError:
    som = None

from PyQt5.QtCore import (QEvent, QFileSystemWatcher, QMimeData, QObject, QPointF, QProcess, QRectF, QSize,  # noqa
                          QStandardPaths, QTimer, QUrl, Qt, pyqtSignal)
from PyQt5.QtGui import (QColor, QDrag, QFont, QFontMetricsF, QIcon, QKeySequence, QPainter, QPainterPath,  # noqa
                         QPalette, QPen, QPixmap)
from PyQt5.QtWidgets import (QAbstractItemView, QAction, QApplication, QFileDialog, QFrame, QHBoxLayout,  # noqa
                             QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
                             QPushButton, QSlider, QSplitter, QStackedWidget, QStyledItemDelegate, QToolButton,
                             QVBoxLayout, QWidget)

__version__ = '1.0.0'
CFG_DIR = os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config')
APARENCIA = os.path.join(CFG_DIR, 'macbook-aparencia')
ARQ_CFG = os.path.join(CFG_DIR, 'macbook-gravador.json')
AZUL = QColor('#0a84ff')
AMARELO = QColor('#ffc60a')
PAPEL_ID = Qt.UserRole
PAPEL_G = Qt.UserRole + 1
MIME_INTERNO = 'application/x-pomar-gravacao'
VELOCIDADES = (0.5, 2.0)


def nome_app():
    return marca.nome('gravador', 'Gravador') if marca else 'Gravador'


def nome_finder():
    return marca.nome('finder', 'Arquivos') if marca else 'Arquivos'


# ---------------------------------------------------------------- aparência
def tema_escuro():
    v = os.environ.get('MACBOOK_APARENCIA', '').strip()
    if v in ('claro', 'escuro'):
        return v == 'escuro'
    try:
        with open(APARENCIA) as f:
            return f.read().strip() == 'escuro'
    except OSError:
        app = QApplication.instance()
        return bool(app) and app.palette().color(QPalette.Window).lightness() < 128


class Cores:
    def __init__(self, escuro):
        self.escuro = escuro
        h = QColor
        if escuro:
            self.fundo, self.lateral, self.lista = h('#1e1e1e'), h('#2b2a2d'), h('#1e1e1e')
            self.texto, self.sub, self.fraco = h('#f2f2f4'), h('#98989d'), h('#5c5c60')
            self.linha, self.sel, self.campo = h(255, 255, 255, 24), h('#3a3a3d'), h('#3a393c')
            self.hover = h(255, 255, 255, 22)
            self.onda, self.onda_tocada = h('#636366'), h('#e5e5ea')
            self.vermelho, self.anel = h('#ff453a'), h('#5a5a5e')
            self.cartao, self.trilho = h('#2a2a2c'), h('#48484a')
        else:
            self.fundo, self.lateral, self.lista = h('#ffffff'), h('#e9e7ea'), h('#ffffff')
            self.texto, self.sub, self.fraco = h('#1c1c1e'), h('#86868b'), h('#c7c7cc')
            self.linha, self.sel, self.campo = h(0, 0, 0, 22), h('#e1e1e4'), h('#e3e1e4')
            self.hover = h(0, 0, 0, 16)
            self.onda, self.onda_tocada = h('#c2c2c7'), h('#3a3a3c')
            self.vermelho, self.anel = h('#ff3b30'), h('#d1d1d6')
            self.cartao, self.trilho = h('#f2f2f4'), h('#d1d1d6')


def css(c):
    return f'rgba({c.red()},{c.green()},{c.blue()},{c.alphaF():.3f})'


def paleta(escuro):
    c = Cores(escuro)
    p = QPalette()
    for papel, cor in ((QPalette.Window, c.fundo), (QPalette.WindowText, c.texto), (QPalette.Text, c.texto),
                       (QPalette.Base, QColor('#2a2a2c') if escuro else QColor('#ffffff')),
                       (QPalette.AlternateBase, c.cartao), (QPalette.Button, c.campo), (QPalette.ButtonText, c.texto),
                       (QPalette.Highlight, AZUL), (QPalette.HighlightedText, QColor('#ffffff')),
                       (QPalette.ToolTipBase, c.cartao), (QPalette.ToolTipText, c.texto),
                       (QPalette.PlaceholderText, c.sub)):
        p.setColor(papel, cor)
    p.setColor(QPalette.Disabled, QPalette.Text, c.sub)
    p.setColor(QPalette.Disabled, QPalette.WindowText, c.sub)
    return p


def fonte(px, peso=QFont.Normal):
    f = QFont()
    f.setPixelSize(max(1, int(px)))
    f.setWeight(peso)
    return f


def css_formularios(escuro):
    fundo, campo, borda = ('#2c2c2e', '#3a3a3c', 'rgba(255,255,255,0.10)') if escuro else \
        ('#f5f5f7', '#ffffff', 'rgba(0,0,0,0.14)')
    texto, sub, botao = ('#f5f5f7', '#98989d', '#4a4a4d') if escuro else ('#1c1c1e', '#86868b', '#ffffff')
    return f"""
        QDialog, QMessageBox {{ background: {fundo}; }}
        QMessageBox QLabel {{ color: {texto}; font-size: 13px; }}
        QDialog QLineEdit {{ background: {campo}; color: {texto}; border: 1px solid {borda}; border-radius: 6px;
            padding: 4px 8px; }}
        QDialog QPushButton, QMessageBox QPushButton {{ background: {botao}; color: {texto}; border: 1px solid {borda};
            border-radius: 6px; padding: 4px 14px; min-height: 18px; }}
        QDialog QPushButton:default, QMessageBox QPushButton:default {{ background: #0a84ff; color: white;
            border: none; }}
        QDialog QLabel {{ color: {sub}; }}
    """


# ---------------------------------------------------------------- símbolos desenhados
def simbolo(p, nome, r, cor, larg=1.6):
    """Símbolos do app, desenhados (estilo SF Symbols): onda, coração, lixo, pasta, varinha, compartilhar, tocar,
    pausa, voltar15, avancar15, ajustes, cortar, lateral, mais, busca."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(cor, larg, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    c, s = r.center(), min(r.width(), r.height())
    x0, y0 = c.x() - s / 2, c.y() - s / 2

    def P(a, b):
        return QPointF(x0 + a * s, y0 + b * s)
    if nome == 'onda':
        for k, h in enumerate((0.25, 0.55, 0.85, 0.5, 0.7, 0.3)):
            x = 0.14 + k * 0.145
            p.drawLine(P(x, 0.5 - h / 2), P(x, 0.5 + h / 2))
    elif nome == 'coracao':
        path = QPainterPath(P(0.5, 0.86))
        path.cubicTo(P(0.08, 0.58), P(0.06, 0.2), P(0.3, 0.18))
        path.cubicTo(P(0.42, 0.17), P(0.48, 0.25), P(0.5, 0.32))
        path.cubicTo(P(0.52, 0.25), P(0.58, 0.17), P(0.7, 0.18))
        path.cubicTo(P(0.94, 0.2), P(0.92, 0.58), P(0.5, 0.86))
        p.drawPath(path)
    elif nome == 'lixo':
        p.drawLine(P(0.18, 0.26), P(0.82, 0.26))
        p.drawLine(P(0.4, 0.26), P(0.42, 0.14))
        p.drawLine(P(0.42, 0.14), P(0.58, 0.14))
        p.drawLine(P(0.58, 0.14), P(0.6, 0.26))
        path = QPainterPath(P(0.26, 0.26))
        path.lineTo(P(0.31, 0.86))
        path.lineTo(P(0.69, 0.86))
        path.lineTo(P(0.74, 0.26))
        p.drawPath(path)
        p.drawLine(P(0.44, 0.4), P(0.45, 0.72))
        p.drawLine(P(0.56, 0.4), P(0.55, 0.72))
    elif nome == 'pasta':
        path = QPainterPath(P(0.1, 0.3))
        path.lineTo(P(0.1, 0.8))
        path.lineTo(P(0.9, 0.8))
        path.lineTo(P(0.9, 0.34))
        path.lineTo(P(0.5, 0.34))
        path.lineTo(P(0.42, 0.22))
        path.lineTo(P(0.12, 0.22))
        path.closeSubpath()
        p.drawPath(path)
    elif nome == 'varinha':
        p.drawLine(P(0.16, 0.84), P(0.62, 0.38))
        p.setPen(QPen(cor, larg * 2.2, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(P(0.62, 0.38), P(0.72, 0.28))
        p.setPen(QPen(cor, larg * 0.8, Qt.SolidLine, Qt.RoundCap))
        for cx, cy, k in ((0.78, 0.1, 0.08), (0.9, 0.42, 0.06), (0.44, 0.14, 0.06)):
            p.drawLine(P(cx - k, cy), P(cx + k, cy))
            p.drawLine(P(cx, cy - k), P(cx, cy + k))
    elif nome == 'compartilhar':
        p.drawLine(P(0.5, 0.1), P(0.5, 0.58))
        p.drawLine(P(0.34, 0.26), P(0.5, 0.1))
        p.drawLine(P(0.66, 0.26), P(0.5, 0.1))
        path = QPainterPath(P(0.36, 0.4))
        path.lineTo(P(0.2, 0.4))
        path.lineTo(P(0.2, 0.9))
        path.lineTo(P(0.8, 0.9))
        path.lineTo(P(0.8, 0.4))
        path.lineTo(P(0.64, 0.4))
        p.drawPath(path)
    elif nome == 'tocar':
        p.setPen(QPen(cor, larg, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(cor)
        path = QPainterPath(P(0.26, 0.14))
        path.lineTo(P(0.86, 0.5))
        path.lineTo(P(0.26, 0.86))
        path.closeSubpath()
        p.drawPath(path)
    elif nome == 'pausa':
        p.setPen(Qt.NoPen)
        p.setBrush(cor)
        p.drawRoundedRect(QRectF(P(0.22, 0.14), P(0.4, 0.86)), s * 0.04, s * 0.04)
        p.drawRoundedRect(QRectF(P(0.6, 0.14), P(0.78, 0.86)), s * 0.04, s * 0.04)
    elif nome in ('voltar15', 'avancar15'):
        volta = nome == 'voltar15'
        ret = QRectF(P(0.1, 0.1), P(0.9, 0.9))
        p.drawArc(ret, int((100 if volta else 80) * 16), int((300 if volta else -300) * 16))
        a = math.radians(100 if volta else 80)
        pt = QPointF(c.x() + 0.4 * s * math.cos(a), c.y() - 0.4 * s * math.sin(a))
        d = 1 if volta else -1
        p.drawLine(pt, QPointF(pt.x() + d * 0.14 * s, pt.y() - 0.1 * s))
        p.drawLine(pt, QPointF(pt.x() + d * 0.14 * s, pt.y() + 0.1 * s))
        p.setFont(fonte(s * 0.34, QFont.DemiBold))
        p.drawText(QRectF(P(0.1, 0.12), P(0.9, 0.9)), Qt.AlignCenter, '15')
    elif nome == 'ajustes':
        for k, (y, xk) in enumerate(((0.24, 0.66), (0.5, 0.34), (0.76, 0.58))):
            p.drawLine(P(0.1, y), P(0.9, y))
            p.setBrush(cor)
            p.drawEllipse(P(xk, y), s * 0.08, s * 0.08)
    elif nome == 'cortar':
        p.drawLine(P(0.28, 0.06), P(0.28, 0.72))
        p.drawLine(P(0.28, 0.72), P(0.94, 0.72))
        p.drawLine(P(0.06, 0.28), P(0.72, 0.28))
        p.drawLine(P(0.72, 0.28), P(0.72, 0.94))
    elif nome == 'lateral':
        p.drawRoundedRect(QRectF(P(0.08, 0.18), P(0.92, 0.82)), s * 0.1, s * 0.1)
        p.drawLine(P(0.36, 0.18), P(0.36, 0.82))
    elif nome == 'mais':
        p.drawLine(P(0.5, 0.2), P(0.5, 0.8))
        p.drawLine(P(0.2, 0.5), P(0.8, 0.5))
    elif nome == 'busca':
        p.drawEllipse(QRectF(P(0.14, 0.14), P(0.66, 0.66)))
        p.drawLine(P(0.6, 0.6), P(0.86, 0.86))
    p.restore()


def icone(nome, cor, tam=16):
    pm = QPixmap(tam * 2, tam * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    simbolo(p, nome, QRectF(1, 1, tam - 2, tam - 2), cor, 1.4)
    p.end()
    return QIcon(pm)


def icone_mais_circulo(cor, tam=16):
    pm = QPixmap(tam * 2, tam * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(cor, 1.3))
    p.drawEllipse(QRectF(1.5, 1.5, tam - 3, tam - 3))
    simbolo(p, 'mais', QRectF(4, 4, tam - 8, tam - 8), cor, 1.3)
    p.end()
    return QIcon(pm)


class Botao(QToolButton):
    """Botão da barra do Mac: só o símbolo, fundo arredondado ao passar o mouse; 'ligado' fica azul."""

    def __init__(self, nome, dica, acao=None, tam=30, sim=17, pai=None):
        super().__init__(pai)
        self.nome, self.sim, self.ligado, self.cor_fixa = nome, sim, False, None
        self.cores = Cores(False)
        self.setToolTip(dica)
        self.setFixedSize(tam, tam)
        self.setCursor(Qt.PointingHandCursor)
        self.setAutoRaise(True)
        if acao:
            self.clicked.connect(acao)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.cores
        if self.isEnabled() and (self.underMouse() or self.isDown()):
            p.setPen(Qt.NoPen)
            p.setBrush(c.hover)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 7, 7)
        cor = self.cor_fixa or (AZUL if self.ligado else (c.texto if self.isEnabled() else c.fraco))
        if self.isEnabled() and not self.ligado and not self.cor_fixa:
            cor = QColor(c.sub) if self.nome in ('ajustes',) else QColor(c.texto)
            cor.setAlpha(210)
        r = QRectF(0, 0, self.sim, self.sim)
        r.moveCenter(QRectF(self.rect()).center())
        simbolo(p, self.nome, r, cor, 1.5 if self.sim < 24 else 1.9)

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)


class BotaoTexto(QPushButton):
    """Botão de texto da barra ("Editar", "Concluído"): azul quando é a ação principal."""

    def __init__(self, texto, acao=None, principal=False, pai=None):
        super().__init__(texto, pai)
        self.principal = principal
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName('principal' if principal else 'texto')
        if acao:
            self.clicked.connect(acao)


class BotaoGravar(QWidget):
    """O botão vermelho do Memos de Voz: anel cinza e bolinha vermelha; gravando, vira um quadrado (Concluído)."""
    clicado = pyqtSignal()

    def __init__(self, tam=56, pai=None):
        super().__init__(pai)
        self.cores = Cores(False)
        self.gravando = False
        self._baixo = False
        self.setFixedSize(tam, tam)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip('Gravar (⌘N)')

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setPen(QPen(self.cores.anel, 3.2))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(r)
        v = QColor(self.cores.vermelho)
        if self._baixo:
            v = v.darker(125)
        p.setPen(Qt.NoPen)
        p.setBrush(v)
        if self.gravando:
            q = QRectF(0, 0, r.width() * 0.42, r.width() * 0.42)
            q.moveCenter(r.center())
            p.drawRoundedRect(q, 5, 5)
        else:
            p.drawEllipse(r.adjusted(5.5, 5.5, -5.5, -5.5))

    def mousePressEvent(self, e):
        self._baixo = True
        self.update()

    def mouseReleaseEvent(self, e):
        self._baixo = False
        self.update()
        if self.rect().contains(e.pos()):
            self.clicado.emit()


class BotaoRedondo(QWidget):
    """Tocar/pausar e ±15 s (só o símbolo grande) e o Pausar/Retomar vermelho da gravação."""
    clicado = pyqtSignal()

    def __init__(self, nome, dica, tam=40, sim=26, pai=None):
        super().__init__(pai)
        self.nome, self.sim = nome, sim
        self.cores = Cores(False)
        self.vermelho = False
        self._baixo = False
        self.setFixedSize(tam, tam)
        self.setToolTip(dica)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.cores
        cor = QColor(c.vermelho if self.vermelho else c.texto)
        if not self.isEnabled():
            cor = QColor(c.fraco)
        elif self._baixo:
            cor.setAlpha(140)
        if self.vermelho:
            r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
            p.setPen(QPen(c.anel, 3))
            p.drawEllipse(r)
            if self.nome == 'gravar':
                p.setPen(Qt.NoPen)
                p.setBrush(cor)
                p.drawEllipse(r.adjusted(6, 6, -6, -6))
                return
        r = QRectF(0, 0, self.sim, self.sim)
        r.moveCenter(QRectF(self.rect()).center())
        simbolo(p, self.nome, r, cor, 1.9)

    def mousePressEvent(self, e):
        self._baixo = True
        self.update()

    def mouseReleaseEvent(self, e):
        self._baixo = False
        self.update()
        if self.isEnabled() and self.rect().contains(e.pos()):
            self.clicado.emit()


class Chave(QWidget):
    """Interruptor do macOS (azul ligado)."""
    mudou = pyqtSignal(bool)

    def __init__(self, ligado=False, pai=None):
        super().__init__(pai)
        self.ligado = ligado
        self.cores = Cores(False)
        self.setFixedSize(34, 20)
        self.setCursor(Qt.PointingHandCursor)

    def definir(self, v):
        self.ligado = bool(v)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(Qt.NoPen)
        p.setBrush(AZUL if self.ligado else self.cores.trilho)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 4
        x = r.right() - d - 2 if self.ligado else r.left() + 2
        p.setBrush(QColor('white'))
        p.drawEllipse(QRectF(x, r.top() + 2, d, d))

    def mouseReleaseEvent(self, e):
        if self.rect().contains(e.pos()):
            self.definir(not self.ligado)
            self.mudou.emit(self.ligado)


# ---------------------------------------------------------------- forma de onda
def _max_bins(picos, a, b):
    a, b = max(0, int(a)), min(len(picos), int(math.ceil(b)))
    if b <= a:
        return -1 if a >= len(picos) else (picos[a] if a < len(picos) else -1)
    return max(picos[a:b])


class Onda(QWidget):
    """A forma de onda grande: régua de tempo em cima, agulha fixa no meio e a onda correndo por baixo.
    Arrastar move a agulha. Gravando, as barras saem vermelhas; ao editar, o trecho escolhido fica amarelo."""
    buscar = pyqtSignal(float)
    PX_SEG = 80.0
    PASSO = 3.0

    def __init__(self, pai=None):
        super().__init__(pai)
        self.cores = Cores(False)
        self.picos, self.dur, self.pos = [], 0.0, 0.0
        self.modo = 'tocar'
        self.sel = None
        self._arrasto = None
        self.setMinimumHeight(150)
        self.setCursor(Qt.OpenHandCursor)

    def definir(self, picos, dur, pos=0.0):
        self.picos, self.dur, self.pos = list(picos or []), float(dur or 0.0), float(pos or 0.0)
        self.update()

    def mover(self, pos):
        self.pos = max(0.0, min(self.dur, pos))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.cores
        W, H = self.width(), self.height()
        regua = 26
        cx = W / 2.0
        meio = regua + (H - regua) / 2.0
        alt = (H - regua) / 2.0 - 10
        t0 = self.pos - cx / self.PX_SEG
        t1 = self.pos + cx / self.PX_SEG
        # régua: marcas a cada 0,25 s e rótulo a cada segundo
        p.setFont(fonte(10.5))
        k = math.floor(t0 * 4)
        while k / 4.0 <= t1:
            t = k / 4.0
            if t >= 0:
                x = cx + (t - self.pos) * self.PX_SEG
                inteiro = k % 4 == 0
                p.setPen(QPen(c.sub if inteiro else c.fraco, 1))
                p.drawLine(QPointF(x, regua - (8 if inteiro else 4)), QPointF(x, regua - 1))
                if inteiro and x + 36 < W:
                    s = int(t)
                    p.drawText(QRectF(x + 3, 2, 50, 14), Qt.AlignLeft | Qt.AlignVCenter,
                               f'{s // 60:02d}:{s % 60:02d}')
            k += 1
        p.setPen(QPen(c.linha, 1))
        p.drawLine(QPointF(0, regua), QPointF(W, regua))
        # trecho escolhido (Cortar)
        if self.sel and self.modo == 'editar':
            a = cx + (self.sel[0] - self.pos) * self.PX_SEG
            b = cx + (self.sel[1] - self.pos) * self.PX_SEG
            cor = QColor(AMARELO)
            cor.setAlpha(30 if c.escuro else 38)
            p.fillRect(QRectF(a, regua, b - a, H - regua), cor)
        # linha do meio e barras
        p.setPen(QPen(c.linha, 1))
        p.drawLine(QPointF(0, meio), QPointF(W, meio))
        gravando = self.modo == 'gravar'
        por_px = D.BINS_POR_SEG / self.PX_SEG
        x = cx - math.floor(cx / self.PASSO) * self.PASSO
        # alinha as barras ao tempo (não "tremem" ao correr)
        x -= (self.pos * self.PX_SEG) % self.PASSO
        larg = 1.8
        while x < W + self.PASSO:
            t = self.pos + (x - cx) / self.PX_SEG
            if 0 <= t <= self.dur:
                b0 = t * D.BINS_POR_SEG
                v = _max_bins(self.picos, b0, b0 + self.PASSO * por_px)
                if v >= 0:
                    h = max(1.2, v / 255.0 * alt)
                    if gravando:
                        cor = c.vermelho
                    else:
                        cor = c.onda_tocada if t < self.pos else c.onda
                    p.setPen(QPen(cor, larg, Qt.SolidLine, Qt.RoundCap))
                    p.drawLine(QPointF(x, meio - h), QPointF(x, meio + h))
            x += self.PASSO
        # agulha
        cor = c.vermelho if gravando else AZUL
        p.setPen(QPen(cor, 1.6))
        p.drawLine(QPointF(cx, regua - 2), QPointF(cx, H - 6))
        p.setPen(Qt.NoPen)
        p.setBrush(cor)
        p.drawEllipse(QPointF(cx, regua - 2), 4, 4)
        p.drawEllipse(QPointF(cx, H - 6), 4, 4)

    def mousePressEvent(self, e):
        if self.modo != 'gravar' and self.dur > 0:
            self._arrasto = (e.x(), self.pos)
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._arrasto:
            x, pos = self._arrasto
            self.mover(pos - (e.x() - x) / self.PX_SEG)
            self.buscar.emit(self.pos)

    def mouseReleaseEvent(self, e):
        if self._arrasto:
            x, _pos = self._arrasto
            if abs(e.x() - x) < 3:       # clique: leva a agulha até ali
                self.mover(self.pos + (e.x() - self.width() / 2.0) / self.PX_SEG)
                self.buscar.emit(self.pos)
        self._arrasto = None
        self.setCursor(Qt.OpenHandCursor)

    def wheelEvent(self, e):
        if self.modo == 'gravar' or self.dur <= 0:
            return
        d = e.angleDelta()
        passo = (d.x() or d.y()) / 120.0 * 0.5
        self.mover(self.pos - passo)
        self.buscar.emit(self.pos)


class Visao(QWidget):
    """A gravação inteira numa faixa (modo Editar). No Cortar, alças amarelas escolhem o trecho."""
    buscar = pyqtSignal(float)
    selecao = pyqtSignal(float, float)

    def __init__(self, pai=None):
        super().__init__(pai)
        self.cores = Cores(False)
        self.picos, self.dur, self.pos = [], 0.0, 0.0
        self.sel = None
        self._alca = None
        self.setFixedHeight(64)
        self.setCursor(Qt.PointingHandCursor)

    def definir(self, picos, dur):
        self.picos, self.dur = list(picos or []), float(dur or 0.0)
        self.update()

    def _x(self, t):
        return 14 + (self.width() - 28) * (t / self.dur if self.dur else 0)

    def _t(self, x):
        return max(0.0, min(self.dur, (x - 14) / max(1, self.width() - 28) * self.dur))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = self.cores
        W, H = self.width(), self.height()
        caixa = QRectF(14, 6, W - 28, H - 12)
        p.setPen(Qt.NoPen)
        p.setBrush(c.cartao)
        p.drawRoundedRect(caixa, 6, 6)
        n = max(1, int(caixa.width() / 3))
        meio = caixa.center().y()
        alt = caixa.height() / 2 - 5
        for k in range(n):
            t = self.dur * k / n
            b0 = len(self.picos) * k / n
            v = _max_bins(self.picos, b0, len(self.picos) * (k + 1) / n)
            if v < 0:
                continue
            h = max(1.0, v / 255.0 * alt)
            dentro = not self.sel or self.sel[0] <= t <= self.sel[1]
            cor = QColor(c.onda_tocada if t < self.pos else c.onda)
            if not dentro:
                cor.setAlpha(70)
            p.setPen(QPen(cor, 1.6, Qt.SolidLine, Qt.RoundCap))
            x = caixa.left() + 1.5 + k * 3
            p.drawLine(QPointF(x, meio - h), QPointF(x, meio + h))
        if self.sel:
            a, b = self._x(self.sel[0]), self._x(self.sel[1])
            p.setPen(QPen(AMARELO, 3))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(a, 4.5, max(4, b - a), H - 9), 5, 5)
            p.setPen(Qt.NoPen)
            p.setBrush(AMARELO)
            for x in (a, b):
                ret = QRectF(x - 5, 3, 10, H - 6)
                p.drawRoundedRect(ret, 4, 4)
                p.setPen(QPen(QColor(0, 0, 0, 110), 1.4, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(x - 1.5, H / 2 - 7), QPointF(x - 1.5, H / 2 + 7))
                p.drawLine(QPointF(x + 1.5, H / 2 - 7), QPointF(x + 1.5, H / 2 + 7))
                p.setPen(Qt.NoPen)
        x = self._x(self.pos)
        p.setPen(QPen(AZUL, 2))
        p.drawLine(QPointF(x, 2), QPointF(x, H - 2))

    def mousePressEvent(self, e):
        self._alca = None
        if self.sel:
            a, b = self._x(self.sel[0]), self._x(self.sel[1])
            if abs(e.x() - a) <= 12 or abs(e.x() - b) <= 12:
                self._alca = 0 if abs(e.x() - a) < abs(e.x() - b) else 1
                return
        self.buscar.emit(self._t(e.x()))

    def mouseMoveEvent(self, e):
        t = self._t(e.x())
        if self._alca is None:
            if e.buttons():
                self.buscar.emit(t)
            return
        a, b = self.sel
        minimo = min(0.1, self.dur / 2)
        if self._alca == 0:
            a = min(t, b - minimo)
        else:
            b = max(t, a + minimo)
        self.sel = (max(0.0, a), min(self.dur, b))
        self.update()
        self.selecao.emit(*self.sel)

    def mouseReleaseEvent(self, e):
        self._alca = None


class Tempo(QWidget):
    """O tempo grande (00:07,42), com dígitos de largura fixa para não "dançar"."""

    def __init__(self, pai=None):
        super().__init__(pai)
        self.cores = Cores(False)
        self.txt = D.fmt_preciso(0)
        self.vermelho = False
        self.setFixedHeight(52)

    def definir(self, seg):
        t = D.fmt_preciso(seg)
        if t != self.txt:
            self.txt = t
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = fonte(34, QFont.Light)
        p.setFont(f)
        p.setPen(self.cores.vermelho if self.vermelho else self.cores.texto)
        fm = QFontMetricsF(f)
        w0 = fm.horizontalAdvance('0')
        larg = sum(w0 if ch.isdigit() else fm.horizontalAdvance(ch) for ch in self.txt)
        x = (self.width() - larg) / 2
        for ch in self.txt:
            w = w0 if ch.isdigit() else fm.horizontalAdvance(ch)
            p.drawText(QRectF(x, 0, w, self.height()), Qt.AlignCenter, ch)
            x += w


# ---------------------------------------------------------------- som
class Tocador(QObject):
    """QMediaPlayer (GStreamer, o mesmo motor da Música) atrás de uma interface pequena; os testes trocam."""
    tocando = pyqtSignal(bool)
    terminou = pyqtSignal()
    erro = pyqtSignal(str)

    def __init__(self, pai=None):
        super().__init__(pai)
        self.p = None
        try:
            from PyQt5.QtMultimedia import QMediaContent, QMediaPlayer
        except ImportError:
            return
        self._mc = QMediaContent
        self.p = QMediaPlayer(self)
        self.p.setNotifyInterval(30)
        self.p.stateChanged.connect(lambda s: self.tocando.emit(s == QMediaPlayer.PlayingState))
        self.p.mediaStatusChanged.connect(lambda s: self.terminou.emit() if s == QMediaPlayer.EndOfMedia else None)
        self.p.error.connect(lambda *_: self.erro.emit(self.p.errorString()))

    def abrir(self, caminho):
        if self.p:
            self.p.setMedia(self._mc(QUrl.fromLocalFile(caminho)) if caminho else self._mc())

    def tocar(self):
        if self.p:
            self.p.play()

    def pausar(self):
        if self.p:
            self.p.pause()

    def parar(self):
        if self.p:
            self.p.stop()

    def ir(self, seg):
        if self.p:
            self.p.setPosition(int(max(0, seg) * 1000))

    def posicao(self):
        return self.p.position() / 1000.0 if self.p else 0.0

    def velocidade(self, v):
        if self.p:
            self.p.setPlaybackRate(float(v))


class FonteMicrofone(QObject):
    """Lê o microfone pelo pw-record (ou parec/ffmpeg/arecord) como PCM s16 mono 48 kHz."""
    dados = pyqtSignal(bytes)
    erro = pyqtSignal(str)

    def __init__(self, pai=None):
        super().__init__(pai)
        self.proc = None

    def iniciar(self):
        cmd = D.cmd_captura()
        if not cmd:
            self.erro.emit('sem-programa')
            return False
        self.proc = QProcess(self)
        self.proc.setReadChannel(QProcess.StandardOutput)
        self.proc.readyReadStandardOutput.connect(lambda: self.dados.emit(bytes(self.proc.readAllStandardOutput())))
        self.proc.finished.connect(self._fim)
        self.proc.start(cmd[0], cmd[1:])
        return True

    def _fim(self, codigo, _estado):
        if self.proc is not None:
            self.erro.emit(f'o programa de gravação parou (código {codigo})')

    def parar(self):
        p, self.proc = self.proc, None
        if p and p.state() != QProcess.NotRunning:
            p.readyReadStandardOutput.disconnect()
            p.terminate()
            if not p.waitForFinished(1500):
                p.kill()
                p.waitForFinished(1000)


class FonteFalsa(QObject):
    """Microfone de mentira (testes e capturas): fala sintética, sem tocar em áudio de verdade."""
    dados = pyqtSignal(bytes)
    erro = pyqtSignal(str)

    def __init__(self, pai=None, semente=7):
        super().__init__(pai)
        self.ger = D.FalaSintetica(semente)
        self.t = QTimer(self, interval=50)
        self.t.timeout.connect(lambda: self.dados.emit(self.ger.ler(D.TAXA // 20)))

    def iniciar(self):
        self.t.start()
        return True

    def parar(self):
        self.t.stop()


def fonte_padrao():
    return FonteFalsa if os.environ.get('POMAR_GRAVADOR_FONTE') == 'falsa' else FonteMicrofone


class Sessao(QObject):
    """Uma gravação em andamento: escreve o WAV, calcula a onda ao vivo e vigia o microfone."""
    picos = pyqtSignal(list)
    falhou = pyqtSignal(str)

    def __init__(self, wav, classe_fonte, pai=None):
        super().__init__(pai)
        self.esc = D.EscritorWav(wav)
        self.pausada = False
        self.recebeu = False
        self.fonte = classe_fonte(self)
        self.fonte.dados.connect(self._dados)
        self.fonte.erro.connect(self._erro)
        self.vigia = QTimer(self, singleShot=True, interval=int(os.environ.get('POMAR_GRAVADOR_ESPERA', '4000')))
        self.vigia.timeout.connect(lambda: None if self.recebeu else self._erro('sem-dados'))

    def iniciar(self):
        ok = self.fonte.iniciar()
        if ok:
            self.vigia.start()
        return ok

    def _dados(self, b):
        self.recebeu = True
        if not self.pausada and b:
            novos = self.esc.escrever(b)
            if novos:
                self.picos.emit(novos)

    def _erro(self, msg):
        self.fonte.parar()
        self.falhou.emit(msg)

    def segundos(self):
        return self.esc.segundos()

    def concluir(self):
        self.vigia.stop()
        self.fonte.parar()
        self.esc.fechar()
        return self.esc.caminho, self.esc.picos, self.esc.segundos()


# ---------------------------------------------------------------- listas
class DelegadoLateral(QStyledItemDelegate):
    def __init__(self, janela):
        super().__init__(janela)
        self.j = janela

    def sizeHint(self, op, ix):
        return QSize(100, 26 if ix.data(PAPEL_ID) == 'titulo' else 30)

    def paint(self, p, op, ix):
        from PyQt5.QtWidgets import QStyle
        c = self.j.cores
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(op.rect)
        ident = ix.data(PAPEL_ID)
        if ident == 'titulo':
            p.setPen(c.sub)
            p.setFont(fonte(11, QFont.DemiBold))
            p.drawText(r.adjusted(12, 6, -8, 0), Qt.AlignLeft | Qt.AlignVCenter, ix.data(Qt.DisplayRole))
            p.restore()
            return
        if op.state & QStyle.State_Selected:
            p.setPen(Qt.NoPen)
            p.setBrush(c.sel if not c.escuro else QColor(255, 255, 255, 30))
            p.drawRoundedRect(r.adjusted(8, 1, -8, -1), 6, 6)
        elif ix.data(Qt.UserRole + 5):          # alvo de arrastar
            p.setPen(QPen(AZUL, 2))
            p.drawRoundedRect(r.adjusted(9, 2, -9, -2), 6, 6)
        nome = {'todas': 'onda', 'favoritas': 'coracao', 'apagadas': 'lixo'}.get(ident, 'pasta')
        simbolo(p, nome, QRectF(r.left() + 18, r.center().y() - 8, 16, 16), AZUL, 1.5)
        p.setPen(c.texto)
        p.setFont(fonte(13))
        p.drawText(r.adjusted(44, 0, -10, 0), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetricsF(fonte(13)).elidedText(ix.data(Qt.DisplayRole), Qt.ElideRight, r.width() - 56))
        p.restore()


class Lateral(QListWidget):
    """Barra lateral; aceita gravações arrastadas para as pastas."""
    soltou = pyqtSignal(list, object)

    def __init__(self, pai=None):
        super().__init__(pai)
        self.setAcceptDrops(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setDragDropMode(QAbstractItemView.DropOnly)
        self._alvo = None

    def _item_alvo(self, pos):
        it = self.itemAt(pos)
        ident = it.data(PAPEL_ID) if it else None
        return it if ident and ident not in ('titulo', 'apagadas', 'favoritas') else None

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME_INTERNO):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        it = self._item_alvo(e.pos())
        if self._alvo is not it:
            if self._alvo:
                self._alvo.setData(Qt.UserRole + 5, False)
            self._alvo = it
            if it:
                it.setData(Qt.UserRole + 5, True)
        e.setAccepted(bool(it))
        if it:
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        if self._alvo:
            self._alvo.setData(Qt.UserRole + 5, False)
        self._alvo = None

    def dropEvent(self, e):
        it = self._item_alvo(e.pos())
        self.dragLeaveEvent(e)
        if it and e.mimeData().hasFormat(MIME_INTERNO):
            ids = bytes(e.mimeData().data(MIME_INTERNO)).decode().split()
            pasta = it.data(PAPEL_ID)
            self.soltou.emit(ids, None if pasta == 'todas' else pasta)
            e.acceptProposedAction()


class DelegadoLista(QStyledItemDelegate):
    """Linha da lista: título em negrito; embaixo a data (ou "N dias") e a duração; renomear no próprio título."""

    def __init__(self, janela):
        super().__init__(janela)
        self.j = janela

    def sizeHint(self, op, ix):
        return QSize(200, 60)

    def _ret_titulo(self, r):
        return QRectF(r).adjusted(20, 9, -16, -r.height() + 30)

    def paint(self, p, op, ix):
        from PyQt5.QtWidgets import QStyle
        c = self.j.cores
        g = ix.data(PAPEL_G) or {}
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(op.rect)
        sel = bool(op.state & QStyle.State_Selected)
        if sel:
            p.setPen(Qt.NoPen)
            p.setBrush(c.sel)
            p.drawRoundedRect(r.adjusted(8, 1, -8, -1), 8, 8)
        elif ix.row() > 0:
            p.setPen(QPen(c.linha, 1))
            p.drawLine(QPointF(r.left() + 20, r.top() + 0.5), QPointF(r.right() - 16, r.top() + 0.5))
        p.setPen(c.texto)
        f = fonte(13, QFont.DemiBold)
        p.setFont(f)
        tit = self._ret_titulo(r)
        gravando = g.get('id') == getattr(self.j, 'id_gravando', None)
        texto = QFontMetricsF(f).elidedText(g.get('titulo', ''), Qt.ElideRight, tit.width() - (20 if gravando else 0))
        p.drawText(tit, Qt.AlignLeft | Qt.AlignVCenter, texto)
        if g.get('favorita') and not g.get('apagada'):
            w = QFontMetricsF(f).horizontalAdvance(texto)
            simbolo(p, 'coracao', QRectF(tit.left() + w + 6, tit.center().y() - 6, 12, 12), c.vermelho, 1.3)
        p.setFont(fonte(12))
        p.setPen(c.sub)
        baixo = QRectF(r).adjusted(20, 31, -16, -8)
        if g.get('apagada'):
            n = self.j.indice.dias_restantes(g)
            esq = f'{n} dia' if n == 1 else f'{n} dias'
        else:
            esq = D.fmt_data_lista(g.get('criada'))
        p.drawText(baixo, Qt.AlignLeft | Qt.AlignVCenter, esq)
        if gravando:
            p.setPen(c.vermelho)
            p.drawText(baixo, Qt.AlignRight | Qt.AlignVCenter, D.fmt_lista(self.j.sessao.segundos()
                                                                           if self.j.sessao else 0))
            p.setPen(Qt.NoPen)
            p.setBrush(c.vermelho)
            p.drawEllipse(QPointF(tit.right() - 4, tit.center().y()), 4, 4)
        else:
            p.drawText(baixo, Qt.AlignRight | Qt.AlignVCenter, D.fmt_lista(g.get('duracao')))
        p.restore()

    def createEditor(self, pai, op, ix):
        e = QLineEdit(pai)
        e.setObjectName('renomear')
        e.setFont(fonte(13, QFont.DemiBold))
        return e

    def updateEditorGeometry(self, editor, op, ix):
        editor.setGeometry(self._ret_titulo(QRectF(op.rect)).adjusted(-4, -2, 4, 2).toRect())

    def setEditorData(self, editor, ix):
        editor.setText(ix.data(Qt.DisplayRole))
        editor.selectAll()

    def setModelData(self, editor, modelo, ix):
        t = editor.text().strip()
        if t:
            modelo.setData(ix, t, Qt.DisplayRole)


class Lista(QListWidget):
    """A lista de gravações. Arrastar uma gravação para fora leva uma cópia com o nome dela."""
    soltou_arquivos = pyqtSignal(list)

    def __init__(self, janela):
        super().__init__(janela)
        self.j = janela
        self.setFrameShape(QFrame.NoFrame)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.CopyAction)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setSelectionMode(QAbstractItemView.SingleSelection)

    def mimeData(self, itens):
        m = QMimeData()
        ids = [it.data(PAPEL_ID) for it in itens]
        m.setData(MIME_INTERNO, ' '.join(ids).encode())
        urls = [QUrl.fromLocalFile(c) for c in (self.j.copia_para_arrastar(i) for i in ids) if c]
        m.setUrls(urls)
        return m

    def mimeTypes(self):
        return [MIME_INTERNO, 'text/uri-list']

    def supportedDragActions(self):
        return Qt.CopyAction

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and not e.mimeData().hasFormat(MIME_INTERNO):
            e.acceptProposedAction()
        elif e.mimeData().hasFormat(MIME_INTERNO):
            e.ignore()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls() and not e.mimeData().hasFormat(MIME_INTERNO):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dropEvent(self, e):
        if e.mimeData().hasUrls() and not e.mimeData().hasFormat(MIME_INTERNO):
            self.soltou_arquivos.emit([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
            e.acceptProposedAction()


class TituloEditavel(QStackedWidget):
    """Título grande do detalhe: duplo clique renomeia."""
    renomeado = pyqtSignal(str)

    def __init__(self, pai=None):
        super().__init__(pai)
        self.rot = QLabel()
        self.rot.setObjectName('titulo')
        self.rot.setTextInteractionFlags(Qt.NoTextInteraction)
        self.ed = QLineEdit()
        self.ed.setObjectName('tituloEd')
        self.addWidget(self.rot)
        self.addWidget(self.ed)
        self.setFixedHeight(34)
        self.editavel = True
        self.ed.returnPressed.connect(self._fim)
        self.ed.editingFinished.connect(self._fim)

    def definir(self, t):
        self.rot.setText(t)
        self.setCurrentWidget(self.rot)

    def editar(self):
        if not self.editavel:
            return
        self.ed.setText(self.rot.text())
        self.setCurrentWidget(self.ed)
        self.ed.setFocus()
        self.ed.selectAll()

    def _fim(self):
        if self.currentWidget() is self.ed:
            t = self.ed.text().strip()
            self.setCurrentWidget(self.rot)
            if t and t != self.rot.text():
                self.rot.setText(t)
                self.renomeado.emit(t)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.currentWidget() is self.ed:
            self.setCurrentWidget(self.rot)
            return
        super().keyPressEvent(e)

    def mouseDoubleClickEvent(self, e):
        self.editar()


class PainelAjustes(QFrame):
    """O balão de ajustes da reprodução: velocidade, Pular Silêncio e Melhorar Gravação."""
    velocidade = pyqtSignal(float)
    pular = pyqtSignal(bool)
    melhorar = pyqtSignal(bool)

    def __init__(self, pai=None):
        super().__init__(pai, Qt.Popup)
        self.setObjectName('ajustes')
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(300)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(10)
        t = QLabel('Velocidade de Reprodução')
        t.setObjectName('cab')
        v.addWidget(t)
        h = QHBoxLayout()
        self.lento, self.rapido = QLabel('0,5×'), QLabel('2×')
        self.s = QSlider(Qt.Horizontal)
        self.s.setRange(50, 200)
        self.s.setSingleStep(5)
        self.s.setPageStep(25)
        self.s.setValue(100)
        self.s.valueChanged.connect(self._vel)
        self.rot_vel = QLabel('1×')
        self.rot_vel.setObjectName('vel')
        self.rot_vel.setFixedWidth(38)
        self.rot_vel.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        for w in (self.lento, self.s, self.rapido, self.rot_vel):
            h.addWidget(w)
        v.addLayout(h)
        linha = QFrame()
        linha.setObjectName('sep')
        linha.setFixedHeight(1)
        v.addWidget(linha)
        self.c_pular, self.c_melhorar = Chave(), Chave()
        for texto, ch, sinal in (('Pular Silêncio', self.c_pular, self.pular),
                                 ('Melhorar Gravação', self.c_melhorar, self.melhorar)):
            h = QHBoxLayout()
            r = QLabel(texto)
            r.setObjectName('item')
            h.addWidget(r, 1)
            h.addWidget(ch)
            ch.mudou.connect(sinal.emit)
            v.addLayout(h)

    def _vel(self, n):
        n = int(round(n / 5.0) * 5)
        r = n / 100.0
        self.rot_vel.setText(f'{r:g}×'.replace('.', ','))
        self.velocidade.emit(r)

    def definir(self, vel, pular, melhorar, cores):
        self.s.blockSignals(True)
        self.s.setValue(int(round(vel * 100)))
        self.s.blockSignals(False)
        self.rot_vel.setText(f'{vel:g}×'.replace('.', ','))
        for ch in (self.c_pular, self.c_melhorar):
            ch.cores = cores
        self.c_pular.definir(pular)
        self.c_melhorar.definir(melhorar)


# ---------------------------------------------------------------- janela
class Gravador(QMainWindow):
    def __init__(self, tocador=None, classe_fonte=None):
        super().__init__()
        self.setWindowTitle(nome_app())
        self.setObjectName('janela')
        self.indice = D.Indice()
        self.indice.limpar_expiradas()
        self.cfg = self._ler_cfg()
        self.escuro = None
        self.cores = Cores(tema_escuro())
        self.tocador = tocador or Tocador(self)
        self.classe_fonte = classe_fonte or fonte_padrao()
        self.onde = 'todas'
        self.atual = None              # id da gravação no detalhe
        self.sessao = None             # gravação em andamento
        self.id_gravando = None
        self.modo_sessao = None        # 'nova' | 'substituir'
        self.subst_em = 0.0
        self.picos_vivos = []
        self.picos = []
        self.dur = 0.0
        self.tocando = False
        self.editando = False
        self.backup = None
        self.silencios = []
        self.trabalhos = {}            # id → QProcess (codificar/melhorar)
        self.avisos = []               # mensagens mostradas (os testes leem)
        self._montar()
        self._menus()
        self.tocador.tocando.connect(self._tocando)
        self.tocador.terminou.connect(self._terminou)
        self.relogio = QTimer(self, interval=33)
        self.relogio.timeout.connect(self._tique)
        self.limpeza = QTimer(self, interval=3600 * 1000)
        self.limpeza.timeout.connect(self._limpar)
        self.limpeza.start()
        self.resize(1040, 640)
        self.setMinimumSize(760, 460)
        self._aparencia()
        self.encher_lateral()
        self.escolher_lugar('todas')
        self.vigia = QFileSystemWatcher(self)
        self._vigiar()
        self.vigia.fileChanged.connect(lambda *_: (self._vigiar(), QTimer.singleShot(150, self._aparencia)))
        self.vigia.directoryChanged.connect(lambda *_: (self._vigiar(), QTimer.singleShot(150, self._aparencia)))

    # ---------- configuração
    def _ler_cfg(self):
        try:
            with open(ARQ_CFG) as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        d.setdefault('velocidade', 1.0)
        d.setdefault('pular', False)
        d.setdefault('lateral', True)
        return d

    def _gravar_cfg(self):
        try:
            os.makedirs(CFG_DIR, exist_ok=True)
            with open(ARQ_CFG + '.tmp', 'w') as f:
                json.dump(self.cfg, f)
            os.replace(ARQ_CFG + '.tmp', ARQ_CFG)
        except OSError:
            pass

    def _vigiar(self):
        for p in (APARENCIA, os.path.dirname(APARENCIA)):
            if os.path.exists(p) and p not in self.vigia.files() + self.vigia.directories():
                self.vigia.addPath(p)

    # ---------- montagem
    def _cabecalho(self, nome):
        w = QWidget()
        w.setObjectName(nome)
        w.setAttribute(Qt.WA_StyledBackground, True)
        w.setFixedHeight(52)
        h = QHBoxLayout(w)
        h.setContentsMargins(12, 8, 12, 8)
        h.setSpacing(4)
        return w, h

    def _montar(self):
        self.sp = QSplitter(Qt.Horizontal)
        self.sp.setHandleWidth(1)
        self.sp.setChildrenCollapsible(False)
        self.setCentralWidget(self.sp)
        # barra lateral
        lat = QWidget()
        lat.setObjectName('lateral')
        lat.setAttribute(Qt.WA_StyledBackground, True)
        vl = QVBoxLayout(lat)
        vl.setContentsMargins(0, 0, 0, 8)
        vl.setSpacing(0)
        cab, h = self._cabecalho('cabLateral')
        h.addStretch(1)
        self.b_lateral = Botao('lateral', 'Ocultar a Barra Lateral (⌃⌘S)', self.alternar_lateral)
        h.addWidget(self.b_lateral)
        vl.addWidget(cab)
        self.lateral = Lateral()
        self.lateral.setObjectName('lugares')
        self.lateral.setItemDelegate(DelegadoLateral(self))
        self.lateral.currentItemChanged.connect(self._lugar_mudou)
        self.lateral.soltou.connect(self._mover_para)
        self.lateral.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lateral.customContextMenuRequested.connect(self._menu_lateral)
        self.lateral.itemDoubleClicked.connect(self._renomear_pasta_item)
        vl.addWidget(self.lateral, 1)
        bn = QPushButton('  Nova Pasta')
        bn.setObjectName('novapasta')
        bn.setFlat(True)
        bn.setCursor(Qt.PointingHandCursor)
        bn.clicked.connect(self.nova_pasta)
        bn.setIconSize(QSize(16, 16))
        self.b_nova_pasta = bn
        vl.addWidget(bn, 0, Qt.AlignLeft)
        self.sp.addWidget(lat)
        self.w_lateral = lat
        # lista
        col = QWidget()
        col.setObjectName('coluna')
        col.setAttribute(Qt.WA_StyledBackground, True)
        vc = QVBoxLayout(col)
        vc.setContentsMargins(0, 0, 0, 0)
        vc.setSpacing(0)
        cab, h = self._cabecalho('cabLista')
        self.b_mostrar_lateral = Botao('lateral', 'Mostrar a Barra Lateral (⌃⌘S)', self.alternar_lateral)
        self.b_mostrar_lateral.hide()
        h.addWidget(self.b_mostrar_lateral)
        self.busca = QLineEdit()
        self.busca.setObjectName('busca')
        self.busca.setPlaceholderText('Buscar')
        self.busca.setClearButtonEnabled(True)
        self.busca.textChanged.connect(lambda *_: self.encher_lista())
        h.addWidget(self.busca, 1)
        vc.addWidget(cab)
        self.barra_apagadas = QWidget()
        hb = QHBoxLayout(self.barra_apagadas)
        hb.setContentsMargins(16, 0, 16, 6)
        self.b_recuperar_tudo = BotaoTexto('Recuperar Tudo', self.recuperar_tudo)
        self.b_apagar_tudo = BotaoTexto('Apagar Tudo', self.apagar_tudo)
        hb.addWidget(self.b_recuperar_tudo)
        hb.addStretch(1)
        hb.addWidget(self.b_apagar_tudo)
        vc.addWidget(self.barra_apagadas)
        self.lista = Lista(self)
        self.lista.setObjectName('gravacoes')
        self.delegado = DelegadoLista(self)
        self.lista.setItemDelegate(self.delegado)
        self.lista.currentItemChanged.connect(self._item_mudou)
        self.lista.itemDoubleClicked.connect(self.renomear_na_lista)
        self.lista.itemChanged.connect(self._item_editado)
        self.lista.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lista.customContextMenuRequested.connect(self._menu_lista)
        self.lista.soltou_arquivos.connect(self.importar)
        vc.addWidget(self.lista, 1)
        self.vazio_lista = QLabel('')
        self.vazio_lista.setObjectName('vazioLista')
        self.vazio_lista.setAlignment(Qt.AlignCenter)
        self.vazio_lista.setWordWrap(True)
        vc.addWidget(self.vazio_lista, 1)
        rod = QWidget()
        rod.setObjectName('rodape')
        rod.setAttribute(Qt.WA_StyledBackground, True)
        hr = QHBoxLayout(rod)
        hr.setContentsMargins(0, 12, 0, 14)
        self.b_gravar = BotaoGravar()
        self.b_gravar.clicado.connect(self._botao_gravar)
        hr.addStretch(1)
        hr.addWidget(self.b_gravar)
        hr.addStretch(1)
        vc.addWidget(rod)
        self.sp.addWidget(col)
        # detalhe
        det = QWidget()
        det.setObjectName('detalhe')
        det.setAttribute(Qt.WA_StyledBackground, True)
        vd = QVBoxLayout(det)
        vd.setContentsMargins(0, 0, 0, 0)
        vd.setSpacing(0)
        cab, h = self._cabecalho('cabDetalhe')
        h.addStretch(1)
        self.b_melhorar = Botao('varinha', 'Melhorar Gravação', self.alternar_melhorar)
        self.b_editar = BotaoTexto('Editar', self.entrar_edicao)
        self.b_compartilhar = Botao('compartilhar', 'Compartilhar')
        self.b_compartilhar.setPopupMode(QToolButton.InstantPopup)
        self.menu_compartilhar = QMenu(self)
        self.b_compartilhar.setMenu(self.menu_compartilhar)
        self.menu_compartilhar.aboutToShow.connect(self._encher_compartilhar)
        self.b_apagar = Botao('lixo', 'Apagar (⌘⌫)', self.apagar_atual)
        self.b_recuperar = BotaoTexto('Recuperar', self.recuperar_atual)
        self.b_cancelar = BotaoTexto('Cancelar', self.cancelar_edicao)
        self.b_concluir_ed = BotaoTexto('Concluído', self.concluir_edicao, principal=True)
        for b in (self.b_melhorar, self.b_editar, self.b_compartilhar, self.b_apagar, self.b_recuperar,
                  self.b_cancelar, self.b_concluir_ed):
            h.addWidget(b)
        vd.addWidget(cab)
        self.pilha = QStackedWidget()
        vd.addWidget(self.pilha, 1)
        self.vazio = QLabel('Nenhuma gravação')
        self.vazio.setObjectName('vazio')
        self.vazio.setAlignment(Qt.AlignCenter)
        self.pilha.addWidget(self.vazio)
        corpo = QWidget()
        vb = QVBoxLayout(corpo)
        vb.setContentsMargins(28, 6, 28, 18)
        vb.setSpacing(2)
        self.aviso = QLabel('')
        self.aviso.setObjectName('aviso')
        self.aviso.setAlignment(Qt.AlignCenter)
        self.aviso.setWordWrap(True)
        self.aviso.hide()
        vb.addWidget(self.aviso)
        self.titulo = TituloEditavel()
        self.titulo.renomeado.connect(lambda t: self.renomear(self.atual, t))
        vb.addWidget(self.titulo)
        self.data = QLabel('')
        self.data.setObjectName('data')
        vb.addWidget(self.data)
        vb.addSpacing(14)
        self.onda = Onda()
        self.onda.buscar.connect(self.buscar)
        vb.addWidget(self.onda, 1)
        self.visao = Visao()
        self.visao.buscar.connect(self.buscar)
        self.visao.selecao.connect(self._selecao)
        self.visao.hide()
        vb.addWidget(self.visao)
        vb.addSpacing(6)
        self.tempo = Tempo()
        vb.addWidget(self.tempo)
        vb.addSpacing(4)
        vb.addWidget(self._controles())
        self.pilha.addWidget(corpo)
        self.corpo = corpo
        self.sp.addWidget(det)
        self.sp.setStretchFactor(0, 0)
        self.sp.setStretchFactor(1, 0)
        self.sp.setStretchFactor(2, 1)
        self.sp.setSizes([232, 290, 540])
        self.painel = PainelAjustes(self)
        self.painel.velocidade.connect(self.definir_velocidade)
        self.painel.pular.connect(self.definir_pular)
        self.painel.melhorar.connect(lambda v: self.alternar_melhorar(v))

    def _controles(self):
        """Faixa de baixo: uma página por modo (tocar, gravar, editar, cortar)."""
        self.ctl = QStackedWidget()
        self.ctl.setFixedHeight(56)

        def pagina(esq, meio, dir_):
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            ladoe, ladod = QHBoxLayout(), QHBoxLayout()
            for x in esq:
                ladoe.addWidget(x)
            ladoe.addStretch(1)
            ladod.addStretch(1)
            for x in dir_:
                ladod.addWidget(x)
            h.addLayout(ladoe, 1)
            for x in meio:
                h.addWidget(x)
                h.addSpacing(14)
            h.addSpacing(-14)
            h.addLayout(ladod, 1)
            self.ctl.addWidget(w)
            return w
        self.b_ajustes = Botao('ajustes', 'Ajustes de Reprodução', self.mostrar_ajustes, tam=34, sim=19)
        self.b_voltar = BotaoRedondo('voltar15', 'Voltar 15 segundos (⌘←)')
        self.b_tocar = BotaoRedondo('tocar', 'Reproduzir (Espaço)', tam=48, sim=30)
        self.b_avancar = BotaoRedondo('avancar15', 'Avançar 15 segundos (⌘→)')
        self.b_voltar.clicado.connect(lambda: self.pular_seg(-15))
        self.b_avancar.clicado.connect(lambda: self.pular_seg(15))
        self.b_tocar.clicado.connect(self.tocar_pausar)
        self.p_tocar = pagina([self.b_ajustes], [self.b_voltar, self.b_tocar, self.b_avancar], [])
        self.b_pausar_grav = BotaoRedondo('pausa', 'Pausar (Espaço)', tam=50, sim=20)
        self.b_pausar_grav.vermelho = True
        self.b_pausar_grav.clicado.connect(self.pausar_retomar)
        self.b_concluir = BotaoTexto('Concluído', self.concluir_gravacao, principal=True)
        self.p_gravar = pagina([], [self.b_pausar_grav, self.b_concluir], [])
        self.b_cortar_modo = Botao('cortar', 'Cortar', self.entrar_corte, tam=34, sim=19)
        self.b_voltar2 = BotaoRedondo('voltar15', 'Voltar 15 segundos (⌘←)')
        self.b_tocar2 = BotaoRedondo('tocar', 'Reproduzir (Espaço)', tam=48, sim=30)
        self.b_avancar2 = BotaoRedondo('avancar15', 'Avançar 15 segundos (⌘→)')
        self.b_voltar2.clicado.connect(lambda: self.pular_seg(-15))
        self.b_avancar2.clicado.connect(lambda: self.pular_seg(15))
        self.b_tocar2.clicado.connect(self.tocar_pausar)
        self.b_substituir = BotaoTexto('Substituir', self.substituir)
        self.b_substituir.setObjectName('substituir')
        self.p_editar = pagina([self.b_cortar_modo], [self.b_voltar2, self.b_tocar2, self.b_avancar2],
                               [self.b_substituir])
        self.b_cancelar_corte = BotaoTexto('Cancelar', self.sair_corte)
        self.b_apagar_trecho = BotaoTexto('Apagar', lambda: self.aplicar_corte(False))
        self.b_cortar = BotaoTexto('Cortar', lambda: self.aplicar_corte(True), principal=True)
        self.p_cortar = pagina([self.b_cancelar_corte], [self.b_apagar_trecho, self.b_cortar], [])
        return self.ctl

    def _menus(self):
        mb = self.menuBar()

        def acao(menu, texto, atalho, f, contexto=Qt.WindowShortcut):
            a = QAction(texto, self)
            if atalho:
                a.setShortcuts([QKeySequence(x) for x in (atalho if isinstance(atalho, (list, tuple)) else [atalho])])
                a.setShortcutContext(contexto)
            a.triggered.connect(lambda *_: f())
            menu.addAction(a)
            self.addAction(a)
            return a
        m = mb.addMenu('Arquivo')
        self.a_nova = acao(m, 'Nova Gravação', 'Ctrl+N', self.nova_gravacao)
        acao(m, 'Nova Pasta', 'Ctrl+Shift+N', self.nova_pasta)
        m.addSeparator()
        acao(m, 'Importar…', 'Ctrl+Shift+I', self.escolher_importar)
        acao(m, 'Salvar uma Cópia…', 'Ctrl+Shift+S', self.salvar_copia)
        acao(m, 'Duplicar', 'Ctrl+D', self.duplicar)
        m.addSeparator()
        acao(m, 'Fechar Janela', 'Ctrl+W', self.close)
        m = mb.addMenu('Editar')
        acao(m, 'Renomear', 'Ctrl+Return', self.renomear_atual)
        acao(m, 'Editar Gravação', 'Ctrl+E', self.entrar_edicao)
        acao(m, 'Favorita', 'Ctrl+Shift+F', self.favoritar)
        acao(m, 'Buscar', 'Ctrl+F', lambda: (self.busca.setFocus(), self.busca.selectAll()))
        m.addSeparator()
        self.a_apagar = acao(m, 'Apagar', 'Ctrl+Backspace', self.apagar_atual)
        m = mb.addMenu('Controles')
        self.a_tocar = acao(m, 'Reproduzir/Pausar', 'Space', self.espaco)
        acao(m, 'Avançar 15 segundos', ['Ctrl+Right', 'End'], lambda: self.pular_seg(15))
        acao(m, 'Voltar 15 segundos', ['Ctrl+Left', 'Home'], lambda: self.pular_seg(-15))
        m.addSeparator()
        acao(m, 'Mais Rápido', 'Ctrl+Shift+.', lambda: self.definir_velocidade(self.cfg['velocidade'] + 0.25))
        acao(m, 'Mais Lento', 'Ctrl+Shift+,', lambda: self.definir_velocidade(self.cfg['velocidade'] - 0.25))
        acao(m, 'Velocidade Normal', 'Ctrl+Shift+0', lambda: self.definir_velocidade(1.0))
        acao(m, 'Pular Silêncio', None, lambda: self.definir_pular(not self.cfg['pular']))
        acao(m, 'Melhorar Gravação', None, self.alternar_melhorar)
        m = mb.addMenu('Visualizar')
        acao(m, 'Mostrar/Ocultar a Barra Lateral', 'Ctrl+Meta+S', self.alternar_lateral)
        esc = QAction(self)
        esc.setShortcut(QKeySequence('Esc'))
        esc.triggered.connect(self._esc)
        self.addAction(esc)

    # ---------- aparência
    def _todos_pintaveis(self):
        return (self.findChildren(Botao) + self.findChildren(BotaoRedondo) + self.findChildren(Chave) +
                [self.onda, self.visao, self.tempo, self.b_gravar])

    def _aparencia(self):
        escuro = tema_escuro()
        if escuro == self.escuro:
            return
        self.escuro = escuro
        c = self.cores = Cores(escuro)
        QApplication.instance().setPalette(paleta(escuro))
        for w in self._todos_pintaveis():
            w.cores = c
            w.update()
        self.painel.definir(self.cfg['velocidade'], self.cfg['pular'], self._melhorada(), c)
        self.b_nova_pasta.setIcon(icone_mais_circulo(c.sub))
        sel_lin = 'rgba(255,255,255,0.08)' if escuro else 'rgba(0,0,0,0.05)'
        self.setStyleSheet(f"""
            QMainWindow {{ background: {css(c.fundo)}; }}
            QWidget#lateral, QListWidget#lugares, QWidget#cabLateral {{ background: {css(c.lateral)}; }}
            QListWidget#lugares {{ border: none; outline: none; }}
            QWidget#coluna, QWidget#cabLista, QWidget#rodape, QListWidget#gravacoes {{ background: {css(c.lista)}; }}
            QListWidget#gravacoes {{ border: none; outline: none; }}
            QWidget#detalhe, QWidget#cabDetalhe {{ background: {css(c.fundo)}; }}
            QWidget#rodape {{ border-top: 1px solid {css(c.linha)}; }}
            QSplitter::handle {{ background: {css(c.linha)}; }}
            QLineEdit#busca {{ background: {css(c.campo)}; border: none; border-radius: 7px; padding: 4px 8px;
                color: {css(c.texto)}; font-size: 13px; }}
            QLineEdit#renomear, QLineEdit#tituloEd {{ background: {css(c.fundo)}; color: {css(c.texto)};
                border: 2px solid {AZUL.name()}; border-radius: 5px; padding: 0 3px; }}
            QLineEdit#tituloEd {{ font-size: 22px; font-weight: 600; }}
            QLabel#titulo {{ color: {css(c.texto)}; font-size: 22px; font-weight: 600; }}
            QLabel#data {{ color: {css(c.sub)}; font-size: 13px; }}
            QLabel#vazio, QLabel#vazioLista {{ color: {css(c.sub)}; font-size: 15px; padding: 20px; }}
            QLabel#aviso {{ color: {css(c.sub)}; background: {css(c.cartao)}; border-radius: 8px; padding: 8px 12px;
                font-size: 12px; margin-bottom: 8px; }}
            QPushButton#novapasta {{ color: {css(c.sub)}; border: none; padding: 4px 14px; font-size: 13px;
                text-align: left; }}
            QPushButton#novapasta:hover {{ color: {css(c.texto)}; }}
            QPushButton#texto, QPushButton#substituir {{ color: {css(c.texto)}; background: {sel_lin};
                border: 1px solid {css(c.linha)}; border-radius: 6px; padding: 4px 12px; font-size: 13px; }}
            QPushButton#texto:hover, QPushButton#substituir:hover {{ background: {css(c.hover)}; }}
            QPushButton#principal {{ color: white; background: {AZUL.name()}; border: none; border-radius: 6px;
                padding: 5px 14px; font-size: 13px; font-weight: 600; }}
            QPushButton#principal:pressed {{ background: #0060df; }}
            QPushButton:disabled {{ color: {css(c.fraco)}; }}
            QToolButton {{ border: none; }}
            QToolButton::menu-indicator {{ image: none; width: 0; }}
            QFrame#ajustes {{ background: {css(c.cartao if escuro else QColor('#f6f6f8'))};
                border: 1px solid {css(c.linha)}; border-radius: 10px; }}
            QFrame#ajustes QLabel {{ color: {css(c.sub)}; font-size: 12px; }}
            QFrame#ajustes QLabel#cab {{ color: {css(c.texto)}; font-size: 13px; font-weight: 600; }}
            QFrame#ajustes QLabel#item {{ color: {css(c.texto)}; font-size: 13px; }}
            QFrame#ajustes QLabel#vel {{ color: {css(c.texto)}; }}
            QFrame#sep {{ background: {css(c.linha)}; }}
            QSlider::groove:horizontal {{ height: 4px; background: {css(c.trilho)}; border-radius: 2px; }}
            QSlider::sub-page:horizontal {{ background: {AZUL.name()}; border-radius: 2px; }}
            QSlider::handle:horizontal {{ background: white; border: 1px solid rgba(0,0,0,0.25); width: 18px;
                height: 18px; margin: -8px 0; border-radius: 9px; }}
            QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
            QScrollBar::handle:vertical {{ background: {'rgba(255,255,255,70)' if escuro else 'rgba(0,0,0,60)'};
                border-radius: 3px; min-height: 30px; }}
            QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page
                {{ background: none; height: 0; width: 0; }}
        """ + css_formularios(escuro))
        self.update()

    def changeEvent(self, e):
        if e.type() == QEvent.ApplicationPaletteChange and not getattr(self, '_pintando', False):
            self._pintando = True
            esc, self.escuro = self.escuro, None
            self._aparencia() if tema_escuro() != esc else setattr(self, 'escuro', esc)
            self._pintando = False
        super().changeEvent(e)

    def alternar_lateral(self):
        v = not self.w_lateral.isVisible()
        self.w_lateral.setVisible(v)
        self.b_mostrar_lateral.setVisible(not v)
        self.cfg['lateral'] = v
        self._gravar_cfg()

    # ---------- barra lateral
    def encher_lateral(self):
        atual = self.onde
        self.lateral.blockSignals(True)
        self.lateral.clear()

        def item(ident, texto):
            it = QListWidgetItem(texto)
            it.setData(PAPEL_ID, ident)
            if ident == 'titulo':
                it.setFlags(Qt.NoItemFlags)
            self.lateral.addItem(it)
            return it
        item('todas', 'Todas as Gravações')
        if self.indice.contagem('favoritas'):
            item('favoritas', 'Favoritas')
        item('apagadas', 'Apagadas Recentemente')
        if self.indice.pastas:
            item('titulo', 'Minhas Pastas')
            for p in sorted(self.indice.pastas, key=lambda p: p['nome'].lower()):
                item(p['id'], p['nome'])
        self.lateral.blockSignals(False)
        self._marcar_lugar(atual)

    def _marcar_lugar(self, ident):
        for k in range(self.lateral.count()):
            it = self.lateral.item(k)
            if it.data(PAPEL_ID) == ident:
                self.lateral.blockSignals(True)
                self.lateral.setCurrentItem(it)
                self.lateral.blockSignals(False)
                return True
        return False

    def _lugar_mudou(self, it, _ant=None):
        if it and it.data(PAPEL_ID) not in (None, 'titulo'):
            self.escolher_lugar(it.data(PAPEL_ID))

    def escolher_lugar(self, ident):
        if self.editando:
            self.concluir_edicao()
        if not self._marcar_lugar(ident):
            ident = 'todas'
            self._marcar_lugar(ident)
        self.onde = ident
        self.barra_apagadas.setVisible(ident == 'apagadas')
        self.encher_lista(manter=False)

    def _menu_lateral(self, pos):
        it = self.lateral.itemAt(pos)
        m = QMenu(self)
        if it and it.data(PAPEL_ID) not in ('todas', 'favoritas', 'apagadas', 'titulo'):
            pid = it.data(PAPEL_ID)
            m.addAction('Renomear Pasta', lambda: self.renomear_pasta(pid))
            m.addAction('Apagar Pasta…', lambda: self.apagar_pasta(pid))
            m.addSeparator()
        elif it and it.data(PAPEL_ID) == 'apagadas':
            m.addAction('Recuperar Tudo', self.recuperar_tudo)
            m.addAction('Apagar Tudo…', self.apagar_tudo)
            m.addSeparator()
        m.addAction('Nova Pasta', self.nova_pasta)
        m.exec_(self.lateral.viewport().mapToGlobal(pos))

    def nova_pasta(self):
        p = self.indice.nova_pasta()
        self.encher_lateral()
        self.escolher_lugar(p['id'])
        QTimer.singleShot(0, lambda: self.renomear_pasta(p['id']))
        return p

    def _item_pasta(self, pid):
        return next((self.lateral.item(k) for k in range(self.lateral.count())
                     if self.lateral.item(k).data(PAPEL_ID) == pid), None)

    def _renomear_pasta_item(self, it):
        if it.data(PAPEL_ID) not in ('todas', 'favoritas', 'apagadas', 'titulo'):
            self.renomear_pasta(it.data(PAPEL_ID))

    def renomear_pasta(self, pid):
        """Renomear no próprio lugar (um campo sobre a linha)."""
        it = self._item_pasta(pid)
        if not it:
            return
        r = self.lateral.visualItemRect(it).adjusted(40, 2, -8, -2)
        e = QLineEdit(it.text(), self.lateral.viewport())
        e.setObjectName('renomear')
        e.setGeometry(r)
        e.selectAll()
        e.show()
        e.setFocus()
        self._ed_pasta = e

        def fim():
            if getattr(self, '_ed_pasta', None) is not e:
                return
            self._ed_pasta = None
            t = e.text().strip()
            e.deleteLater()
            if t:
                self.indice.renomear_pasta(pid, t)
            self.encher_lateral()
        e.editingFinished.connect(fim)

    def apagar_pasta(self, pid, confirmar=True):
        p = next((p for p in self.indice.pastas if p['id'] == pid), None)
        if not p:
            return False
        n = self.indice.contagem(pid)
        if confirmar and n:
            r = self._perguntar(f'Apagar a pasta "{p["nome"]}"?',
                                f'As {n} gravações da pasta vão para Apagadas Recentemente.' if n > 1 else
                                'A gravação da pasta vai para Apagadas Recentemente.', 'Apagar Pasta')
            if not r:
                return False
        self.indice.apagar_pasta(pid)
        if self.onde == pid:
            self.onde = 'todas'
        self.encher_lateral()
        self.escolher_lugar(self.onde)
        return True

    def _mover_para(self, ids, pasta):
        for i in ids:
            self.indice.mover(i, pasta)
        self.encher_lista()

    # ---------- lista
    def encher_lista(self, manter=True):
        sel = self.atual if manter else None
        gs = self.indice.lista(self.onde, self.busca.text())
        if self.id_gravando and self.onde != 'apagadas':
            g = self.indice.obter(self.id_gravando)
            if g and g not in gs:
                gs.insert(0, g)
        self.lista.blockSignals(True)
        self.lista.clear()
        for g in gs:
            it = QListWidgetItem(g['titulo'])
            it.setData(PAPEL_ID, g['id'])
            it.setData(PAPEL_G, g)
            it.setFlags(it.flags() | Qt.ItemIsEditable | Qt.ItemIsDragEnabled)
            self.lista.addItem(it)
        self.lista.blockSignals(False)
        vazio = not gs
        self.lista.setVisible(not vazio)
        self.vazio_lista.setVisible(vazio)
        if vazio:
            self.vazio_lista.setText('Nenhum resultado' if self.busca.text().strip() else
                                     'Nenhuma gravação apagada' if self.onde == 'apagadas' else
                                     'Clique no botão vermelho para gravar')
        self.b_recuperar_tudo.setEnabled(not vazio)
        self.b_apagar_tudo.setEnabled(not vazio)
        alvo = sel if sel and any(g['id'] == sel for g in gs) else (gs[0]['id'] if gs else None)
        self.selecionar(alvo)

    def _linha(self, ident):
        for k in range(self.lista.count()):
            if self.lista.item(k).data(PAPEL_ID) == ident:
                return self.lista.item(k)
        return None

    def selecionar(self, ident):
        it = self._linha(ident) if ident else None
        self.lista.blockSignals(True)
        self.lista.setCurrentItem(it)
        self.lista.blockSignals(False)
        self.mostrar(ident)

    def _item_mudou(self, it, _ant=None):
        if self.editando:
            self.concluir_edicao()
        self.mostrar(it.data(PAPEL_ID) if it else None)

    def _item_editado(self, it):
        g = self.indice.obter(it.data(PAPEL_ID))
        if g and it.text().strip() and it.text() != g['titulo']:
            self.renomear(g['id'], it.text())

    def renomear_na_lista(self, it=None):
        it = it or self.lista.currentItem()
        if it and it.data(PAPEL_ID) != self.id_gravando:
            self.lista.editItem(it)

    def renomear_atual(self):
        if self.lista.hasFocus():
            self.renomear_na_lista()
        else:
            self.titulo.editar()

    def renomear(self, ident, titulo):
        if ident and self.indice.renomear(ident, titulo):
            g = self.indice.obter(ident)
            it = self._linha(ident)
            if it:
                self.lista.blockSignals(True)
                it.setText(g['titulo'])
                it.setData(PAPEL_G, g)
                self.lista.blockSignals(False)
            if ident == self.atual:
                self.titulo.definir(g['titulo'])
            return True
        return False

    def _menu_lista(self, pos):
        it = self.lista.itemAt(pos)
        if not it or it.data(PAPEL_ID) == self.id_gravando:
            return
        self.selecionar(it.data(PAPEL_ID))
        g = self.indice.obter(it.data(PAPEL_ID))
        m = QMenu(self)
        if g.get('apagada'):
            m.addAction('Recuperar', self.recuperar_atual)
            m.addAction('Apagar Permanentemente…', self.apagar_atual)
        else:
            m.addAction('Pausar' if self.tocando else 'Reproduzir', self.tocar_pausar)
            m.addSeparator()
            m.addAction('Renomear', lambda: self.renomear_na_lista(it))
            m.addAction('Editar Gravação', self.entrar_edicao)
            m.addAction('Duplicar', self.duplicar)
            m.addAction('Remover das Favoritas' if g.get('favorita') else 'Favoritar', self.favoritar)
            mp = m.addMenu('Mover para')
            mp.addAction('Todas as Gravações (sem pasta)', lambda: self._mover_para([g['id']], None))
            for p in sorted(self.indice.pastas, key=lambda p: p['nome'].lower()):
                a = mp.addAction(p['nome'], lambda pid=p['id']: self._mover_para([g['id']], pid))
                a.setEnabled(g.get('pasta') != p['id'])
            mp.addSeparator()
            mp.addAction('Nova Pasta…', lambda: self._mover_para([g['id']], self.indice.nova_pasta()['id']) or
                         self.encher_lateral())
            m.addSeparator()
            self._itens_compartilhar(m.addMenu('Compartilhar'))
            m.addSeparator()
            m.addAction('Apagar', self.apagar_atual)
        m.exec_(self.lista.viewport().mapToGlobal(pos))

    # ---------- detalhe
    def _melhorada(self):
        g = self.indice.obter(self.atual) if self.atual else None
        return bool(g and g.get('melhorada'))

    def mostrar(self, ident):
        if self.sessao and ident != self.id_gravando and self.modo_sessao == 'nova':
            return                                       # gravando: o detalhe fica na gravação
        if ident != self.atual:
            self.tocador.parar()
            self.tocando = False
            self.relogio.stop()
        self.atual = ident
        g = self.indice.obter(ident) if ident else None
        if not g:
            self.pilha.setCurrentWidget(self.vazio)
            self.vazio.setText('Nenhuma gravação apagada' if self.onde == 'apagadas' else
                               'Nenhuma gravação' if not self.indice.lista('todas') else 'Nenhuma seleção')
            self._botoes()
            return
        self.pilha.setCurrentWidget(self.corpo)
        self.titulo.definir(g['titulo'])
        self.data.setText(D.fmt_data_longa(g.get('criada')))
        if ident == self.id_gravando:
            self._botoes()
            return
        self.picos = D.ler_onda(g['id'])
        if self.picos is None and os.path.isfile(self.indice.caminho(g)):
            self.picos = D.picos_de_arquivo(self.indice.caminho(g))
            D.gravar_onda(g['id'], self.picos)
        self.picos = self.picos or []
        self.dur = float(g.get('duracao') or len(self.picos) / D.BINS_POR_SEG)
        self.silencios = D.silencios(self.picos)
        self.onda.modo = 'tocar'
        self.onda.definir(self.picos, self.dur, 0.0)
        self.visao.definir(self.picos, self.dur)
        self.tempo.vermelho = False
        self.tempo.definir(0)
        if g.get('apagada'):
            n = self.indice.dias_restantes(g)
            self.aviso.setText(f'Esta gravação será apagada em {n} dia.' if n == 1 else
                               f'Esta gravação será apagada em {n} dias.')
            self.aviso.show()
        else:
            self.aviso.hide()
        self.tocador.abrir(self.indice.caminho_tocar(g))
        self.tocador.velocidade(self.cfg['velocidade'])
        self._botoes()

    def _botoes(self):
        g = self.indice.obter(self.atual) if self.atual else None
        gravando = bool(self.sessao)
        apagada = bool(g and g.get('apagada'))
        normal = bool(g) and not apagada and not self.editando and not gravando
        self.b_melhorar.setVisible(normal)
        self.b_melhorar.ligado = bool(g and g.get('melhorada'))
        self.b_melhorar.setToolTip('Melhorar Gravação: ligado' if self.b_melhorar.ligado else 'Melhorar Gravação')
        self.b_melhorar.update()
        self.b_editar.setVisible(normal)
        self.b_compartilhar.setVisible(normal)
        self.b_apagar.setVisible(bool(g) and not self.editando and not gravando)
        self.b_recuperar.setVisible(apagada and not gravando)
        self.b_cancelar.setVisible(self.editando and not gravando and not self.visao.sel)
        self.b_concluir_ed.setVisible(self.editando and not gravando and not self.visao.sel)
        self.titulo.editavel = normal
        if gravando:
            self.ctl.setCurrentWidget(self.p_gravar)
        elif self.editando:
            self.ctl.setCurrentWidget(self.p_cortar if self.visao.sel else self.p_editar)
        else:
            self.ctl.setCurrentWidget(self.p_tocar)
        for b in (self.b_tocar, self.b_tocar2):
            b.nome = 'pausa' if self.tocando else 'tocar'
            b.setToolTip('Pausar (Espaço)' if self.tocando else 'Reproduzir (Espaço)')
            b.update()
        for b in (self.b_tocar, self.b_voltar, self.b_avancar, self.b_ajustes):
            b.setEnabled(bool(g) and not apagada or bool(g))
        self.b_gravar.gravando = gravando and self.modo_sessao == 'nova'
        self.b_gravar.setToolTip('Concluído' if self.b_gravar.gravando else 'Gravar (⌘N)')
        self.b_gravar.setEnabled(not self.editando or gravando)
        self.b_gravar.update()
        self.lista.setEnabled(not (gravando and self.modo_sessao == 'substituir'))

    # ---------- reprodução
    def tocar_pausar(self):
        if self.sessao or not self.atual or self.atual == self.id_gravando:
            return
        if self.tocando:
            self.tocador.pausar()
            self.tocando = False
            self.relogio.stop()
        else:
            pos = self.onda.pos
            if pos >= self.dur - 0.05:
                pos = 0.0
            if self.editando and self.visao.sel and not (self.visao.sel[0] <= pos < self.visao.sel[1]):
                pos = self.visao.sel[0]
            self.tocador.ir(pos)
            self.tocador.velocidade(self.cfg['velocidade'])
            self.tocador.tocar()
            self.tocando = True
            self.onda.mover(pos)
            self.relogio.start()
        self._botoes()

    def espaco(self):
        if self.sessao:
            self.pausar_retomar()
        else:
            self.tocar_pausar()

    def _tocando(self, sim):
        if not sim and self.tocando and not self.relogio.isActive():
            self.tocando = False
            self._botoes()

    def _terminou(self):
        self.tocando = False
        self.relogio.stop()
        self.onda.mover(self.dur)
        self.visao.pos = self.dur
        self.visao.update()
        self.tempo.definir(self.dur)
        self._botoes()

    def _tique(self):
        if not self.tocando:
            return
        pos = self.tocador.posicao()
        if self.cfg.get('pular'):
            for a, b in self.silencios:
                if a <= pos < b:
                    pos = b
                    self.tocador.ir(b)
                    break
        if self.editando and self.visao.sel and pos >= self.visao.sel[1]:
            self.tocador.pausar()
            self.tocando = False
            self.relogio.stop()
            pos = self.visao.sel[1]
            self._botoes()
        self.onda.mover(pos)
        self.visao.pos = pos
        self.visao.update()
        self.tempo.definir(pos)

    def buscar(self, seg):
        if self.sessao:
            return
        seg = max(0.0, min(self.dur, seg))
        self.onda.mover(seg)
        self.visao.pos = seg
        self.visao.update()
        self.tempo.definir(seg)
        self.tocador.ir(seg)

    def pular_seg(self, d):
        if not self.sessao and self.atual:
            self.buscar(self.onda.pos + d)

    def mostrar_ajustes(self):
        self.painel.definir(self.cfg['velocidade'], self.cfg['pular'], self._melhorada(), self.cores)
        self.painel.adjustSize()
        b = self.b_ajustes
        pt = b.mapToGlobal(b.rect().topLeft())
        self.painel.move(pt.x(), pt.y() - self.painel.height() - 6)
        self.painel.show()

    def definir_velocidade(self, v):
        v = round(max(VELOCIDADES[0], min(VELOCIDADES[1], float(v))) * 20) / 20
        self.cfg['velocidade'] = v
        self.tocador.velocidade(v)
        self._gravar_cfg()
        if self.painel.isVisible():
            self.painel.definir(v, self.cfg['pular'], self._melhorada(), self.cores)

    def definir_pular(self, v):
        self.cfg['pular'] = bool(v)
        self._gravar_cfg()

    # ---------- melhorar
    def alternar_melhorar(self, valor=None):
        g = self.indice.obter(self.atual) if self.atual else None
        if not g or g.get('apagada') or self.sessao:
            return
        g['melhorada'] = (not g.get('melhorada')) if valor is None else bool(valor)
        self.indice.salvar()
        if g['melhorada'] and not os.path.isfile(D.arq_melhorado(dict(g, arquivo=self.indice.caminho(g)))):
            self._gerar_melhorada(g)
        else:
            self._reabrir()
        self._botoes()

    def _gerar_melhorada(self, g):
        origem = self.indice.caminho(g)
        destino = D.arq_melhorado(dict(g, arquivo=origem))
        cmd = D.cmd_melhorar(origem, destino)
        if cmd:
            pr = QProcess(self)
            self.trabalhos['m' + g['id']] = pr
            pr.finished.connect(lambda *_: (self.trabalhos.pop('m' + g['id'], None),
                                            self._reabrir() if g['id'] == self.atual else None))
            pr.start(cmd[0], cmd[1:])
            return
        try:                                   # sem ffmpeg: ganho suave no WAV
            tmp = os.path.join(D.dir_temp(), g['id'] + '-ganho.wav')
            D.para_wav(origem, tmp)
            D.ganho_wav(tmp, destino)
            os.remove(tmp)
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            self._avisar('Não foi possível melhorar a gravação', str(e))
        self._reabrir()

    def _reabrir(self):
        g = self.indice.obter(self.atual) if self.atual else None
        if not g:
            return
        pos, tocava = self.onda.pos, self.tocando
        self.tocador.abrir(self.indice.caminho_tocar(g))
        self.tocador.velocidade(self.cfg['velocidade'])
        self.tocador.ir(pos)
        if tocava:
            self.tocador.tocar()
        if self.painel.isVisible():
            self.painel.definir(self.cfg['velocidade'], self.cfg['pular'], self._melhorada(), self.cores)

    # ---------- gravar
    def _botao_gravar(self):
        if self.sessao and self.modo_sessao == 'nova':
            self.concluir_gravacao()
        else:
            self.nova_gravacao()

    def _pode_gravar(self):
        if self.classe_fonte is FonteMicrofone:
            if not D.cmd_captura():
                self._avisar('Não há como gravar',
                             'Falta o programa de gravação do PipeWire. Instale o pacote "pipewire-bin" e tente de '
                             'novo.')
                return False
            if D.tem_microfone() is False:
                self._avisar('Nenhum microfone encontrado',
                             'Conecte um microfone (ou um fone de ouvido com microfone) e tente de novo. Você pode '
                             'escolher a entrada de som em Ajustes do Sistema ▸ Som.')
                return False
        return True

    def nova_gravacao(self):
        if self.sessao:
            return False
        if self.editando:
            self.concluir_edicao()
        if not self._pode_gravar():
            return False
        self.tocador.parar()
        self.tocando = False
        self.relogio.stop()
        pasta = self.onde if self.onde not in ('todas', 'favoritas', 'apagadas') else None
        g = self.indice.nova(pasta=pasta)
        wav = os.path.join(D.dir_temp(), g['id'] + '.wav')
        if som is not None:     # o bipe toca inteiro antes de abrir o microfone (para não entrar na gravação)
            som.tocar('record-start', espera=True)
        if not self._iniciar_sessao(wav, 'nova'):
            self.indice.contador -= 1
            return False
        self.indice.gravacoes.append(g)
        self.id_gravando = g['id']
        if self.onde == 'apagadas':
            self.onde = 'todas'
            self._marcar_lugar('todas')
            self.barra_apagadas.hide()
        self.busca.blockSignals(True)
        self.busca.clear()
        self.busca.blockSignals(False)
        self.atual = None
        self.encher_lista(manter=False)
        self.atual = g['id']
        self.pilha.setCurrentWidget(self.corpo)
        self.titulo.definir(g['titulo'])
        self.data.setText(D.fmt_data_longa(g['criada']))
        self.aviso.hide()
        self.picos_vivos = []
        self.onda.modo = 'gravar'
        self.onda.definir([], 0.0, 0.0)
        self.tempo.vermelho = True
        self.tempo.definir(0)
        self._botoes()
        return True

    def _iniciar_sessao(self, wav, modo):
        self.sessao = Sessao(wav, self.classe_fonte, self)
        self.sessao.picos.connect(self._picos_vivos)
        self.sessao.falhou.connect(self._falha_gravacao)
        self.modo_sessao = modo
        if not self.sessao.iniciar():
            self.sessao = None
            return False
        self.b_pausar_grav.nome = 'pausa'
        self.b_pausar_grav.setToolTip('Pausar (Espaço)')
        return True

    def _picos_vivos(self, novos):
        self.picos_vivos += novos
        seg = self.sessao.segundos() if self.sessao else 0
        if self.modo_sessao == 'substituir':
            p = D.substituir_picos(self.picos, self.picos_vivos, self.subst_em)
            dur = max(self.dur, self.subst_em + seg)
            self.onda.definir(p, dur, self.subst_em + seg)
            self.tempo.definir(self.subst_em + seg)
        else:
            self.onda.definir(self.picos_vivos, seg, seg)
            self.tempo.definir(seg)
            it = self._linha(self.id_gravando)
            if it and int(seg * 2) != int((seg - len(novos) / D.BINS_POR_SEG) * 2):
                self.lista.update(self.lista.indexFromItem(it))

    def pausar_retomar(self):
        if not self.sessao:
            return
        self.sessao.pausada = not self.sessao.pausada
        p = self.sessao.pausada
        self.b_pausar_grav.nome = 'gravar' if p else 'pausa'
        self.b_pausar_grav.setToolTip('Retomar (Espaço)' if p else 'Pausar (Espaço)')
        self.b_pausar_grav.update()

    def _falha_gravacao(self, motivo):
        sessao, self.sessao = self.sessao, None
        if sessao:
            wav, _p, seg = sessao.concluir()
        else:
            wav, seg = None, 0
        if motivo == 'sem-dados':
            titulo, texto = ('O microfone não está respondendo',
                             'Nenhum som chegou do microfone. Confira se ele está conectado e escolhido como entrada '
                             'em Ajustes do Sistema ▸ Som.')
        elif motivo == 'sem-programa':
            titulo, texto = 'Não há como gravar', 'Falta o programa de gravação (pacote "pipewire-bin").'
        else:
            titulo, texto = ('A gravação parou',
                             'O microfone deixou de responder ou foi desconectado (' + motivo + ').')
        if seg >= 0.5 and self.modo_sessao == 'nova':      # o que deu para gravar não se perde
            self.sessao = sessao
            self._finalizar_nova(wav, sessao.esc.picos, seg)
            self.sessao = None
        else:
            if wav and os.path.exists(wav):
                os.remove(wav)
            self._descartar_nova()
        self.modo_sessao = None
        self._avisar(titulo, texto)
        self.encher_lista()

    def _descartar_nova(self):
        g = self.indice.obter(self.id_gravando) if self.id_gravando else None
        if g and self.modo_sessao == 'nova':
            self.indice.gravacoes.remove(g)
            self.indice.contador = max(0, self.indice.contador - 1)
        self.id_gravando = None
        self.onda.modo = 'tocar'
        self.tempo.vermelho = False
        self.atual = None

    def concluir_gravacao(self):
        if not self.sessao:
            return None
        sessao, self.sessao = self.sessao, None
        wav, picos, seg = sessao.concluir()
        sessao.deleteLater()
        if som is not None:
            som.tocar('record-stop')
        modo, self.modo_sessao = self.modo_sessao, None
        self.tempo.vermelho = False
        if modo == 'substituir':
            return self._finalizar_substituir(wav, picos, seg)
        if seg < 0.3:
            os.remove(wav)
            self.sessao = None
            self.modo_sessao = 'nova'
            self._descartar_nova()
            self.modo_sessao = None
            self.encher_lista(manter=False)
            return None
        return self._finalizar_nova(wav, picos, seg)

    def _finalizar_nova(self, wav, picos, seg):
        g = self.indice.obter(self.id_gravando)
        self.id_gravando = None
        if not g:
            return None
        g['duracao'] = round(seg, 3)
        D.gravar_onda(g['id'], picos)
        destino = self.indice.caminho(g)
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        cmd = D.cmd_codificar(wav, destino)
        if cmd:
            # enquanto o ffmpeg converte, a gravação toca do WAV
            g['arquivo'] = os.path.relpath(wav, D.dir_dados())
            pr = QProcess(self)
            self.trabalhos[g['id']] = pr

            def pronto(codigo, _e, g=g, pr=pr):
                self.trabalhos.pop(g['id'], None)
                if codigo == 0 and os.path.isfile(destino) and os.path.getsize(destino) > 0:
                    g['arquivo'] = os.path.relpath(destino, D.dir_dados())
                    self.indice.salvar()
                    if self.atual == g['id'] and not self.tocando:
                        self.tocador.abrir(self.indice.caminho_tocar(g))
                        self.tocador.ir(self.onda.pos)
                    try:
                        os.remove(wav)
                    except OSError:
                        pass
                else:                                   # ficou o WAV, que toca igual
                    final = os.path.splitext(destino)[0] + '.wav'
                    shutil.move(wav, final)
                    g['arquivo'] = os.path.relpath(final, D.dir_dados())
                    self.indice.salvar()
                pr.deleteLater()
            pr.finished.connect(pronto)
            pr.start(cmd[0], cmd[1:])
        else:
            final = D.codificar(wav, destino)
            g['arquivo'] = os.path.relpath(final, D.dir_dados())
        self.indice.salvar()
        self.onda.modo = 'tocar'
        self.atual = None
        self.encher_lista(manter=False)
        self.selecionar(g['id'])
        return g

    # ---------- editar
    def entrar_edicao(self):
        g = self.indice.obter(self.atual) if self.atual else None
        if not g or g.get('apagada') or self.sessao or self.editando:
            return False
        self.editando = True
        self.backup = None
        self.onda.modo = 'editar'
        self.visao.sel = None
        self.visao.definir(self.picos, self.dur)
        self.visao.pos = self.onda.pos
        self.visao.show()
        self._botoes()
        return True

    def entrar_corte(self):
        if not self.editando or self.dur <= 0:
            return
        if self.tocando:
            self.tocar_pausar()
        self.visao.sel = (0.0, self.dur)
        self.onda.sel = self.visao.sel
        self.visao.update()
        self.onda.update()
        self._botoes()

    def _selecao(self, a, b):
        self.onda.sel = (a, b)
        self.onda.update()

    def sair_corte(self):
        self.visao.sel = None
        self.onda.sel = None
        self.visao.update()
        self.onda.update()
        self._botoes()

    def _guardar_backup(self, g):
        if self.backup is None:
            orig = self.indice.caminho(g)
            copia = os.path.join(D.dir_temp(), g['id'] + '-antes' + os.path.splitext(orig)[1])
            shutil.copyfile(orig, copia)
            self.backup = {'id': g['id'], 'copia': copia, 'arquivo': g['arquivo'], 'picos': list(self.picos),
                           'duracao': g['duracao']}

    def _trocar_audio(self, g, wav_novo, picos):
        """Codifica o WAV editado no formato da gravação e atualiza onda, duração e índice."""
        self.tocador.abrir(None)
        ext = D.extensao_preferida()
        destino = os.path.join(D.dir_gravacoes(), g['id'] + '-' + str(int(time.time() * 1000) % 100000) + ext)
        final = D.codificar(wav_novo, destino)
        antigo = self.indice.caminho(g)
        g['arquivo'] = os.path.relpath(final, D.dir_dados())
        if os.path.abspath(antigo) != os.path.abspath(final) and \
                not (self.backup and antigo == self.backup.get('copia')):
            try:
                os.remove(antigo)
            except OSError:
                pass
        melhor = D.arq_melhorado(dict(g, arquivo=antigo))
        if os.path.exists(melhor):
            os.remove(melhor)
        g['duracao'] = round(D.duracao(final) or len(picos) / D.BINS_POR_SEG, 3)
        D.gravar_onda(g['id'], picos)
        self.indice.salvar()
        self.picos, self.dur = list(picos), g['duracao']
        self.silencios = D.silencios(self.picos)
        if g.get('melhorada'):
            self._gerar_melhorada(g)
        self.tocador.abrir(self.indice.caminho_tocar(g))
        it = self._linha(g['id'])
        if it:
            it.setData(PAPEL_G, g)

    def aplicar_corte(self, manter):
        g = self.indice.obter(self.atual) if self.atual else None
        if not g or not self.visao.sel:
            return False
        a, b = self.visao.sel
        if not manter and a <= 0.01 and b >= self.dur - 0.01:
            self._avisar('Não dá para apagar tudo', 'Para apagar a gravação inteira, use Apagar (⌘⌫).')
            return False
        self.setCursor(Qt.WaitCursor)
        try:
            self._guardar_backup(g)
            tmp = os.path.join(D.dir_temp(), g['id'] + '-ed.wav')
            out = os.path.join(D.dir_temp(), g['id'] + '-cortado.wav')
            D.para_wav(self.indice.caminho(g), tmp)
            D.cortar_wav(tmp, out, a, b, manter)
            os.remove(tmp)
            self._trocar_audio(g, out, D.cortar_picos(self.picos, a, b, manter))
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            self._avisar('Não foi possível editar a gravação', str(e))
            return False
        finally:
            self.unsetCursor()
        self.sair_corte()
        pos = 0.0 if manter else min(a, self.dur)
        self.onda.definir(self.picos, self.dur, pos)
        self.visao.definir(self.picos, self.dur)
        self.buscar(pos)
        return True

    def substituir(self):
        g = self.indice.obter(self.atual) if self.atual else None
        if not g or not self.editando or self.sessao or not self._pode_gravar():
            return False
        if self.tocando:
            self.tocar_pausar()
        self.subst_em = min(self.onda.pos, self.dur)
        wav = os.path.join(D.dir_temp(), g['id'] + '-subst.wav')
        if not self._iniciar_sessao(wav, 'substituir'):
            return False
        self.picos_vivos = []
        self.onda.modo = 'gravar'
        self.tempo.vermelho = True
        self._botoes()
        return True

    def _finalizar_substituir(self, wav_novo, picos_novos, seg):
        g = self.indice.obter(self.atual)
        self.onda.modo = 'editar'
        try:
            if g and seg >= 0.1:
                self._guardar_backup(g)
                tmp = os.path.join(D.dir_temp(), g['id'] + '-ed.wav')
                out = os.path.join(D.dir_temp(), g['id'] + '-novo.wav')
                D.para_wav(self.indice.caminho(g), tmp)
                D.substituir_wav(tmp, wav_novo, out, self.subst_em)
                os.remove(tmp)
                self._trocar_audio(g, out, D.substituir_picos(self.picos, picos_novos, self.subst_em))
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            self._avisar('Não foi possível substituir o trecho', str(e))
        finally:
            if os.path.exists(wav_novo):
                os.remove(wav_novo)
        pos = min(self.dur, self.subst_em + seg)
        self.onda.definir(self.picos, self.dur, pos)
        self.visao.definir(self.picos, self.dur)
        self.buscar(pos)
        self._botoes()
        return g

    def concluir_edicao(self):
        if not self.editando:
            return
        if self.sessao and self.modo_sessao == 'substituir':
            self.concluir_gravacao()
        self.editando = False
        if self.backup:
            try:
                os.remove(self.backup['copia'])
            except OSError:
                pass
        self.backup = None
        self._sair_modo_edicao()

    def cancelar_edicao(self):
        """Cancelar desfaz todas as edições desde que entrou em Editar."""
        if not self.editando:
            return
        if self.sessao and self.modo_sessao == 'substituir':
            self.concluir_gravacao()
        b, self.backup = self.backup, None
        self.editando = False
        if b:
            g = self.indice.obter(b['id'])
            if g:
                self.tocador.abrir(None)
                atual = self.indice.caminho(g)
                destino = os.path.join(D.dir_dados(), b['arquivo'])
                shutil.move(b['copia'], destino)
                if os.path.abspath(atual) != os.path.abspath(destino) and os.path.exists(atual):
                    os.remove(atual)
                melhor = D.arq_melhorado(dict(g, arquivo=atual))
                if os.path.exists(melhor):
                    os.remove(melhor)
                g['arquivo'], g['duracao'] = b['arquivo'], b['duracao']
                D.gravar_onda(g['id'], b['picos'])
                self.indice.salvar()
                self.picos, self.dur = b['picos'], b['duracao']
                self.silencios = D.silencios(self.picos)
                if g.get('melhorada'):
                    self._gerar_melhorada(g)
                self.tocador.abrir(self.indice.caminho_tocar(g))
                it = self._linha(g['id'])
                if it:
                    it.setData(PAPEL_G, g)
        self._sair_modo_edicao()

    def _sair_modo_edicao(self):
        self.visao.sel = None
        self.onda.sel = None
        self.visao.hide()
        self.onda.modo = 'tocar'
        self.onda.definir(self.picos, self.dur, min(self.onda.pos, self.dur))
        self._botoes()

    def _esc(self):
        if self.visao.sel:
            self.sair_corte()
        elif self.editando:
            self.cancelar_edicao()

    # ---------- apagar e recuperar
    def apagar_atual(self, confirmar=True):
        g = self.indice.obter(self.atual) if self.atual else None
        if not g or self.editando:
            return False
        if g['id'] == self.id_gravando:
            return False
        if g.get('apagada'):
            if confirmar and not self._perguntar(f'Apagar "{g["titulo"]}" permanentemente?',
                                                 'Esta ação não pode ser desfeita.', 'Apagar'):
                return False
            self.tocador.abrir(None)
            self.indice.apagar_de_vez(g['id'])
        else:
            self.tocador.parar()
            self.indice.apagar(g['id'])
        self._depois_de_mudar(g['id'])
        return True

    def _depois_de_mudar(self, ident):
        """Seleciona a vizinha da que saiu (como no Mac)."""
        linha = self.lista.row(self._linha(ident)) if self._linha(ident) else 0
        self.atual = None
        self.encher_lateral()
        self.encher_lista(manter=False)
        n = self.lista.count()
        if n:
            self.selecionar(self.lista.item(min(linha, n - 1)).data(PAPEL_ID))

    def recuperar_atual(self):
        g = self.indice.obter(self.atual) if self.atual else None
        if g and self.indice.recuperar(g['id']):
            self._depois_de_mudar(g['id'])
            return True
        return False

    def recuperar_tudo(self):
        for g in self.indice.lista('apagadas'):
            self.indice.recuperar(g['id'])
        self.encher_lateral()
        self.encher_lista(manter=False)

    def apagar_tudo(self, confirmar=True):
        gs = self.indice.lista('apagadas')
        if not gs:
            return False
        if confirmar and not self._perguntar('Apagar todas as gravações de Apagadas Recentemente?',
                                             'Esta ação não pode ser desfeita.', 'Apagar Tudo'):
            return False
        self.tocador.abrir(None)
        for g in gs:
            self.indice.apagar_de_vez(g['id'])
        self.encher_lista(manter=False)
        return True

    def _limpar(self):
        if self.indice.limpar_expiradas():
            self.encher_lista()

    # ---------- outros
    def favoritar(self):
        g = self.indice.obter(self.atual) if self.atual else None
        if not g or g.get('apagada') or g['id'] == self.id_gravando:
            return None
        v = self.indice.favoritar(g['id'])
        self.encher_lateral()
        if self.onde == 'favoritas' and not v:
            self.encher_lista(manter=False)
        else:
            self.lista.viewport().update()
        return v

    def duplicar(self):
        g = self.indice.obter(self.atual) if self.atual else None
        if not g or g.get('apagada') or g['id'] == self.id_gravando or self.sessao:
            return None
        n = self.indice.duplicar(g['id'])
        self.encher_lista()
        self.selecionar(n['id'])
        return n

    def escolher_importar(self):
        arqs, _f = QFileDialog.getOpenFileNames(self, 'Importar Gravações', os.path.expanduser('~'),
                                                'Áudio (*.m4a *.mp3 *.wav *.ogg *.opus *.flac *.aac)')
        if arqs:
            self.importar(arqs)

    def importar(self, arquivos):
        feitos = []
        pasta = self.onde if self.onde not in ('todas', 'favoritas', 'apagadas') else None
        for a in arquivos:
            if os.path.isfile(a) and os.path.splitext(a)[1].lower() in ('.m4a', '.mp3', '.wav', '.ogg', '.opus',
                                                                         '.flac', '.aac', '.oga'):
                try:
                    feitos.append(self.indice.importar(a, pasta=pasta))
                except (OSError, RuntimeError) as e:
                    self._avisar('Não foi possível importar', f'{os.path.basename(a)}: {e}')
        if feitos:
            if self.onde == 'apagadas':
                self.escolher_lugar('todas')
            self.encher_lista()
            self.selecionar(feitos[-1]['id'])
        return feitos

    # ---------- compartilhar
    def _encher_compartilhar(self):
        self.menu_compartilhar.clear()
        self._itens_compartilhar(self.menu_compartilhar)

    def _itens_compartilhar(self, m):
        m.addAction('Salvar uma Cópia…', self.salvar_copia)
        m.addAction(marca.texto('Mostrar Cópia {no:finder}') if marca else 'Mostrar Cópia nos Arquivos',
                    self.mostrar_no_finder)

    def salvar_copia(self, destino=None):
        g = self.indice.obter(self.atual) if self.atual else None
        if not g or g['id'] == self.id_gravando:
            return None
        if destino is None:
            ext = os.path.splitext(self.indice.caminho_tocar(g))[1]
            ini = os.path.join(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or
                               os.path.expanduser('~'), D.nome_seguro(g['titulo']) + ext)
            destino, _f = QFileDialog.getSaveFileName(self, 'Salvar uma Cópia', ini, f'Áudio (*{ext})')
            if not destino:
                return None
        pasta, nome = os.path.split(destino)
        feito = self.indice.exportar(g['id'], pasta)
        alvo = destino if os.path.splitext(nome)[1] else destino + os.path.splitext(feito)[1]
        if feito and os.path.abspath(feito) != os.path.abspath(alvo):
            shutil.move(feito, alvo)
            feito = alvo
        return feito

    def pasta_exportar(self):
        base = QStandardPaths.writableLocation(QStandardPaths.MusicLocation) or os.path.expanduser('~/Música')
        return os.path.join(base, 'Gravações')

    def mostrar_no_finder(self):
        g = self.indice.obter(self.atual) if self.atual else None
        if not g:
            return None
        feito = self.indice.exportar(g['id'], self.pasta_exportar())
        prog = next((p for p in ('arquivos', 'xdg-open') if shutil.which(p)), None)
        if feito and prog:
            QProcess.startDetached(prog, [os.path.dirname(feito)])
        return feito

    def copia_para_arrastar(self, ident):
        """Cópia com o nome da gravação, numa pasta de cache, para arrastar para a Mesa ou o app Arquivos."""
        g = self.indice.obter(ident)
        if not g or ident == self.id_gravando:
            return None
        base = os.environ.get('XDG_CACHE_HOME') or os.path.expanduser('~/.cache')
        pasta = os.path.join(base, 'macbook-gravador', 'arrastar', ident)
        shutil.rmtree(pasta, ignore_errors=True)
        return self.indice.exportar(ident, pasta)

    # ---------- mensagens
    def _avisar(self, titulo, texto):
        self.avisos.append((titulo, texto))
        if os.environ.get('POMAR_GRAVADOR_SEM_DIALOGO'):
            return
        m = QMessageBox(self)
        m.setIcon(QMessageBox.NoIcon)
        m.setText(f'<b>{titulo}</b>')
        m.setInformativeText(texto)
        m.setIconPixmap(self._icone_app(48))
        m.setStandardButtons(QMessageBox.Ok)
        m.exec_()

    def _perguntar(self, titulo, texto, acao):
        if os.environ.get('POMAR_GRAVADOR_SEM_DIALOGO'):
            self.avisos.append((titulo, texto))
            return os.environ.get('POMAR_GRAVADOR_RESPOSTA', 'nao') == 'sim'
        m = QMessageBox(self)
        m.setText(f'<b>{titulo}</b>')
        m.setInformativeText(texto)
        m.setIconPixmap(self._icone_app(48))
        sim = m.addButton(acao, QMessageBox.DestructiveRole)
        nao = m.addButton('Cancelar', QMessageBox.RejectRole)
        m.setDefaultButton(nao)
        m.exec_()
        return m.clickedButton() is sim

    def _icone_app(self, tam):
        ic = QIcon.fromTheme('macbook-gravador')
        if ic.isNull():
            ic = QIcon(os.path.join(AQUI, 'macbook-gravador.svg'))
        return ic.pixmap(tam, tam)

    def closeEvent(self, e):
        if self.sessao:
            if self.modo_sessao == 'nova':
                self.concluir_gravacao()
            else:
                self.concluir_edicao()
        elif self.editando:
            self.concluir_edicao()
        for pr in list(self.trabalhos.values()):
            pr.waitForFinished(15000)
        self.tocador.parar()
        super().closeEvent(e)


# ---------------------------------------------------------------- demonstração (capturas)
def criar_demo(indice):
    """Gravações de exemplo, com fala sintética (só para capturas de tela)."""
    if indice.gravacoes:
        return
    p = indice.nova_pasta('Aulas')
    agora = D.agora()
    from datetime import timedelta
    base = D.FalaSintetica(11).ler(D.TAXA * 30)          # 30 s de fala, reaproveitados (rápido)
    for k, (titulo, seg, dias, pasta, fav) in enumerate((
            ('Ideia para o projeto', 48, 0, None, True), ('Reunião de segunda', 95, 1, None, False),
            ('Aula de violão', 64, 3, p['id'], False), ('Lista do mercado', 12, 9, None, False),
            ('Entrevista', 140, 21, p['id'], False))):
        g = indice.nova(pasta=pasta, titulo=titulo)
        g['criada'] = (agora - timedelta(days=dias, hours=k * 2 + 1)).isoformat(timespec='seconds')
        g['favorita'] = fav
        wav = os.path.join(D.dir_temp(), g['id'] + '.wav')
        esc = D.EscritorWav(wav)
        n, ini = seg * D.TAXA * 2, (k * 7 * D.TAXA * 2) % len(base)
        while n > 0:
            q = (base[ini:] + base[:ini])[:min(n, len(base))]
            esc.escrever(q)
            n -= len(q)
        esc.fechar()
        D.gravar_onda(g['id'], esc.picos)
        g['duracao'] = float(seg)
        g['arquivo'] = os.path.relpath(D.codificar(wav, indice.caminho(g)), D.dir_dados())
        indice.gravacoes.append(g)
    indice.contador = 7
    indice.salvar()


def main():
    if '--version' in sys.argv:
        print(__version__)
        return 0
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setApplicationName('macbook-gravador')
    app.setApplicationDisplayName(nome_app())
    app.setDesktopFileName('macbook-gravador')
    ic = QIcon.fromTheme('macbook-gravador')
    if ic.isNull() and os.path.isfile(os.path.join(AQUI, 'macbook-gravador.svg')):
        ic = QIcon(os.path.join(AQUI, 'macbook-gravador.svg'))
    app.setWindowIcon(ic)
    try:
        import macmenu
        macmenu.instalar(app)
    except Exception:
        pass
    if '--demo' in sys.argv:
        criar_demo(D.Indice())
    j = Gravador()
    j.show()
    # SIGTERM (sair da sessão, desligar): fecha direito, e a gravação em andamento é salva
    import signal
    signal.signal(signal.SIGTERM, lambda *_: QTimer.singleShot(0, app.closeAllWindows))
    vigia_sinal = QTimer(interval=500)
    vigia_sinal.timeout.connect(lambda: None)      # deixa o Python atender o sinal
    vigia_sinal.start()
    if '--nova' in sys.argv:
        QTimer.singleShot(300, j.nova_gravacao)
    arqs = [a for a in sys.argv[1:] if not a.startswith('--') and os.path.isfile(a)]
    if arqs:
        QTimer.singleShot(200, lambda: j.importar(arqs))
    return app.exec_()


if __name__ == '__main__':
    sys.exit(main())
