"""Fenêtre rapide « Zaap » de la barre flottante : tous les zaaps, barre de recherche, favoris en tête.

Clic (ou Entrée) sur un zaap -> `on_pick(nom, x, y)` (la barre envoie alors /zaap x y). L'étoile à droite d'une ligne
ajoute ou retire un favori. Les favoris sont toujours affichés en premier, dans l'ordre où ils ont été ajoutés ; la
recherche filtre l'ensemble de la liste (insensible aux accents et à la casse, sur le nom, la région ou les coordonnées).
"""
import math
import unicodedata

from PyQt6.QtCore import Qt, QPoint, QPointF, QRect, QRectF, QSize, QTimer, QElapsedTimer, QPropertyAnimation, QParallelAnimationGroup
from PyQt6.QtGui import QGuiApplication, QPainter, QColor, QFont, QPainterPath, QLinearGradient, QRadialGradient
from PyQt6.QtWidgets import (QWidget, QFrame, QVBoxLayout, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                             QLabel, QStyledItemDelegate)

from anim import ease_out, ease_pop
from theme import ACC, MUT, TEXT, paint_panel, load_art, smooth_scale, device_ratio
from zaap_data import ZAAPS, get_favorites, toggle_favorite

ZAAP_ICON = "icon_zaap_map.png"
_DATA = Qt.ItemDataRole.UserRole          # (nom, x, y) d'un zaap ; None pour un titre de section
_ZAAP = Qt.ItemDataRole.UserRole + 1      # dict du zaap
_FAV = Qt.ItemDataRole.UserRole + 2


