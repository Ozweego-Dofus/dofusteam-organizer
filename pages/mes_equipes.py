"""Page "Mes équipes" — presets rapides, ordre d'initiative, actions de fenêtre.

Réutilise la logique métier existante (DofusLogic.apply_preset/sort_taskbar,
ScanThread, PresetEditor, InviteDialog) sans réécriture — cette page assemble
des widgets autour d'elle, tout le calcul reste dans main.py/dofus_logic.
"""
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton, QScrollArea, QApplication,
)
from PyQt6.QtCore import Qt, QSize, pyqtSignal, QMimeData, QTimer, QRectF, QPointF, QVariantAnimation, QEasingCurve
from PyQt6.QtGui import QIcon, QDrag, QPainter, QPainterPath, QColor, QPen, QFont, QLinearGradient

from theme import TEXT, MUT, BG, BG2, BG3, ACC, GREEN, GOLD, BORDER, section_label, glass_card, accent_btn, ghost_btn, make_avatar, ClickableAvatar, crown_icon, portrait_source, device_ratio

MAX_SLOTS = 8
CARD_W, CARD_H = 132, 176
AVATAR_SIZE = 60


def _make_header(title, subtitle):
    header = QWidget()
    header.setObjectName("PageHeader")
    lay = QVBoxLayout(header)
    lay.setContentsMargins(24, 18, 24, 14)
    lay.setSpacing(2)
    t = QLabel(title)
    t.setObjectName("PageTitle")
    lay.addWidget(t)
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("PageSubtitle")
        s.setWordWrap(True)
        lay.addWidget(s)
    return header


