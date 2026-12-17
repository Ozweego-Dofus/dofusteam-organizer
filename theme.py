"""Design system partagé DofusTeam Organizer — une seule source de vérité.

Avant : chaque fichier (main/hunt/calibrator/char_selector/invite_dialog/
zaap_dialog/zaap_favorites) redéfinissait sa propre palette + son propre
STYLE + son propre make_avatar(), avec des variations qui divergeaient au
fil des sessions. Tout le monde importe désormais ce module.
"""
from PyQt6.QtWidgets import QPushButton, QLabel, QApplication, QFrame
from PyQt6.QtGui import QPixmap, QFont, QIcon, QImage, QPainter
from PyQt6.QtCore import Qt, QSize, QRect, QRectF, QObject, QEvent, pyqtSignal, QByteArray, QBuffer, QIODevice
from paths import SKIN_DIR
CHECK_URL = (SKIN_DIR / "check.png").as_posix()

# ── Palette (mêmes valeurs que les tokens du site : dofus-team/lib/tokens.ts) ───
BG     = "#080b10"
BG2    = "#0d1117"
BG3    = "#1c2128"
BG4    = "#252d38"
ACC    = "#ff8a1e"
RED    = "#ff5c5c"
GREEN  = "#6dc96d"
GOLD   = "#c8a000"
BLUE   = "#4fa3e0"
TEXT   = "#e8e9ed"
MUT    = "#7a7d8a"
GHOST  = "#3d4250"
BORDER  = "rgba(255,255,255,0.07)"
BORDER2 = "rgba(255,255,255,0.13)"
BORDER3 = "rgba(255,255,255,0.22)"

# Panneaux (langage visuel de la barre flottante) : dégradé sombre + filet fin translucide.
PANEL_GRAD = "qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #1a2029,stop:1 #0f141b)"
PANEL_BORDER = "rgba(255,255,255,0.11)"

