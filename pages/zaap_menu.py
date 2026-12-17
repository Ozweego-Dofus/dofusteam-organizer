"""Page "Zaap" — liste complète des zaaps + favoris (embarquée).

Remplace ZaapFavoritesDialog (zaap_favorites.py) comme point d'entrée pour
consulter/marquer les favoris : la barre flottante (navbar) sert désormais
uniquement à faire un clic droit et valider un favori déjà choisi (macro),
tandis que la gestion complète (recherche + étoile) vit ici, dans l'appli
principale, cohérente avec le reste des pages (Mes équipes, Chasse au
trésor, ...).
"""
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel
from PyQt6.QtCore import pyqtSignal

from theme import ACC, load_icon
from zaap_data import ZAAPS


def _make_header(title, subtitle):
    header = QWidget()
    header.setObjectName("PageHeader")
    lay = QVBoxLayout(header)
    lay.setContentsMargins(24, 18, 24, 14)
    lay.setSpacing(2)

    title_row = QHBoxLayout()
    title_row.setSpacing(8)
    icon = load_icon("icon_zaap.png", 32)
    if icon:
        icon_lbl = QLabel()
        icon_lbl.setPixmap(icon.pixmap(32, 32))
        icon_lbl.setStyleSheet("background:transparent; border:none;")
        title_row.addWidget(icon_lbl)
    t = QLabel(title)
    t.setObjectName("PageTitle")
    title_row.addWidget(t)
    title_row.addStretch()
    lay.addLayout(title_row)

    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("PageSubtitle")
        s.setWordWrap(True)
        lay.addWidget(s)
    return header


class ZaapMenuPage(QWidget):
    """Tous les zaaps, favoris en tête : la même liste animée que la fenêtre Zaap de la barre flottante (arrivée en
    cascade, surlignage qui glisse, icône qui rebondit, halo du portail, étoile). Clic : /zaap envoyé au chef."""

    _status_sig = pyqtSignal(str)

    def __init__(self, config, logic, parent=None):
        super().__init__(parent)
        self.config = config
        self.logic = logic
        self._status_sig.connect(self._set_status)
        self._build()

    def _set_status(self, msg):
        self.status_lbl.setText(msg)

    def _build(self):
        from zaap_popup import ZaapQuickPopup
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(_make_header(
            "Zaap",
            f"Les {len(ZAAPS)} zaaps, tes favoris en tête (étoile à droite). Clic sur un zaap : /zaap est envoyé au "
            "chef de groupe et le groupe le suit (son chat doit être calibré).",
        ))
        body = QWidget()
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(24, 12, 24, 18)
        body_lay.setSpacing(10)
        self.zlist = ZaapQuickPopup(self.config, self._pick, None, parent=body, embedded=True)
        body_lay.addWidget(self.zlist, 1)
        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet(f"color:{ACC};font-size:12px;font-weight:600;background:transparent;")
        self.status_lbl.setWordWrap(True)
        body_lay.addWidget(self.status_lbl)
        lay.addWidget(body, 1)

    def showEvent(self, ev):
        super().showEvent(ev)
        self.zlist._fill()              # favoris changés depuis la barre flottante
        self.zlist.replay_intro()

    def _pick(self, name, x, y):
        self._send({"name": name, "coords": [x, y]})

    def _send(self, z):
        """Lance la commande /zaap 3.7 vers cette destination. Nécessite macro_positions.chat_positions (calibration
        "Chat (3.7)" du chef, page Calibration)."""
        if not self.logic:
            self._set_status("Aucune connexion au jeu.")
            return
        from zaap_macro import send_zaap_command
        x, y = z["coords"]
        self._set_status(f"Zaap vers {z['name']}…")
        send_zaap_command(
            self.config, self.logic, x, y,
            on_status=lambda m: self._status_sig.emit(m),
        )