class TeamSlotCard(QWidget):
    """Une position dans l'ordre d'initiative (config["custom_order"]) : carte avec l'illustration de la classe (les
    mêmes que sur le site), numéro, nom, classe et état de la fenêtre. Clic = homme / femme ; glisser = réordonner ;
    en mode « sélection » (bouton « Définir le chef »), un clic élit le chef. Survol : la carte monte de 2 px et une
    lueur orange monte du bas (même survol que les cartes du site)."""

    sig_leader = pyqtSignal(str)
    sig_sexe = pyqtSignal()  # sexe changé : la navbar doit refléter le nouvel avatar
    sig_reorder = pyqtSignal(str, str, bool)  # (nom glissé, nom cible, insérer après) — direct, sans passer par un preset

    def __init__(self, name, classe, pos_num, config=None, live=False, is_leader=False, parent=None):
        super().__init__(parent)
        self.name = name
        self.classe = classe
        self.config = config
        self.live = live
        self.is_leader = is_leader
        self.pos_num = pos_num
        self._select_mode = False
        self._drop = False
        self._press_pos = None
        self._hover = 0.0
        self.setAcceptDrops(True)
        self.setFixedSize(CARD_W, CARD_H)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Clic : homme / femme · glisser : changer l'ordre")
        self._anim = QVariantAnimation(self, duration=320, easingCurve=QEasingCurve(QEasingCurve.Type.OutCubic))
        self._anim.valueChanged.connect(self._on_hover_value)

    def _on_hover_value(self, v):
        self._hover = float(v)
        self.update()

    def _hover_to(self, target):
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(float(target))
        self._anim.start()

    def enterEvent(self, e):
        self._hover_to(1)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover_to(0)
        super().leaveEvent(e)

    def set_pos_num(self, n):
        self.pos_num = n
        self.update()

    def _sexe(self):
        return self.config.get("sexes", {}).get(self.name, "h") if self.config is not None else "h"

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        lift = 2 * self._hover
        r = QRectF(1, 3 - lift, self.width() - 2, self.height() - 4)
        path = QPainterPath(); path.addRoundedRect(r, 14, 14)
        p.fillPath(path, QColor(BG2))
        p.save(); p.setClipPath(path)
        src = portrait_source(self.classe, self._sexe())
        if src is not None:                                         # image en « cover », cadrée sur le haut (visage)
            k = max(r.width() / src.width(), r.height() / src.height())
            w, h = src.width() * k, src.height() * k
            p.drawPixmap(QRectF(r.center().x() - w / 2, r.top() - (h - r.height()) * 0.15, w, h), src, QRectF(src.rect()))
        else:
            f = QFont(self.font()); f.setPixelSize(34); p.setFont(f); p.setPen(QColor(MUT))
            p.drawText(r.adjusted(0, 0, 0, -40), Qt.AlignmentFlag.AlignCenter, "?")
        g = QLinearGradient(0, r.top() + r.height() * 0.42, 0, r.bottom())
        g.setColorAt(0, QColor(8, 11, 16, 0)); g.setColorAt(1, QColor(8, 11, 16, 245))
        p.fillRect(r, g)
        if self._hover > 0.001:                                     # lueur du jeu qui monte du bas
            glow = QLinearGradient(0, r.bottom(), 0, r.bottom() - 70)
            glow.setColorAt(0, QColor(255, 138, 30, round(90 * self._hover))); glow.setColorAt(1, QColor(255, 138, 30, 0))
            p.fillRect(r, glow)
        p.restore()
        if self._drop or self._select_mode:
            pen = QPen(QColor(ACC), 2 if self._drop else 1.2)
            if self._select_mode and not self._drop: pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen); p.drawPath(path)
        else:
            p.setPen(QPen(QColor(255, 255, 255, 18 + round(16 * self._hover)), 1)); p.drawPath(path)
        f = QFont(self.font())
        f.setFamily("Outfit"); f.setPixelSize(12); f.setBold(True); p.setFont(f)     # numéro d'initiative
        num = QRectF(r.left() + 8, r.top() + 8, 24, 20)
        bg = QPainterPath(); bg.addRoundedRect(num, 7, 7)
        p.fillPath(bg, QColor(8, 11, 16, 200)); p.setPen(QColor(255, 255, 255, 40)); p.drawPath(bg)
        p.setPen(QColor(TEXT)); p.drawText(num, Qt.AlignmentFlag.AlignCenter, str(self.pos_num))
        if self.is_leader:                                          # étiquette « Chef »
            f2 = QFont(self.font()); f2.setPixelSize(11); f2.setBold(True); p.setFont(f2)
            tw = p.fontMetrics().horizontalAdvance("Chef") + 30
            tag = QRectF(r.right() - 8 - tw, r.top() + 8, tw, 20)
            tp = QPainterPath(); tp.addRoundedRect(tag, 7, 7)
            p.fillPath(tp, QColor(255, 138, 30, 225))
            p.drawPixmap(QRectF(tag.left() + 6, tag.top() + 3, 14, 14), (cp := crown_icon(14, "#1b1209")), QRectF(cp.rect()))
            p.setPen(QColor("#1b1209")); p.drawText(tag.adjusted(22, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter, "Chef")
        f.setPixelSize(14); f.setBold(True); p.setFont(f); p.setPen(QColor(TEXT))
        fm = p.fontMetrics()
        p.drawText(QRectF(r.left() + 10, r.bottom() - 42, r.width() - 20, 20), Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(self.name, Qt.TextElideMode.ElideRight, int(r.width() - 20)))
        f3 = QFont(self.font()); f3.setFamily("DM Sans"); f3.setPixelSize(11); p.setFont(f3)
        x = r.left() + 10
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(GREEN if self.live else "#3a4152"))
        p.drawEllipse(QPointF(x + 3.5, r.bottom() - 13), 3.5, 3.5)
        cls = (self.classe or "Classe ?").capitalize()
        sub = f"{cls} · {'ouverte' if self.live else 'fermée'}"
        p.setPen(QColor(MUT))
        p.drawText(QRectF(x + 12, r.bottom() - 22, r.width() - 32, 18), Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(sub, Qt.TextElideMode.ElideRight, int(r.width() - 32)))
        p.end()

    def _toggle_sexe(self):
        sexes = self.config.get("sexes",{})
        sexes[self.name] = "f" if sexes.get(self.name,"h")=="h" else "h"
        self.config.set("sexes",sexes); self.config.save()
        self.update()
        self.sig_sexe.emit()

    def mousePressEvent(self, e):
        if self._select_mode and e.button() == Qt.MouseButton.LeftButton:
            self.sig_leader.emit(self.name)
            return
        if e.button() == Qt.MouseButton.LeftButton:
            self._press_pos = e.position().toPoint()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if self._press_pos is not None and e.button() == Qt.MouseButton.LeftButton and self.config is not None:
            self._press_pos = None
            self._toggle_sexe()
        super().mouseReleaseEvent(e)

    def mouseMoveEvent(self, e):
        if self._select_mode or self._press_pos is None or not (e.buttons() & Qt.MouseButton.LeftButton):
            super().mouseMoveEvent(e)
            return
        if (e.position().toPoint() - self._press_pos).manhattanLength() < QApplication.startDragDistance():
            super().mouseMoveEvent(e)
            return
        drag = QDrag(self)
        mime = QMimeData()
        mime.setText(self.name)
        drag.setMimeData(mime)
        drag.setPixmap(self.grab())
        drag.setHotSpot(e.position().toPoint())
        self._press_pos = None
        drag.exec(Qt.DropAction.MoveAction)

    def dragEnterEvent(self, e):
        if self._select_mode:
            return
        if e.mimeData().hasText() and e.mimeData().text() != self.name:
            e.acceptProposedAction()
            self._drop = True; self.update()

    def dragMoveEvent(self, e):
        if self._select_mode:
            return
        src = e.mimeData().text() if e.mimeData().hasText() else ""
        if not src or src == self.name:
            return
        # Pas de déplacement live des tuiles ici : dragMoveEvent est appelé DEPUIS la boucle imbriquée de QDrag.exec(),
        # et reparenter des widgets à ce moment-là corrompt l'état drag/drop de Qt (drop annulé en silence).
        # Le réordonnancement réel se fait uniquement dans dropEvent.
        e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._drop = False; self.update()

    def dropEvent(self, e):
        self._drop = False; self.update()
        src = e.mimeData().text()
        if src and src != self.name:
            after = e.position().x() > self.width() / 2
            self.sig_reorder.emit(src, self.name, after)
        e.acceptProposedAction()

    def set_select_mode(self, on):
        self._select_mode = on
        self.setToolTip("Clique pour en faire le chef" if on else "Clic : homme / femme · glisser : changer l'ordre")
        self.update()