# ── Feuille de style globale ────────────────────────────────────────────────────
# Principes : un seul accent (utilisé pour l'action principale + focus/actif),
# le reste reste neutre. Space Mono réservé aux valeurs numériques/compteurs.
STYLE = f"""
QWidget {{ background:{BG}; color:{TEXT}; font-family:'DM Sans','Segoe UI',sans-serif; font-size:13px; }}
QMainWindow, QDialog {{ background:{BG}; }}
QScrollArea {{ background:transparent; border:none; }}
QScrollBar:vertical {{ background:{BG2}; width:4px; border-radius:2px; margin:0; }}
QScrollBar::handle:vertical {{ background:{BG4}; border-radius:2px; min-height:20px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; }}
QPushButton {{ background:{BG3}; color:{TEXT}; border:1px solid {BORDER};
               border-radius:9px; padding:5px 12px; font-size:12px; }}
QPushButton:hover {{ background:{BG4}; border-color:{BORDER2}; }}
QPushButton:pressed {{ background:{BG2}; }}
QLineEdit {{ background:{BG2}; color:{TEXT}; border:1px solid {BORDER2};
             border-radius:10px; padding:5px 10px; }}
QLineEdit:focus {{ border-color:{ACC}; }}
QComboBox {{ background:{BG3}; color:{TEXT}; border:1px solid {BORDER};
             border-radius:6px; padding:4px 10px; }}
QComboBox::drop-down {{ border:none; width:20px; }}
QComboBox QAbstractItemView {{ background:{BG2}; color:{TEXT}; padding:4px; outline:none;
    selection-background-color:{BG4}; selection-color:{TEXT}; border:1px solid {BORDER3}; }}
QListWidget {{ background:{BG2}; border:1px solid {BORDER}; border-radius:8px; }}
QListWidget::item {{ padding:6px; border-radius:5px; }}
QListWidget::item:selected {{ background:rgba(255,138,30,0.14); color:{ACC}; }}
QSlider::groove:horizontal {{ height:3px; background:{BG3}; border-radius:2px; }}
QSlider::handle:horizontal {{ background:{ACC}; width:12px; height:12px; border-radius:6px; margin:-5px 0; }}
QSlider::sub-page:horizontal {{ background:{ACC}; border-radius:2px; }}
QCheckBox {{ spacing:6px; }}
QCheckBox::indicator {{ width:15px; height:15px; border-radius:4px;
    border:1px solid rgba(255,255,255,0.15); background:{BG2}; }}
QCheckBox::indicator:hover {{ border-color:rgba(255,255,255,0.35); }}
QCheckBox::indicator:checked {{ background:{ACC}; border-color:{ACC}; image:url({CHECK_URL}); }}
QPushButton[role="primary"] {{ background:{ACC}; color:#0d1117; border:1px solid {ACC}; font-weight:700; padding:6px 18px; }}
QPushButton[role="primary"]:hover {{ background:#ffa347; border-color:#ffa347; }}
QPushButton[role="primary"]:pressed {{ background:#e87a14; }}
QPushButton[role="primary"]:disabled {{ background:{BG3}; color:{GHOST}; border-color:{BORDER}; }}
QPushButton[role="danger"] {{ background:rgba(255,92,92,0.12); color:{RED}; border:1px solid rgba(255,92,92,0.45); font-weight:700; padding:6px 18px; }}
QPushButton[role="danger"]:hover {{ background:{RED}; color:#0d1117; border-color:{RED}; }}
QSpinBox, QDoubleSpinBox {{ background:{BG2}; color:{TEXT}; border:1px solid {BORDER}; border-radius:6px; padding:4px 8px; }}
QSpinBox:focus, QDoubleSpinBox:focus {{ border-color:{ACC}; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width:0; border:none; }}
QTextEdit, QPlainTextEdit, QTextBrowser {{ background:{BG2}; color:{TEXT}; border:1px solid {BORDER}; border-radius:8px; padding:6px; }}
QTextEdit:focus, QPlainTextEdit:focus {{ border-color:{ACC}; }}
QScrollBar:horizontal {{ background:{BG2}; height:4px; border-radius:2px; margin:0; }}
QScrollBar::handle:horizontal {{ background:{BG4}; border-radius:2px; min-width:20px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width:0; }}
QComboBox:hover {{ border-color:{BORDER2}; }}
QComboBox:focus {{ border-color:{ACC}; }}
QMenu {{ background:{BG2}; color:{TEXT}; border:1px solid {BORDER3}; border-radius:10px; padding:6px; }}
QMenu::item {{ padding:9px 16px; border-radius:7px; font-size:13px; font-weight:600; }}
QMenu::item:selected {{ background:{BG4}; color:{TEXT}; }}
QMenu::separator {{ background:{BORDER}; height:1px; margin:4px 8px; }}
QToolTip {{ background:{BG2}; color:{TEXT}; border:1px solid {BORDER3};
            border-radius:8px; padding:6px 10px; font-size:12px; }}
QStackedWidget > QWidget {{ background:transparent; }}
"""


# ── Chrome additif : sidebar de navigation + header de page ────────────────────
# Additif uniquement — ne redéfinit aucune couleur existante, juste des règles
# de style scoped par objectName pour la nouvelle nav (sidebar + QStackedWidget).
SIDEBAR_STYLE = f"""
#Sidebar {{ background:transparent; border:none; }}   /* fond peint par Sidebar.paintEvent (theme.paint_panel) */
#SidebarGroupLabel {{ color:{MUT}; font-size:11.5px; font-weight:600;
    background:transparent; padding:14px 16px 4px 16px; }}
#SidebarItem {{ background:transparent; color:{MUT}; border:none; border-radius:11px;
    text-align:left; padding:9px 14px; font-size:12.5px; font-weight:600; }}
#SidebarItem:hover {{ background:rgba(255,255,255,0.07); color:{TEXT}; }}
#SidebarItem[active="true"] {{ background:rgba(255,138,30,0.10); color:{TEXT}; border-left:3px solid {ACC}; border-top-left-radius:2px; border-bottom-left-radius:2px; }}
#PageHeader {{ background:transparent; border:none; }}
#PageTitle {{ color:{TEXT}; font-size:24px; font-weight:600; font-family:'Outfit','DM Sans',sans-serif;
    background:transparent; }}
#PageSubtitle {{ color:{MUT}; font-size:12px; background:transparent; }}
"""