def _norm(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower()


def ordered_zaaps(favs, query=""):
    """[(zaap, est_favori)] : favoris d'abord (ordre d'ajout), puis le reste par ordre alphabétique ; filtré par `query`."""
    q = _norm(query.strip())
    fav_rank = {n: i for i, n in enumerate(favs)}

    def match(z):
        if not q: return True
        hay = _norm(f"{z['name']} {z['region']} {z['coords'][0]},{z['coords'][1]} {z['coords'][0]} {z['coords'][1]}")
        return all(part in hay for part in q.split())

    zs = [z for z in ZAAPS if match(z)]
    zs.sort(key=lambda z: (0, fav_rank[z["name"]]) if z["name"] in fav_rank else (1, _norm(z["name"])))
    return [(z, z["name"] in fav_rank) for z in zs]


def _clamp01(v): return max(0.0, min(1.0, v))


def _mix(a, b, t):
    """Couleur intermédiaire entre `a` (t=0) et `b` (t=1)."""
    a, b = QColor(a), QColor(b)
    return QColor(*(round(x + (y - x) * t) for x, y in zip((a.red(), a.green(), a.blue()), (b.red(), b.green(), b.blue()))))


class _Rows(QStyledItemDelegate):
    """Dessine une ligne : icône du zaap, nom, région, étoile. Applique les animations (arrivée en cascade, surlignage
    qui glisse d'un zaap à l'autre, icône qui rebondit, halo du portail, reflet, rebond de l'étoile) dont l'état est
    tenu par la fenêtre."""
    def __init__(self, popup):
        super().__init__(popup); self.popup = popup; self._icons = {}

    def sizeHint(self, opt, index):
        return QSize(0, 46 if index.data(_DATA) else 26)

    def _icon(self, name):
        if name not in self._icons:
            src, d = load_art(name), device_ratio()
            pix = smooth_scale(src, round(30 * d)) if src is not None else None
            if pix is not None: pix.setDevicePixelRatio(d)
            self._icons[name] = pix
        return self._icons[name]

    def _paint_pill(self, p, row_rect):
        """Morceau du surlignage qui passe sur cette ligne (il glisse : il peut être à cheval sur deux lignes)."""
        pill = self.popup.pill_rect(row_rect)
        if pill is None or not pill.intersects(row_rect): return
        p.save(); p.setClipRect(row_rect)
        path = QPainterPath(); path.addRoundedRect(pill, 10, 10)
        p.fillPath(path, QColor(255, 138, 30, 36))
        p.setPen(QColor(255, 138, 30, 90)); p.drawPath(path)
        p.fillRect(QRectF(pill.left(), pill.center().y() - 11, 3, 22), QColor(ACC))
        t = self.popup.since_hover() / 520                              # reflet qui balaie la ligne une fois
        if t < 1:
            x = pill.left() - 80 + (pill.width() + 160) * t
            g = QLinearGradient(x - 40, pill.top(), x + 40, pill.bottom())
            g.setColorAt(0, QColor(255, 255, 255, 0)); g.setColorAt(0.5, QColor(255, 255, 255, 34)); g.setColorAt(1, QColor(255, 255, 255, 0))
            p.fillPath(path, g)
        p.restore()

    def paint(self, p, opt, index):
        p.save(); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(opt.rect)
        self._paint_pill(p, r)
        row = index.row()
        intro = self.popup.intro(row)
        p.setOpacity(intro); p.translate(0, (1 - intro) * 10)
        font = QFont(opt.font)
        data = index.data(_DATA)
        if not data:                                                    # titre de section
            font.setPixelSize(12); font.setBold(True)
            p.setFont(font); p.setPen(QColor(MUT))
            p.drawText(r.adjusted(10, 4, -10, 0), Qt.AlignmentFlag.AlignVCenter, index.data(Qt.ItemDataRole.DisplayRole))
            p.restore(); return
        z, fav, lit = index.data(_ZAAP), index.data(_FAV), self.popup.glow(data[0])
        card = r.adjusted(2, 2, -4, -2)
        hovered = self.popup.current_name() == data[0]
        pix = self._icon(z.get("icon", ZAAP_ICON))
        if pix is not None:
            w, h = pix.width() / pix.devicePixelRatio(), pix.height() / pix.devicePixelRatio()
            center = QPointF(card.left() + 25, card.center().y())
            if lit > 0.001:                                             # halo turquoise qui respire, comme un portail
                breath = 0.5 + 0.5 * math.sin(self.popup.since_hover() / 260)
                radius = 19 + 4 * breath
                halo = QRadialGradient(center, radius)
                halo.setColorAt(0, QColor(40, 230, 225, round((120 + 60 * breath) * lit))); halo.setColorAt(1, QColor(40, 230, 225, 0))
                p.setPen(Qt.PenStyle.NoPen); p.setBrush(halo); p.drawEllipse(center, radius, radius)
            k = 1 + 0.24 * self.popup.pop(lit)                          # l'icône grossit avec un rebond…
            t = self.popup.since_hover() / 450                          # … et se dandine à l'arrivée
            angle = 13 * math.sin(t * 3 * math.pi) * (1 - t) if hovered and t < 1 else 0
            p.save(); p.translate(center); p.rotate(angle)
            p.drawPixmap(QRectF(-w * k / 2, -h * k / 2, w * k, h * k), pix, QRectF(pix.rect()))
            p.restore()
        tx = card.left() + 50 + 6 * lit
        tw = card.right() - 36 - tx
        font.setPixelSize(13); font.setBold(True); p.setFont(font); p.setPen(_mix(TEXT, "#ffb15c", lit))
        fm = p.fontMetrics()
        p.drawText(QRectF(tx, card.top() + 4, tw, 18), Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(z["name"], Qt.TextElideMode.ElideRight, int(tw)))
        font.setPixelSize(11); font.setBold(False); p.setFont(font); p.setPen(_mix(MUT, "#b9bcc7", lit))
        p.drawText(QRectF(tx, card.top() + 21, tw, 16), Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(z["region"], Qt.TextElideMode.ElideRight, int(tw)))
        k = self.popup.star_scale(data[0])
        font.setPixelSize(max(1, round(17 * k))); p.setFont(font)
        p.setPen(QColor("#ffc233") if fav else QColor(255, 255, 255, round(45 + 90 * lit)))
        p.drawText(QRectF(card.right() - 34, card.top(), 30, card.height()), Qt.AlignmentFlag.AlignCenter,
                   "★" if fav else "☆")
        p.restore()


class ZaapQuickPopup(QFrame):
    WIDTH, HEIGHT = 320, 440
    STAR_ZONE = 42      # largeur cliquable de l'étoile, au bord droit de la ligne

    def __init__(self, config, on_pick, on_manage, parent=None, embedded=False):
        """`embedded` : la même liste posée dans une page (page Zaap) au lieu d'une fenêtre qui s'ouvre sur la barre :
        pas d'en-tête ni de « Gérer les favoris », la liste reste ouverte après un clic."""
        if embedded:
            super().__init__(parent)
        else:
            super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.embedded = embedded
        self.config, self.on_pick, self.on_manage = config, on_pick, on_manage
        self.setStyleSheet(
            f"QLabel{{background:transparent;color:{MUT};font-size:11px;}}"
            f"QLabel#title{{color:{TEXT};font-size:15px;font-weight:700;}}"
            f"QLineEdit{{background:#0b0f14;color:{TEXT};border:1px solid rgba(255,255,255,0.12);border-radius:9px;"
            "padding:8px 10px;font-size:13px;}"
            f"QLineEdit:focus{{border-color:{ACC};}}"
            "QListWidget{background:transparent;border:none;outline:0;}"
            "QScrollBar:vertical{background:transparent;width:8px;margin:2px;}"
            "QScrollBar::handle:vertical{background:rgba(255,255,255,0.22);border-radius:3px;min-height:30px;}"
            "QScrollBar::handle:vertical:hover{background:rgba(255,138,30,0.6);}"
            "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical,QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:none;height:0;}"
            f"QPushButton{{background:transparent;color:{MUT};border:none;font-size:11px;padding:4px 8px;}}"
            f"QPushButton:hover{{color:{ACC};}}")
        # état des animations
        self._clock = QElapsedTimer(); self._clock.start()
        self._glow, self._stars = {}, {}        # nom -> intensité du surlignage / début du rebond de l'étoile (ms)
        self._cascade = True; self._intro_at = 0; self._last = 0
        self._pill_y = None; self._hover_name = None; self._hover_at = 0; self._pop_curve = ease_pop()
        self._timer = QTimer(self); self._timer.setInterval(16); self._timer.timeout.connect(self._tick)

        lay = QVBoxLayout(self); lay.setContentsMargins(10, 12, 10, 8); lay.setSpacing(8)
        head_box = QWidget(); head_box.setStyleSheet("background:transparent;")
        head = QHBoxLayout(head_box); head.setContentsMargins(4, 0, 4, 0); head.setSpacing(8)
        art = load_art(ZAAP_ICON)
        if art is not None:
            logo = QLabel(); d = device_ratio(); pix = smooth_scale(art, round(24 * d)); pix.setDevicePixelRatio(d)
            logo.setPixmap(pix); head.addWidget(logo)
        title = QLabel("Zaap"); title.setObjectName("title"); head.addWidget(title); head.addStretch()
        self.count = QLabel(""); head.addWidget(self.count)
        lay.addWidget(head_box)
        head_box.setVisible(not embedded)

        self.search = QLineEdit(); self.search.setPlaceholderText("Rechercher un zaap, une région…")
        self.search.setClearButtonEnabled(True); self.search.textChanged.connect(self._on_search)
        lay.addWidget(self.search)

        self.list = QListWidget(); self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setItemDelegate(_Rows(self)); self.list.setMouseTracking(True)
        self.list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.list.itemEntered.connect(lambda it: it.data(_DATA) and self.list.setCurrentItem(it))
        self.list.currentItemChanged.connect(lambda *_: self._wake())
        self.list.itemClicked.connect(self._pick)
        self.list.viewport().installEventFilter(self)
        lay.addWidget(self.list, 1)

        foot = QHBoxLayout(); foot.setContentsMargins(0, 0, 0, 0); foot.addStretch()
        manage = QPushButton("⭐  Gérer les favoris"); manage.setCursor(Qt.CursorShape.PointingHandCursor)
        manage.clicked.connect(lambda: (self.close(), self.on_manage()))
        foot.addWidget(manage)
        if not embedded: lay.addLayout(foot)
        else: manage.hide()
        self.search.installEventFilter(self)
        self._fill()

    def paintEvent(self, _):
        paint_panel(self, 14)

    # ── Animations ──────────────────────────────────────────────────
    def intro(self, row):
        """Avancement (0 → 1) de l'arrivée d'une ligne : en cascade à l'ouverture, d'un bloc pendant une recherche."""
        delay = min(row, 9) * 28 if self._cascade else 0
        t = _clamp01((self._clock.elapsed() - self._intro_at - delay) / (220 if self._cascade else 140))
        return 1 - (1 - t) ** 3

    def glow(self, name): return self._glow.get(name, 0.0)

    def pop(self, lit): return self._pop_curve.valueForProgress(_clamp01(lit))

    def current_name(self): return self._hover_name

    def since_hover(self):
        """Temps (ms) écoulé depuis que le surlignage est arrivé sur le zaap courant."""
        return self._clock.elapsed() - self._hover_at

    def pill_rect(self, row_rect):
        """Surlignage en coordonnées de la liste ; `row_rect` donne la largeur d'une ligne."""
        if self._pill_y is None: return None
        return QRectF(row_rect.left() + 2, self._pill_y - self.list.verticalScrollBar().value() + 2, row_rect.width() - 6, 42)

    def _target_y(self):
        it = self.list.currentItem()
        if it is None or not it.data(_DATA): return None
        return self.list.visualItemRect(it).top() + self.list.verticalScrollBar().value()

    def star_scale(self, name):
        """Rebond de l'étoile après un clic."""
        if name not in self._stars: return 1.0
        t = (self._clock.elapsed() - self._stars[name]) / 320
        if t >= 1: del self._stars[name]; return 1.0
        return 1.0 + 0.55 * (1 - t) * (1 if t < 0.6 else -0.3)

    def _wake(self):
        if not self._timer.isActive():
            self._last = self._clock.elapsed(); self._timer.start()

    def _tick(self):
        now = self._clock.elapsed(); dt = now - self._last; step = dt / 160; self._last = now
        it = self.list.currentItem()
        current = it.data(_DATA)[0] if it is not None and it.data(_DATA) else None
        if current != self._hover_name:
            self._hover_name, self._hover_at = current, now
        target = self._target_y()
        if target is None: self._pill_y = None
        elif self._pill_y is None: self._pill_y = target
        else:                                                   # le surlignage rattrape le zaap survolé en glissant
            self._pill_y += (target - self._pill_y) * (1 - math.exp(-dt / 55))
            if abs(target - self._pill_y) < 0.5: self._pill_y = target
        moving = False
        for name in set(self._glow) | ({current} if current else set()):
            v, goal = self._glow.get(name, 0.0), 1.0 if name == current else 0.0
            v = min(goal, v + step) if goal > v else max(goal, v - step)
            moving |= v != goal
            if v <= 0: self._glow.pop(name, None)
            else: self._glow[name] = v
        self.list.viewport().update()
        # tant qu'un zaap est surligné, le halo du portail continue de respirer
        if not (current or moving or self._stars or now - self._intro_at < 520): self._timer.stop()

    def replay_intro(self):
        """Rejoue l'arrivée en cascade (page Zaap : à chaque fois qu'on l'ouvre)."""
        self._cascade = True; self._intro_at = self._clock.elapsed(); self._wake()

    def hideEvent(self, ev):
        self._timer.stop(); super().hideEvent(ev)

    # ── Contenu ─────────────────────────────────────────────────────
    def eventFilter(self, obj, ev):
        # Flèches / Entrée dans la barre de recherche pilotent la liste sans quitter le champ.
        if obj is self.search and ev.type() == ev.Type.KeyPress:
            k = ev.key()
            if k in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                step = 1 if k == Qt.Key.Key_Down else -1
                r = self.list.currentRow() + step
                while 0 <= r < self.list.count() and not self.list.item(r).data(_DATA): r += step
                if 0 <= r < self.list.count(): self.list.setCurrentRow(r)
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if self.list.currentItem(): self._pick(self.list.currentItem())
                return True
        # Clic sur l'étoile : bascule le favori sans lancer le zaap.
        if obj is self.list.viewport() and ev.type() in (ev.Type.MouseButtonPress, ev.Type.MouseButtonRelease,
                                                         ev.Type.MouseButtonDblClick):
            pos = ev.position().toPoint()
            it = self.list.itemAt(pos)
            if it is not None and it.data(_DATA) and pos.x() >= self.list.viewport().width() - self.STAR_ZONE:
                if ev.type() == ev.Type.MouseButtonRelease and ev.button() == Qt.MouseButton.LeftButton:
                    self._toggle(it.data(_DATA)[0])
                return True
        return super().eventFilter(obj, ev)

    def _toggle(self, name):
        scroll = self.list.verticalScrollBar().value()
        toggle_favorite(self.config, name)
        self._stars[name] = self._clock.elapsed()
        self._fill(animate=False)
        self.list.verticalScrollBar().setValue(scroll)

    def _on_search(self, _):
        self._cascade = False; self._intro_at = self._clock.elapsed()
        self._fill(animate=False)

    def _add_header(self, text):
        it = QListWidgetItem(text); it.setFlags(Qt.ItemFlag.NoItemFlags); self.list.addItem(it)

    def _fill(self, animate=True):
        rows = ordered_zaaps(get_favorites(self.config), self.search.text())
        self._pill_y = None                                     # nouvelle liste : le surlignage se replace sans glisser
        self.list.clear()
        previous = None
        for z, is_fav in rows:
            if is_fav != previous:
                if is_fav: self._add_header("Favoris")
                elif previous: self._add_header("Tous les zaaps")
                previous = is_fav
            x, y = z["coords"]
            it = QListWidgetItem()
            it.setData(_DATA, (z["name"], x, y)); it.setData(_ZAAP, z); it.setData(_FAV, is_fav)
            self.list.addItem(it)
        for r in range(self.list.count()):
            if self.list.item(r).data(_DATA): self.list.setCurrentRow(r); break
        self.count.setText(f"{len(rows)} zaap{'s' if len(rows) > 1 else ''}" if rows else "Aucun résultat")
        self._wake()

    def _pick(self, item):
        data = item.data(_DATA)
        if not data: return
        if not self.embedded: self.close()
        self.on_pick(*data)

    def popup_at(self, anchor_widget, vertical=False):
        """Ouvre la fenêtre contre `anchor_widget` (à droite si la barre est verticale, sinon dessous ou dessus selon la
        place), sans jamais sortir de l'écran."""
        r = anchor_widget.rect()
        scr = QGuiApplication.screenAt(anchor_widget.mapToGlobal(r.center())) or QGuiApplication.primaryScreen()
        sg = scr.availableGeometry()
        slide = QPoint(-14, 0) if vertical else QPoint(0, -14)        # arrive depuis la barre
        if vertical:
            p = anchor_widget.mapToGlobal(QPoint(r.right() + 8, r.top()))
        else:
            p = anchor_widget.mapToGlobal(QPoint(r.left(), r.bottom() + 8))
            if p.y() + self.HEIGHT > sg.bottom():
                p = anchor_widget.mapToGlobal(QPoint(r.left(), r.top() - self.HEIGHT - 8))
                slide = QPoint(0, 14)
        x = max(sg.left() + 4, min(p.x(), sg.right() - self.WIDTH - 4))
        y = max(sg.top() + 4, min(p.y(), sg.bottom() - self.HEIGHT - 4))
        end = QPoint(x, y)
        self._cascade = True; self._intro_at = self._clock.elapsed()
        self.move(end + slide); self.setWindowOpacity(0.0); self.show()
        group = QParallelAnimationGroup(self)
        for prop, a, b, ms, curve in ((b"pos", end + slide, end, 260, ease_pop()), (b"windowOpacity", 0.0, 1.0, 150, ease_out())):
            an = QPropertyAnimation(self, prop, group)
            an.setStartValue(a); an.setEndValue(b); an.setDuration(ms); an.setEasingCurve(curve); group.addAnimation(an)
        group.start(QParallelAnimationGroup.DeletionPolicy.DeleteWhenStopped)
        self._wake(); self.search.setFocus(); self.activateWindow()