class _EmptySlot(QWidget):
    """Place libre : cadre en pointillés, même taille que les cartes."""
    def __init__(self, pos_num, parent=None):
        super().__init__(parent)
        self.pos_num = pos_num
        self.setFixedSize(CARD_W, CARD_H)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(1, 3, self.width() - 2, self.height() - 4)
        pen = QPen(QColor(255, 255, 255, 34), 1); pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen); p.drawRoundedRect(r, 14, 14)
        f = QFont(self.font()); f.setPixelSize(26); p.setFont(f); p.setPen(QColor(MUT))
        p.drawText(r.adjusted(0, 0, 0, -18), Qt.AlignmentFlag.AlignCenter, "+")
        f.setPixelSize(12); p.setFont(f)
        p.drawText(r.adjusted(0, 34, 0, 0), Qt.AlignmentFlag.AlignCenter, "Libre")
        p.end()


class _PresetPill(QPushButton):
    def __init__(self, name, subtitle, active=False, icon_pix=None, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setText(f"{name}\n{subtitle}" if subtitle else name)
        if icon_pix:
            self.setIcon(QIcon(icon_pix))
            self.setIconSize(QSize(22, 22))
        border = f"2px solid {ACC}" if active else f"1px solid {BORDER}"
        fg = TEXT if active else MUT
        self.setStyleSheet(
            f"QPushButton {{ background:{BG2}; color:{fg}; border:none; border-bottom:{border};"
            f"border-radius:0px; padding:6px 16px; font-size:12px; font-weight:700; text-align:left; }}"
            f"QPushButton:hover {{ color:{ACC}; }}"
        )


class MesEquipesPage(QWidget):
    """Page principale — presets rapides + ordre d'initiative + actions de fenêtre."""

    # Émis quand l'ordre des persos change (preset appliqué, ordre d'initiative
    # modifié) — MainWindow s'y connecte pour rafraîchir la bande d'avatars de la
    # mini-toolbar, qui n'est sinon reconstruite qu'après un scan de fenêtres.
    order_changed = pyqtSignal()

    def __init__(self, config, logic, parent=None):
        super().__init__(parent)
        self.config = config
        self.logic = logic
        self._scan_thread = None
        self._select_mode = False
        self._slot_cards = []
        self._slot_widgets = {}
        self._committed_order = []
        self._expanded_preset = None
        self._build()
        self.refresh()

    # ── construction ────────────────────────────────────────────────────
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        lay.addWidget(_make_header(
            "Mes équipes",
            "Applique un preset, vérifie l'ordre d'initiative et gère tes fenêtres Dofus.",
        ))

        body = QWidget()
        body.setStyleSheet("background:transparent;")
        body_lay = QHBoxLayout(body)
        body_lay.setContentsMargins(24, 18, 24, 18)
        body_lay.setSpacing(16)

        body_lay.addWidget(self._build_left(), stretch=1)
        body_lay.addWidget(self._build_right(), stretch=0, alignment=Qt.AlignmentFlag.AlignTop)

        lay.addWidget(body, stretch=1)

    def _build_left(self):
        left = QWidget()
        left.setStyleSheet("background:transparent;")
        llay = QVBoxLayout(left)
        llay.setContentsMargins(0, 0, 0, 0)
        llay.setSpacing(18)

        # Presets compacts en onglets (pills horizontales)
        llay.addWidget(section_label("Presets"))
        pills_scroll = QScrollArea()
        pills_scroll.setWidgetResizable(True)
        pills_scroll.setFixedHeight(72)
        pills_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        pills_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        pills_container = QWidget()
        self.pills_lay = QHBoxLayout(pills_container)
        self.pills_lay.setContentsMargins(2, 2, 2, 2)
        self.pills_lay.setSpacing(8)
        pills_scroll.setWidget(pills_container)
        llay.addWidget(pills_scroll)

        # Aperçu déplié d'un preset (▾ sur sa pastille) — montre l'ordre sans
        # ouvrir l'éditeur complet.
        self.preview_panel = QWidget()
        self.preview_panel.setStyleSheet(f"background:{BG2}; border-radius:8px;")
        self._preview_lay = QHBoxLayout(self.preview_panel)
        self._preview_lay.setContentsMargins(10, 8, 10, 8)
        self._preview_lay.setSpacing(6)
        self.preview_panel.hide()
        llay.addWidget(self.preview_panel)

        # Ordre d'initiative
        order_header = QHBoxLayout()
        order_header.setSpacing(6)
        order_header.addWidget(section_label("Ordre d'initiative"))
        info = QLabel("ⓘ")
        info.setStyleSheet(f"color:{MUT};font-size:11px;background:transparent;")
        info.setToolTip("Ordre dans lequel les personnages sont ciblés au tour par tour (touches Suivant/Précédent).")
        order_header.addWidget(info)
        order_header.addStretch()
        order_header.addWidget(ghost_btn("Modifier l'ordre", self._edit_order))
        llay.addLayout(order_header)

        # 2 lignes de 4 — tient dans la largeur minimale de la fenêtre sans
        # scroll horizontal (CARD_W=84 * 4 + espacements reste confortable).
        slots_container = QWidget()
        slots_container.setStyleSheet("background:transparent;")
        self.slots_lay = QGridLayout(slots_container)
        self.slots_lay.setContentsMargins(2, 2, 2, 2)
        self.slots_lay.setSpacing(10)
        llay.addWidget(slots_container)

        llay.addStretch()
        return left

    def _build_right(self):
        right = QWidget()
        right.setFixedWidth(220)
        right.setStyleSheet("background:transparent;")
        rlay = QVBoxLayout(right)
        rlay.setContentsMargins(0, 0, 0, 0)
        rlay.setSpacing(16)

        rlay.addWidget(self._window_card())
        rlay.addWidget(self._group_card())
        rlay.addStretch()
        return right

    def _window_card(self):
        c = glass_card(QWidget())
        clay = QVBoxLayout(c)
        clay.setContentsMargins(16, 14, 16, 14)
        clay.setSpacing(10)

        clay.addWidget(section_label("Fenêtre"))
        clay.addWidget(ghost_btn("Scanner les fenêtres", self._scan))
        clay.addWidget(ghost_btn("Trier la barre Windows", self._sort_taskbar))

        self.status_lbl = QLabel("—")
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setStyleSheet(f"color:{MUT}; font-size:11px; background:transparent;")
        clay.addWidget(self.status_lbl)

        return c

    def _group_card(self):
        c = glass_card(QWidget())
        clay = QVBoxLayout(c)
        clay.setContentsMargins(16, 14, 16, 14)
        clay.setSpacing(10)

        clay.addWidget(section_label("Groupe"))
        clay.addWidget(accent_btn("Invitation de groupe", self._open_invite, icon_file="icon_group.png"))

        self.chef_btn = ghost_btn("Définir le chef", self._arm_leader_select)
        clay.addWidget(self.chef_btn)

        self.leader_row = QWidget()
        lr = QHBoxLayout(self.leader_row)
        lr.setContentsMargins(4, 2, 4, 2)
        lr.setSpacing(8)

        self.leader_av = ClickableAvatar()
        self.leader_av.setFixedSize(26, 26)
        self.leader_av.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.leader_av.setStyleSheet(f"background:{BG3}; border-radius:13px;")
        lr.addWidget(self.leader_av)

        self.leader_crown = QLabel()
        self.leader_crown.setFixedSize(14, 14)
        self.leader_crown.setStyleSheet("background:transparent;")
        lr.addWidget(self.leader_crown)

        self.leader_name_lbl = QLabel("Aucun chef désigné")
        self.leader_name_lbl.setStyleSheet(f"color:{MUT}; font-size:11.5px; font-weight:600; background:transparent;")
        lr.addWidget(self.leader_name_lbl, stretch=1)

        clay.addWidget(self.leader_row)

        return c

    # ── rafraîchissement ────────────────────────────────────────────────
    def refresh(self):
        self._refresh_pills()
        self._refresh_slots()
        self._refresh_status()
        self._refresh_leader_display()

    def _refresh_pills(self):
        while self.pills_lay.count():
            item = self.pills_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        presets = self.config.get("presets", [])
        if not presets:
            empty = QLabel("Aucun preset pour l'instant — règle l'ordre via « Modifier l'ordre » et enregistre-le,\n"
                           "tu le retrouveras ici, applicable en un clic.")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(f"color:{MUT}; font-size:11.5px; background:transparent; border:1px dashed rgba(255,255,255,0.16);"
                                "border-radius:12px; padding:6px 14px;")
            self.pills_lay.addWidget(empty)
        else:
            classes = self.config.get("classes", {})
            sexes = self.config.get("sexes", {})
            for i, p in enumerate(presets):
                p_order = p.get("order", [])
                subtitle = f"{len(p_order)} position(s)"
                icon_pix = make_avatar(classes.get(p_order[0], ""), 22, sexes.get(p_order[0], "h")) if p_order else None
                pill = _PresetPill(p.get("name", "?"), subtitle, active=(i == 0), icon_pix=icon_pix)
                pill.clicked.connect(lambda _, pp=p: self._apply_preset(pp))
                pill.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                pill.customContextMenuRequested.connect(lambda _pos, idx=i, pl=pill: self._preset_menu(idx, pl))
                rm = QPushButton("✕")
                rm.setFixedSize(20, 20)
                rm.setToolTip("Supprimer ce preset")
                rm.setCursor(Qt.CursorShape.PointingHandCursor)
                rm.setStyleSheet(
                    f"QPushButton{{background:transparent;color:{MUT};border:none;font-size:11px;}}"
                    f"QPushButton:hover{{color:#ff5c5c;}}"
                )
                rm.clicked.connect(lambda _, idx=i: self._delete_preset(idx))
                dep = QPushButton("▾")
                dep.setFixedSize(20, 20)
                dep.setToolTip("Déplier — voir l'ordre de ce preset")
                dep.setCursor(Qt.CursorShape.PointingHandCursor)
                dep.setStyleSheet(
                    f"QPushButton{{background:transparent;color:{MUT};border:none;font-size:11px;}}"
                    f"QPushButton:hover{{color:{ACC};}}"
                )
                dep.clicked.connect(lambda _, idx=i: self._toggle_preview(idx))
                cell = QWidget()
                cell.setStyleSheet("background:transparent;")
                cl = QHBoxLayout(cell)
                cl.setContentsMargins(0, 0, 0, 0)
                cl.setSpacing(2)
                cl.addWidget(pill)
                cl.addWidget(dep, alignment=Qt.AlignmentFlag.AlignTop)
                cl.addWidget(rm, alignment=Qt.AlignmentFlag.AlignTop)
                self.pills_lay.addWidget(cell)
        self.pills_lay.addStretch()
        if self._expanded_preset is not None and self._expanded_preset < len(presets):
            self._show_preview(self._expanded_preset)
        else:
            self._expanded_preset = None
            self.preview_panel.hide()

    def _refresh_slots(self):
        while self.slots_lay.count():
            item = self.slots_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._slot_cards = []
        self._slot_widgets = {}
        order = self.config.get("custom_order", [])
        self._committed_order = list(order)
        classes = self.config.get("classes", {})
        live_names = {a.get("name") for a in (self.logic.all_accounts or []) if a.get("hwnd")}
        leader_name = self.config.get("leader_name", "")
        for i in range(MAX_SLOTS):
            if i < len(order):
                name = order[i]
                slot = TeamSlotCard(name, classes.get(name, ""), i + 1, self.config,
                                     live=name in live_names, is_leader=(name == leader_name))
                slot.sig_leader.connect(self._set_leader)
                slot.sig_sexe.connect(self.order_changed.emit)
                slot.sig_reorder.connect(self._on_slot_reorder)
                slot.set_select_mode(self._select_mode)
                self.slots_lay.addWidget(slot, i // 4, i % 4)
                self._slot_cards.append(slot)
                self._slot_widgets[name] = slot
            else:
                self.slots_lay.addWidget(_EmptySlot(i + 1), i // 4, i % 4)

    def _refresh_status(self):
        order = self.config.get("custom_order", [])
        live = len([a for a in (self.logic.all_accounts or []) if a.get("hwnd")])
        self.status_lbl.setText(f"{len(order)} compte(s) configuré(s) · {live} fenêtre(s) détectée(s)")

    def _refresh_leader_display(self):
        name = self.config.get("leader_name", "")
        if not name:
            self.leader_av.clear()
            self.leader_av.setStyleSheet(f"background:{BG3}; border-radius:13px;")
            self.leader_crown.clear()
            self.leader_name_lbl.setText("Aucun chef désigné")
            self.leader_name_lbl.setStyleSheet(f"color:{MUT}; font-size:11.5px; font-weight:600; background:transparent;")
            return
        classes = self.config.get("classes", {})
        sexe = self.config.get("sexes", {}).get(name, "h")
        pix = make_avatar(classes.get(name, ""), 24, sexe)
        if pix:
            self.leader_av.setPixmap(pix)
        self.leader_crown.setPixmap(crown_icon(14, GOLD))
        self.leader_name_lbl.setText(name)
        self.leader_name_lbl.setStyleSheet(f"color:{TEXT}; font-size:11.5px; font-weight:600; background:transparent;")

    # ── actions ─────────────────────────────────────────────────────────
    def _preset_menu(self, idx, widget):
        from PyQt6.QtWidgets import QMenu
        menu = QMenu(self)
        menu.addAction("▶ Appliquer", lambda: self._apply_preset(self.config.get("presets", [])[idx]))
        menu.addAction("✏ Modifier", lambda: self._edit_preset(idx))
        menu.addAction("✕ Supprimer", lambda: self._delete_preset(idx))
        menu.exec(widget.mapToGlobal(widget.rect().bottomLeft()))

    def _edit_preset(self, idx):
        from main import PresetEditor  # import tardif — évite le cycle pages<->main
        editor = PresetEditor(self.config, idx, self)
        editor.saved.connect(self.refresh)
        editor.exec()

    def _delete_preset(self, idx):
        from ui_kit import confirm
        presets = self.config.get("presets", [])
        if not (0 <= idx < len(presets)):
            return
        name = presets[idx].get("name", "?")
        if not confirm(self, "Supprimer ce preset ?", f"Le preset « {name} » sera supprimé définitivement.", ok="Supprimer", danger=True):
            return
        presets.pop(idx)
        self.config.set("presets", presets)
        self.config.save()
        self.refresh()

    def _toggle_preview(self, idx):
        self._expanded_preset = None if self._expanded_preset == idx else idx
        if self._expanded_preset is None:
            self.preview_panel.hide()
        else:
            self._show_preview(idx)

    def _show_preview(self, idx):
        while self._preview_lay.count():
            item = self._preview_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        presets = self.config.get("presets", [])
        if not (0 <= idx < len(presets)):
            self.preview_panel.hide()
            return
        order = presets[idx].get("order", [])
        classes = self.config.get("classes", {})
        live_names = {a.get("name") for a in (self.logic.all_accounts or []) if a.get("hwnd")}
        if not order:
            empty = QLabel("Preset vide.")
            empty.setStyleSheet(f"color:{MUT}; font-size:11px; background:transparent;")
            self._preview_lay.addWidget(empty)
        for i, name in enumerate(order):
            cell = QWidget()
            cell.setStyleSheet("background:transparent;")
            cv = QVBoxLayout(cell)
            cv.setContentsMargins(0, 0, 0, 0)
            cv.setSpacing(2)
            num = QLabel(str(i + 1))
            num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            num.setStyleSheet(f"color:{MUT}; font-size:9px; background:transparent;")
            cv.addWidget(num)
            av = QLabel()
            av.setFixedSize(28, 28)
            av.setAlignment(Qt.AlignmentFlag.AlignCenter)
            op = "" if name in live_names else "opacity:0.4;"
            av.setStyleSheet(f"background:{BG3}; border-radius:14px; {op}")
            pix = make_avatar(classes.get(name, ""), 24, self.config.get("sexes", {}).get(name, "h"))
            if pix:
                av.setPixmap(pix)
            cv.addWidget(av)
            lbl = QLabel(name)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(f"color:{TEXT if name in live_names else MUT}; font-size:9px; background:transparent;")
            lbl.setFixedWidth(48)
            lbl.setWordWrap(True)
            cv.addWidget(lbl)
            self._preview_lay.addWidget(cell)
        self._preview_lay.addStretch()
        self.preview_panel.show()

    def _apply_preset(self, preset):
        self.logic.apply_preset(preset.get("order", []))
        self.refresh()
        self.order_changed.emit()

    def _insert_order(self, src_name, dst_name, after):
        """Calcule l'ordre résultant d'un déplacement de src_name juste avant/après
        dst_name (insertion, pas un échange)."""
        order = list(self._committed_order)
        if src_name not in order or dst_name not in order:
            return None
        order.remove(src_name)
        idx = order.index(dst_name)
        order.insert(idx + 1 if after else idx, src_name)
        return order

    def _on_slot_reorder(self, src_name, dst_name, after):
        """Glisser-déposer direct dans la grille — insère src_name juste avant/
        après dst_name dans custom_order sans passer par un preset nommé
        (contrairement à « Modifier l'ordre », qui crée toujours un preset). Ne
        trie pas la barre des tâches Windows automatiquement (ça resterait
        perturbant à chaque glissement) — le bouton « Trier la barre Windows »
        reste disponible pour ça séparément."""
        order = self._insert_order(src_name, dst_name, after)
        if order is None:
            return
        self.config.set("custom_order", order)
        self.config.save()
        if self.logic.all_accounts:
            self.logic.all_accounts.sort(
                key=lambda a: order.index(a["name"]) if a.get("name") in order else len(order)
            )
        # Report différé (au tour suivant de la boucle d'événements) : la boucle
        # imbriquée de QDrag.exec() (démarrée depuis mouseMoveEvent de la tuile
        # source) est encore active à ce stade (on est appelé depuis dropEvent) —
        # détruire/recréer les tuiles maintenant (refresh -> _refresh_slots)
        # perturbe l'état interne de drag/grab de Qt et bloquait tout glisser-
        # déposer suivant tant que la page n'était pas rechargée.
        QTimer.singleShot(0, self._after_reorder)

    def _after_reorder(self):
        self.refresh()
        self.order_changed.emit()

    def _arm_leader_select(self):
        self._select_mode = not self._select_mode
        for slot in self._slot_cards:
            slot.set_select_mode(self._select_mode)
        if self._select_mode:
            self.chef_btn.setText("Clique un personnage…")
            self.chef_btn.setStyleSheet(
                f"background:rgba(255,138,30,0.15); color:{ACC}; border:1px solid rgba(255,138,30,0.35);"
                f"border-radius:6px; padding:5px 12px; font-size:12px; font-weight:700;"
            )
        else:
            self.chef_btn.setText("Définir le chef")
            self.chef_btn.setStyleSheet(
                f"background:transparent; color:{MUT}; border:1px solid {BORDER};"
                f"border-radius:6px; padding:5px 12px; font-size:12px;"
            )

    def _set_leader(self, name):
        self.logic.set_leader(name)
        self._select_mode = False
        self.chef_btn.setText("Définir le chef")
        self.chef_btn.setStyleSheet(
            f"background:transparent; color:{MUT}; border:1px solid {BORDER};"
            f"border-radius:6px; padding:5px 12px; font-size:12px;"
        )
        self.refresh()

    def _edit_order(self):
        from main import PresetEditor  # import tardif — évite le cycle pages<->main
        editor = PresetEditor(self.config, -1, self)
        editor.saved.connect(self.refresh)
        editor.exec()

    def _scan(self):
        from main import ScanThread  # import tardif — évite le cycle pages<->main
        self.status_lbl.setText("Scan en cours…")

        def on_done(accounts):
            lv = len(accounts)
            if lv > 0:
                self.status_lbl.setText(f"{lv} fenêtre(s) Dofus détectée(s)")
            else:
                self.status_lbl.setText("Aucune fenêtre Dofus — Dofus est-il ouvert ?")
            self.refresh()
            # Un perso déconnecté disparaît de logic.all_accounts après le scan
            # (scan_slots() ne renvoie que les fenêtres encore ouvertes) — sans
            # ça, la bande d'avatars de la mini-toolbar n'était reconstruite
            # qu'après un scan lancé depuis la page Gestion, pas depuis ici.
            self.order_changed.emit()

        self._scan_thread = ScanThread(self.logic)
        self._scan_thread.done.connect(on_done)
        self._scan_thread.start()

    def _sort_taskbar(self):
        # return_focus=True : le tri ne doit pas voler le focus vers le jeu
        # quand il est déclenché depuis l'UI — sinon DofusTeam se retrouve
        # derrière Dofus et il faut la rouvrir manuellement pour continuer.
        self.logic.sort_taskbar(return_focus=True)

    def _open_invite(self):
        from invite_dialog import InviteDialog  # import tardif — évite le cycle pages<->main
        InviteDialog(self.config, self.logic, self).exec()