def mono(size=11, bold=False):
    f = QFont("Space Mono", size)
    f.setBold(bold)
    return f


def section_label(text):
    """Titre de section discret — sans puce, séparation par soulignement fin."""
    lbl = QLabel(text[:1].upper() + text[1:].lower() if text.isupper() else text)
    lbl.setStyleSheet(f"color:{MUT}; font-size:12.5px; font-weight:600; background:transparent;")
    return lbl


_card_seq = [0]

# Langage visuel de la barre flottante, étendu à toute l'appli : panneaux en dégradé sombre, filet fin translucide,
# coins arrondis et liseré orange en haut des cartes.


def paint_panel(widget, radius=16, line=True):
    """Peint le fond d'un panneau À LA MAIN (dégradé, filet, liseré orange) — strictement le même rendu que la barre
    flottante (_BarFrame), sans dépendre des feuilles de style Qt (un QSS sur une sous-classe de QWidget ne s'applique
    que si WA_StyledBackground est posé, et diffère selon la plateforme)."""
    from PyQt6.QtGui import QPainter, QPainterPath, QLinearGradient, QColor, QPen, QBrush
    from PyQt6.QtCore import QPointF
    p = QPainter(widget); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r = QRectF(widget.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
    rad = min(radius, r.height() / 2, r.width() / 2)
    path = QPainterPath(); path.addRoundedRect(r, rad, rad)
    g = QLinearGradient(r.topLeft(), r.bottomLeft()); g.setColorAt(0, QColor("#1a2029")); g.setColorAt(1, QColor("#0f141b"))
    p.fillPath(path, g)
    p.setPen(QPen(QColor(255, 255, 255, 30), 1)); p.drawPath(path)
    if line:
        a, b = QPointF(r.left() + rad + 4, r.top() + 0.5), QPointF(r.right() - rad - 4, r.top() + 0.5)
        lg = QLinearGradient(a, b)
        lg.setColorAt(0, QColor(255, 138, 30, 0)); lg.setColorAt(0.5, QColor(255, 138, 30, 120)); lg.setColorAt(1, QColor(255, 138, 30, 0))
        p.setPen(QPen(QBrush(lg), 1)); p.drawLine(a, b)
    p.end()


class TopLine(QObject):
    """Fin liseré orange lumineux en haut d'un panneau (comme sur la barre flottante) ; suit le redimensionnement."""
    def __init__(self, panel, inset=14):
        super().__init__(panel)
        self._p, self._inset = panel, inset
        self._l = QFrame(panel); self._l.setFixedHeight(1)
        self._l.setStyleSheet("background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 rgba(255,138,30,0),"
                              "stop:0.5 rgba(255,138,30,110),stop:1 rgba(255,138,30,0));border:none;")
        self._l.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        panel.installEventFilter(self); self._fit()

    def _fit(self):
        self._l.setGeometry(self._inset, 0, max(0, self._p.width() - 2 * self._inset), 1); self._l.raise_()

    def eventFilter(self, o, e):
        if e.type() in (QEvent.Type.Resize, QEvent.Type.Show): self._fit()
        return False


def card(widget):
    """Fond + bordure appliqués uniquement au conteneur — jamais aux enfants.

    Piège Qt : un style non scopé (widget.setStyleSheet("border:...;")) cascade
    vers tous les descendants sans leur propre "border:none" (QLabel, etc.),
    ce qui dessinait un rectangle/rond parasite autour de chaque texte enfant.
    Scoper via #objectName isole la règle au widget ciblé."""
    _card_seq[0] += 1
    name = f"Card{_card_seq[0]}"
    widget.setObjectName(name)
    widget.setStyleSheet(f"QWidget#{name} {{ background:{PANEL_GRAD}; border:1px solid {PANEL_BORDER}; border-radius:14px; }}")
    TopLine(widget)
    return widget


def _hex_to_rgb(hex_color):
    hex_color = hex_color.lstrip("#")
    return tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4))


