"""Animations de l'application, reprises de celles du site DofusTeam (mêmes courbes et mêmes durées)."""
from PyQt6.QtCore import Qt, QPointF, QRect, QRectF, QEasingCurve, QVariantAnimation
from PyQt6.QtGui import QPainter, QColor, QPen
from PyQt6.QtWidgets import QWidget


def bezier(x1, y1, x2, y2):
    """Équivalent Qt de cubic-bezier(x1, y1, x2, y2) en CSS."""
    c = QEasingCurve(QEasingCurve.Type.BezierSpline)
    c.addCubicBezierSegment(QPointF(x1, y1), QPointF(x2, y2), QPointF(1, 1))
    return c


def ease_out():   return bezier(0.22, 1, 0.36, 1)    # glissements
def ease_pop():   return bezier(0.3, 1.3, 0.5, 1)    # apparition avec léger rebond


class Glide(QWidget):
    """Anneau orange du personnage actif : glisse d'un avatar à l'autre au lieu de sauter."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._name = None; self._target = QRect()
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(240); self._anim.setEasingCurve(ease_out())
        self._anim.valueChanged.connect(lambda r: self.setGeometry(r))
        self.hide()

    def follow(self, name, rect):
        """`name` : perso actif (None = aucun) ; `rect` : place de son avatar. Glisse seulement quand le perso change ;
        un redimensionnement ou un changement de sens de la barre replace l'anneau immédiatement."""
        if name is None:
            self._name = None; self._anim.stop(); self.hide(); return
        if name == self._name and rect == self._target: return
        slide = self._name is not None and name != self._name and self.isVisible()
        self._name, self._target = name, QRect(rect)
        self._anim.stop()
        if slide:
            self._anim.setStartValue(self.geometry()); self._anim.setEndValue(QRect(rect)); self._anim.start()
        else:
            self.setGeometry(rect)
        self.show(); self.lower()          # sous les avatars : icônes et pastilles restent devant

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1); rad = min(r.width(), r.height()) / 2
        p.setBrush(QColor(255, 138, 30, 36)); p.setPen(QPen(QColor("#ff8a1e"), 2)); p.drawRoundedRect(r, rad, rad)


class _Veil(QWidget):
    """Le fond de la fenêtre posé sur la nouvelle page, qui s'efface : la page apparaît en fondu, sans que les textes
    de l'ancienne et de la nouvelle se superposent."""
    def __init__(self, parent, pixmap, geometry):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._pix, self._t = pixmap, 0.0
        self.setGeometry(geometry)
        self._anim = QVariantAnimation(self); self._anim.setStartValue(0.0); self._anim.setEndValue(1.0)
        self._anim.setDuration(200); self._anim.setEasingCurve(ease_out())
        self._anim.valueChanged.connect(self._step); self._anim.finished.connect(self._done)
        self.show(); self.raise_(); self._anim.start()

    def _step(self, t): self._t = t; self.update()
    def _done(self): self.hide(); self.deleteLater()

    def paintEvent(self, _):
        p = QPainter(self); p.setOpacity(max(0.0, 1.0 - self._t))
        p.drawPixmap(0, 0, self._pix)


def fade_in(window, stack, switch):
    """Change de page (`switch()`) et fait apparaître la nouvelle en fondu dans `stack`."""
    for v in window.findChildren(_Veil): v.hide(); v.deleteLater()
    switch()
    page = stack.currentWidget()
    if not window.isVisible() or page is None: return
    area = QRect(stack.mapTo(window, stack.rect().topLeft()), stack.size())
    page.hide(); background = window.grab(area); page.show()      # capture du fond seul
    _Veil(window, background, area)