def glass_card(widget, alpha=0.5):
    """Variante translucide de card() — laisse deviner le fond animé derrière
    (pas de vrai flou, Qt Stylesheets ne le supporte pas, mais la teinte
    semi-transparente + liseré clair suffit à donner l'effet verre).

    Scopé via #objectName (voir card()) pour ne pas faire hériter le border/
    background aux QLabel/QCheckBox enfants."""
    _card_seq[0] += 1
    name = f"Card{_card_seq[0]}"
    widget.setObjectName(name)
    widget.setStyleSheet(f"QWidget#{name} {{ background:{PANEL_GRAD}; border:1px solid {PANEL_BORDER}; border-radius:14px; }}")
    TopLine(widget)
    return widget


_icon_cache = {}


_art_cache = {}


def load_art(filename):
    """Image source pleine résolution d'une icône de skin/, recadrée sur son contenu visible (alpha > 40), en Qt pur.
    Les fichiers n'ont pas tous la même marge transparente (certains ont aussi un halo à alpha quasi nul, ex. icon_zaap) :
    sans recadrage l'icône ressort plus petite que les autres une fois mise à l'échelle."""
    if filename in _art_cache:
        return _art_cache[filename]
    p = SKIN_DIR / filename
    pix = QPixmap(str(p)) if p.exists() else QPixmap()
    if pix.isNull():
        _art_cache[filename] = None
        return None
    try:
        img = pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        w, h = img.width(), img.height()
        ptr = img.constBits(); ptr.setsize(img.sizeInBytes())
        data = bytes(ptr); stride = img.bytesPerLine()
        rows = [y for y in range(h) if max(data[y * stride + 3:y * stride + 4 * w:4]) > 40]
        cols = [x for x in range(w) if max(data[3 + 4 * x::stride]) > 40]
        if rows and cols:
            box = QRect(cols[0], rows[0], cols[-1] - cols[0] + 1, rows[-1] - rows[0] + 1)
            if box != QRect(0, 0, w, h):
                pix = pix.copy(box)
    except Exception:
        pass
    _art_cache[filename] = pix
    return pix


def smooth_scale(src, target):
    """Réduction de qualité : par paliers (÷2 au plus à chaque passe) puis passe finale, ce qui garde les détails
    bien mieux qu'une réduction directe ×3 (flou/escalier sur les contours)."""
    pm = src
    while max(pm.width(), pm.height()) > target * 2:
        pm = pm.scaled(max(1, pm.width() // 2), max(1, pm.height() // 2),
                       Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return pm.scaled(target, target, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


def load_icon(filename, size=18):
    """Icône PNG de skin/ (mise en cache), produite à taille × ratio d'écran pour rester nette sous Windows en mise à l'échelle."""
    key = (filename, size)
    if key in _icon_cache:
        return _icon_cache[key]
    src = load_art(filename)
    if src is None:
        return None
    d = device_ratio()
    pix = smooth_scale(src, round(size * d))
    pix.setDevicePixelRatio(d)
    icon = QIcon(pix)
    _icon_cache[key] = icon
    return icon


_CROWN_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
<path d="M3.2 17.5L2.4 7.6l5.1 4.3L12 4.4l4.5 7.5 5.1-4.3-.8 9.9z" fill="{color}" stroke="#7a5d00" stroke-width="1" stroke-linejoin="round"/>
<rect x="3.4" y="18.6" width="17.2" height="2.6" rx="1.3" fill="{color}" stroke="#7a5d00" stroke-width="1"/>
<circle cx="12" cy="3.6" r="1.7" fill="#fff3b0"/><circle cx="2.2" cy="6.6" r="1.5" fill="#fff3b0"/><circle cx="21.8" cy="6.6" r="1.5" fill="#fff3b0"/>
</svg>"""

_svg_icon_cache = {}


def svg_pixmap(svg_source, size=16, color=GOLD):
    """Rasterise un SVG inline (mise en cache) — évite de bundler un fichier .svg."""
    key = (svg_source, size, color)
    if key in _svg_icon_cache:
        return _svg_icon_cache[key]
    from PyQt6.QtSvg import QSvgRenderer
    from PyQt6.QtGui import QPainter
    data = svg_source.format(color=color).encode("utf-8")
    renderer = QSvgRenderer(data)
    dpr = device_ratio()
    px = max(1, round(size * dpr))
    pix = QPixmap(px, px)
    pix.fill(Qt.GlobalColor.transparent)
    pix.setDevicePixelRatio(dpr)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    _svg_icon_cache[key] = pix
    return pix


def crown_icon(size=16, color=GOLD):
    """Icône couronne (SVG rasterisé) — utilisée pour marquer le chef de groupe."""
    return svg_pixmap(_CROWN_SVG, size, color)


class PrimaryButton(QPushButton):
    """Bouton principal de la charte (comme le site) : fond sombre chaud et contour fin dont la lumière fait le tour
    en 9 s. Le dessin du contour est fait à la main (QConicalGradient), le reste reste du QSS."""
    _buttons = []
    _timer = None
    _angle = 0.0

    def __init__(self, text=""):
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            f"QPushButton {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #2a1a0c,stop:1 #1b1209); color:{TEXT};"
            f" border:none; border-radius:10px; padding:8px 16px 8px 12px; font-weight:700; font-size:12.5px; }}"
            f"QPushButton:hover {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #35210f,stop:1 #22160b); }}"
            f"QPushButton:pressed {{ background:#1b1209; }}")
        PrimaryButton._buttons.append(self)
        if PrimaryButton._timer is None:                 # une seule horloge pour tous les boutons principaux
            from PyQt6.QtCore import QTimer
            PrimaryButton._timer = QTimer()
            PrimaryButton._timer.setInterval(40)
            PrimaryButton._timer.timeout.connect(PrimaryButton._tick)
            PrimaryButton._timer.start()

    @staticmethod
    def _tick():
        PrimaryButton._angle = (PrimaryButton._angle - 360 * 0.04 / 9) % 360
        alive = []
        for b in PrimaryButton._buttons:
            try:
                if b.isVisible(): b.update()
                alive.append(b)
            except RuntimeError:                         # widget C++ déjà détruit
                pass
        PrimaryButton._buttons = alive

    def paintEvent(self, e):
        super().paintEvent(e)
        from PyQt6.QtGui import QConicalGradient, QPainterPath, QPen, QColor
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        g = QConicalGradient(r.center(), PrimaryButton._angle)
        g.setColorAt(0.00, QColor(255, 177, 92, 255)); g.setColorAt(0.12, QColor(255, 138, 30, 200))
        g.setColorAt(0.40, QColor(255, 138, 30, 50)); g.setColorAt(0.88, QColor(255, 138, 30, 50))
        g.setColorAt(1.00, QColor(255, 177, 92, 255))
        path = QPainterPath(); path.addRoundedRect(r, 10, 10)
        p.setPen(QPen(g, 1)); p.drawPath(path); p.end()


def accent_btn(text, fn, color=ACC, icon_file=None, icon_size=22):
    if color == ACC:
        b = PrimaryButton(text)
    else:
        b = QPushButton(text)
        padding = "8px 16px 8px 12px" if icon_file else "6px 16px"
        b.setStyleSheet(
            f"background:{color}; color:{BG}; border:none; border-radius:10px;"
            f"padding:{padding}; font-weight:700; font-size:12px;"
        )
    if icon_file:
        icon = load_icon(icon_file, icon_size)
        if icon:
            b.setIcon(icon)
            b.setIconSize(QSize(icon_size, icon_size))
    b.clicked.connect(fn)
    return b


def ghost_btn(text, fn):
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setStyleSheet(
        f"QPushButton {{ background:{BG3}; color:{TEXT}; border:1px solid {BORDER2};"
        f"border-radius:10px; padding:6px 12px; font-size:12px; font-weight:600; }}"
        f"QPushButton:hover {{ background:{BG4}; }}"
    )
    b.clicked.connect(fn)
    return b


class ClickableAvatar(QLabel):
    """QLabel d'avatar cliquable — utilisé pour basculer homme/femme au clic.

    Le clic n'est émis qu'au relâchement, et seulement si la souris n'a pas
    bougé au-delà du seuil de drag — sinon un glisser-déposer démarré depuis
    l'avatar (le parent gère le drag via l'event qui remonte, non accepté ici)
    basculait aussi le sexe du personnage à chaque tentative de drag."""
    clicked = pyqtSignal()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._press_pos = None

    def mousePressEvent(self, event):
        self._press_pos = event.position().toPoint()
        event.ignore()

    def mouseReleaseEvent(self, event):
        if self._press_pos is not None:
            moved = (event.position().toPoint() - self._press_pos).manhattanLength()
            if moved < QApplication.startDragDistance():
                self.clicked.emit()
        self._press_pos = None
        event.ignore()


_avatar_cache = {}


def device_ratio():
    """Facteur d'échelle de l'écran (1.25 / 1.5 / 2 sous Windows avec mise à l'échelle). Les pixmaps doivent être
    produits à taille × ce facteur puis étiquetés avec setDevicePixelRatio : sinon Qt les génère à la taille logique
    et les étire à l'affichage, d'où des icônes floues/pixélisées."""
    try:
        scr = QApplication.primaryScreen()
        return max(1.0, float(scr.devicePixelRatio())) if scr else 1.0
    except Exception:  # noqa: BLE001
        return 1.0


def make_avatar(classe, size=36, sexe="h"):
    if not classe:
        return None
    key = (classe.lower(), size, sexe)
    if key in _avatar_cache:
        return _avatar_cache[key]
    p = SKIN_DIR / f"{classe.lower()}_{sexe}.png"
    if not p.exists():
        p = SKIN_DIR / f"{classe.lower()}.png"
    if not p.exists():
        return None
    pix = QPixmap(str(p))
    if pix.isNull():
        return None
    d = device_ratio()
    scaled = smooth_scale(pix, round(size * d))
    scaled.setDevicePixelRatio(d)
    _avatar_cache[key] = scaled
    return scaled


def avatar_source(classe, sexe="h"):
    """Pixmap source (pleine résolution) de l'avatar d'une classe, ou None."""
    if not classe:
        return None
    for f in (f"{classe.lower()}_{sexe}.png", f"{classe.lower()}.png"):
        if (SKIN_DIR / f).exists():
            pm = QPixmap(str(SKIN_DIR / f))
            return None if pm.isNull() else pm
    return None


_portrait_cache = {}


def portrait_source(classe, sexe="h"):
    """Illustration de classe en buste (skin/portraits/<classe>_<h|f>.jpg, les mêmes que sur le site), ou None."""
    if not classe:
        return None
    key = (classe.lower(), sexe)
    if key not in _portrait_cache:
        pm = None
        for s in (sexe, "h", "f"):
            p = SKIN_DIR / "portraits" / f"{classe.lower()}_{s}.jpg"
            if p.exists():
                pm = QPixmap(str(p))
                break
        _portrait_cache[key] = None if pm is None or pm.isNull() else pm
    return _portrait_cache[key]


def load_fonts():
    """Charge DM Sans et Space Mono livrées avec l'application (mêmes polices que le site), à appeler une fois
    après la création de QApplication."""
    from PyQt6.QtGui import QFontDatabase
    from paths import RES_DIR
    d = RES_DIR / "fonts"
    if not d.exists():
        return
    for f in sorted(d.glob("*.ttf")):   # DM Sans, Space Mono, Outfit (titres, comme le site)
        QFontDatabase.addApplicationFont(str(f))
