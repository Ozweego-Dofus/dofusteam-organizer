#!/usr/bin/env python3
"""
DofusTeam — Beta V1.01
Gestionnaire multi-compte Dofus Unity
"""
import sys, json, threading, time, ctypes, random, math, queue
from pathlib import Path
import tkinter as tk

from PyQt6.QtWidgets import *
from PyQt6.QtCore import *
from PyQt6.QtGui import *

try: import win32gui, win32con, win32api; WINDOWS = True
except: WINDOWS = False
try: import keyboard; KEYBOARD_OK = True
except: KEYBOARD_OK = False
try: import pyautogui, pyperclip; pyautogui.FAILSAFE = False; PYAUTOGUI_OK = True
except: PYAUTOGUI_OK = False

from paths import APP_DIR, SKIN_DIR, SOUNDS_DIR, SETTINGS_PATH
from theme import (device_ratio, PANEL_GRAD, PANEL_BORDER, TopLine, load_art, smooth_scale, avatar_source, BG, BG2, BG3, BG4, ACC, RED, GREEN, GOLD, BLUE, TEXT, MUT, BORDER, BORDER2,
                    STYLE, SIDEBAR_STYLE, mono, section_label, card, accent_btn, ghost_btn, make_avatar,
                    ClickableAvatar, load_icon)
from sidebar import Sidebar
from anim import Glide, fade_in
from key_capture import KeyCaptureEdit
from ui_kit import DtDialog, install_app_chrome, confirm as ui_confirm, info as ui_info, warn as ui_warn, error as ui_error, ask_text as ui_ask_text, ask_choice as ui_ask_choice
from updater import UpdateCheckThread, UpdateDownloadThread, can_self_update, apply_update_and_restart

APP_NAME = "DofusTeam"
VERSION  = "V3.20"

CLASSES = ["Bellaphone","Cra","Ecaflip","Eliotrope","Eniripsa","Enutrof","Feca","Forgelance",
           "Huppermage","Iop","Osamodas","Ouginak","Pandawa","Roublard","Sacrieur",
           "Sadida","Sram","Steamer","Xelor","Zobal"]

# ── Settings ──────────────────────────────────────────────────────────────────
DEFAULT = {
    "prev_key":"<","next_key":"tab","sync_key":"decimal",
    "toggle_app_key":"f10","bar_toggle_key":"","refresh_key":"f5","sort_taskbar_key":"","calib_key":"f4",
    "auto_zaap_key":"","invite_group_key":"","paste_active_key":"","recall_key":"ctrl+shift+&","inventaire_key":"i","spam_click_key":"",
    "bonta_key":"ctrl+shift+é","brakmar_key":"ctrl+shift+\"",
    "zaap_open_delay":0.8,"zaap_click_delay":0.5,"zaap_paste_delay":0.4,
    "game_haven_key":"h","game_version":"Unity","selector_key":"","zaap_favorites":[],"zaap_paste_delay":0.35,
    "leader_name":"","accounts_state":{},
    "classes":{},"custom_order":[],
    "macro_positions":{"chat_position":None,"zaaps":{}},
    "cycle_row_binds":["ctrl+F1","ctrl+F2","ctrl+F3","ctrl+F4","ctrl+F5","ctrl+F6","ctrl+F7","ctrl+F8"],
    "volume_level":50,"spam_click_interval":0.1,
    "mini_toolbar_x":100,"mini_toolbar_y":100,
    "presets":[],"team_presets":[],
    "radial_menu_active":True,"radial_menu_hotkey":"alt+left_click",
    "pnj_overlay_key":"f7","pnj":{},
}

class Config:
    def __init__(self): self.data = dict(DEFAULT); self.load()
    def load(self):
        if SETTINGS_PATH.exists():
            try:
                with open(SETTINGS_PATH,"r",encoding="utf-8") as f: self.data.update(json.load(f))
            except: pass
    def save(self):
        try:
            with open(SETTINGS_PATH,"w",encoding="utf-8") as f: json.dump(self.data,f,indent=4,ensure_ascii=False)
        except: pass
    def get(self,k,d=None): return self.data.get(k, DEFAULT.get(k) if d is None else d)
    def set(self,k,v): self.data[k]=v

# ── Logic ─────────────────────────────────────────────────────────────────────
class DofusLogic:
    # Filtre uniquement les doubles-déclenchements d'un même appui physique
    # (add_hotkey + poll_hold de HotkeyManager peuvent tous les deux se
    # déclencher pour un seul appui) — volontairement très court pour ne
    # jamais avaler un appui rapide voulu par l'utilisateur (macro qui spam
    # Tab très vite doit avancer d'un cran par appui, sans rien perdre).
    _SWITCH_DEBOUNCE = 0.025  # secondes

    def __init__(self,config):
        self.config=config; self.all_accounts=[]; self.leader_hwnd=None; self._idx=0
        self.app_hwnd=None  # hwnd DofusTeam — réglé par MainWindow, utilisé par sort_taskbar(return_focus=True)
        self._last_switch_t=0.0
        # Verrou partagé par TOUTE action qui vole le focus + envoie des touches/
        # clics (switch_next/prev via _switch_worker, paste_active) — sans lui,
        # spammer "valider" (paste_active) en même temps que "switch fenêtre"
        # lançait 2 threads en parallèle qui se marchaient dessus : chacun fait
        # focus_window() + pyautogui.click/press, qui sont des actions GLOBALES
        # (pas ciblées sur une fenêtre précise) — le clic/la touche d'un thread
        # pouvait donc atterrir sur la fenêtre que l'AUTRE thread venait de
        # focus, d'où les ralentissements/gels et l'impression que l'organizer
        # "revenait" sur la fenêtre précédente (en réalité une course, pas une
        # précaution volontaire).
        self._focus_lock=threading.Lock()
        # File d'attente : chaque appui Tab est empilé instantanément (jamais
        # bloquant pour le thread du hook clavier) et traité un par un par un
        # thread dédié — même en spammant très vite, aucun appui n'est perdu
        # et les switches restent dans l'ordre, contrairement à l'ancien
        # système qui exécutait focus_window() directement dans le callback
        # du hotkey (bloquant le thread pendant le switch = appuis loupés).
        self._switch_queue=queue.Queue()
        threading.Thread(target=self._switch_worker,daemon=True).start()

    def _switch_worker(self):
        while True:
            direction=self._switch_queue.get()
            lst=self.get_cycle_list()
            if not lst: continue
            with self._focus_lock:
                # Ne resynchronise l'index sur la fenêtre réellement au premier
                # plan QUE s'il n'y a pas déjà un autre switch en attente dans
                # la file — pendant un spam rapide (macro souris clic+Tab),
                # GetForegroundWindow() n'a pas toujours fini de refléter le
                # SetForegroundWindow() du switch précédent au moment où
                # celui-ci se resynchronise dessus : l'index se décale sur
                # cette lecture périmée, d'où une fenêtre sautée ou un retour
                # en arrière. En rafale, on avance l'index en confiance (les
                # switches restent dans l'ordre) ; resync seulement pour un
                # appui isolé, où il sert vraiment à rattraper un clic manuel/
                # alt-tab entre-temps.
                if self._switch_queue.empty():
                    self._resync_idx(lst)
                self._idx=(self._idx+direction)%len(lst)
                self.focus_window(lst[self._idx]["hwnd"])

    def scan_slots(self):
        if not WINDOWS: return []
        ver=self.config.get("game_version","Unity"); raw=[]
        def cb(hwnd,_):
            if not win32gui.IsWindowVisible(hwnd): return True
            t=win32gui.GetWindowText(hwnd).strip()
            if not t: return True
            c=win32gui.GetClassName(hwnd)
            if ver=="Unity":
                if c=="UnityWndClass": raw.append((hwnd,t))
            else:
                if "Dofus Retro" in t: raw.append((hwnd,t))
            return True
        win32gui.EnumWindows(cb,None)
        accounts=[]
        for hwnd,title in raw:
            if ver=="Unity":
                if title.lower().startswith("dofus"): continue
                parts=title.split(" - "); pseudo=parts[0].strip()
                if len(parts)>1:
                    cls=parts[1].strip(); c=self.config.get("classes",{}); c[pseudo]=cls; self.config.set("classes",c)
                else: cls=self.config.get("classes",{}).get(pseudo,"Inconnu")
            else:
                pseudo=title.split(" - Dofus Retro")[0].strip()
                cls=self.config.get("classes",{}).get(pseudo,"Inconnu")
            active=self.config.get("accounts_state",{}).get(pseudo,True)
            accounts.append({"name":pseudo,"hwnd":hwnd,"active":active,"classe":cls})

        # Un scan repart des fenêtres réellement ouvertes : tout perso plus
        # détecté (déco, changement de perso en jeu sur une fenêtre déjà
        # connue...) est retiré de l'ordre au lieu de rester affiché
        # "offline" indéfiniment. Ceux encore présents gardent leur position
        # relative (pas de retri surprise à chaque scan) ; les nouveaux sont
        # ajoutés en fin de liste, à l'utilisateur de les replacer.
        current_names=[a["name"] for a in accounts]
        # dict.fromkeys(...) dédoublonne en gardant l'ordre — nettoie au
        # passage un éventuel doublon déjà présent dans custom_order (un
        # nom qui s'y serait retrouvé deux fois lors d'un scan précédent).
        order=list(dict.fromkeys(n for n in self.config.get("custom_order",[]) if n in current_names))
        for n in current_names:
            if n not in order: order.append(n)
        self.config.set("custom_order",order); self.config.save()
        # Deduplicate by name (a window can match multiple times)
        seen=set(); unique=[]
        for a in accounts:
            if a["name"] not in seen: seen.add(a["name"]); unique.append(a)
        accounts=unique
        self.all_accounts=sorted(accounts,key=lambda x:order.index(x["name"]) if x["name"] in order else 999)
        self.leader_hwnd=None
        for a in self.all_accounts:
            if a["name"]==self.config.get("leader_name",""): self.leader_hwnd=a["hwnd"]
        return self.all_accounts

    def debug_all_windows(self):
        if not WINDOWS: return []
        r=[]
        def cb(hwnd,_):
            if win32gui.IsWindowVisible(hwnd):
                t=win32gui.GetWindowText(hwnd); c=win32gui.GetClassName(hwnd)
                if t: r.append((c,t))
            return True
        win32gui.EnumWindows(cb,None); return r

    def get_cycle_list(self):
        return [a for a in self.all_accounts if a["active"]]

    def focus_window(self,hwnd):
        if not hwnd or not WINDOWS: return
        try:
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd,win32con.SW_RESTORE)
            # AttachThreadInput: proper focus steal, no Alt key = no Alt+Tab.
            # Windows n'autorise SetForegroundWindow() que si le THREAD APPELANT
            # est attaché au thread qui possède le focus courant — pas juste
            # n'importe quels deux threads. Les macros tournent dans des threads
            # Python en arrière-plan (threading.Thread), donc il faut attacher CE
            # thread-là (win32api.GetCurrentThreadId()) au thread de la fenêtre
            # au premier plan ET à celui de la fenêtre cible, sinon
            # SetForegroundWindow échoue silencieusement (reste bloqué sur la
            # même fenêtre) dès qu'on l'appelle depuis un thread de macro.
            fg = win32gui.GetForegroundWindow()
            if fg == hwnd: return  # already focused
            cur_thread = win32api.GetCurrentThreadId()
            fg_tid     = ctypes.windll.user32.GetWindowThreadProcessId(fg, None)
            target_tid = ctypes.windll.user32.GetWindowThreadProcessId(hwnd, None)
            attached_fg = attached_target = False
            if fg_tid and fg_tid != cur_thread:
                attached_fg = bool(ctypes.windll.user32.AttachThreadInput(cur_thread, fg_tid, True))
            if target_tid and target_tid != cur_thread:
                attached_target = bool(ctypes.windll.user32.AttachThreadInput(cur_thread, target_tid, True))
            try:
                ctypes.windll.user32.AllowSetForegroundWindow(0xFFFFFFFF)
                win32gui.SetForegroundWindow(hwnd)
            finally:
                if attached_fg:
                    ctypes.windll.user32.AttachThreadInput(cur_thread, fg_tid, False)
                if attached_target:
                    ctypes.windll.user32.AttachThreadInput(cur_thread, target_tid, False)
        except Exception as e:
            print(f"[focus] {e}")
            try: win32gui.BringWindowToTop(hwnd)
            except: pass

    def _switch_debounced(self):
        # add_hotkey (appui simple) + le polling de maintien de HotkeyManager +
        # la répétition clavier auto de Windows peuvent tous les trois se
        # chevaucher pour un seul appui physique (surtout avec une macro
        # matérielle qui maintient la touche quelques dizaines de ms) — sans
        # ce verrou, un seul Tab pouvait avancer de 2 crans (fenêtre sautée)
        # ou déclencher un aller-retour bizarre dans le cycle.
        now=time.time()
        if now-self._last_switch_t < self._SWITCH_DEBOUNCE: return False
        self._last_switch_t=now; return True

    def _resync_idx(self, lst):
        # self._idx est un compteur interne, pas une lecture de l'état réel :
        # si un switch a raté, a été doublé, ou que le focus a changé d'une
        # autre façon (clic manuel, alt-tab...), il dérive silencieusement et
        # tous les switches suivants restent décalés (ex: 8 -> 2 au lieu de
        # 8 -> 1, ou une fenêtre sautée). On le recale ici sur la fenêtre
        # réellement au premier plan avant de calculer le prochain index.
        try:
            fg=win32gui.GetForegroundWindow()
            for i,a in enumerate(lst):
                if a["hwnd"]==fg: self._idx=i; return
        except Exception: pass

    def switch_next(self):
        # Empile juste la demande — ne bloque jamais l'appelant (thread du
        # hook clavier / timer de poll_hold) pendant qu'un switch précédent
        # est encore en train de se faire, sinon les appuis rapprochés
        # risquent d'être ratés par le hook.
        if not self._switch_debounced(): return
        self._switch_queue.put(1)
    def switch_prev(self):
        if not self._switch_debounced(): return
        self._switch_queue.put(-1)
    def switch_to_leader(self):
        if self.leader_hwnd: self.focus_window(self.leader_hwnd)
    def trigger_recall_potion(self):
        # Le raccourci renvoyé dans chaque fenêtre est le même que le déclencheur
        # global (le jeu détecte tout seul la potion, pas besoin de le distinguer)
        # → verrou pour ne pas se re-déclencher soi-même via le hook clavier
        # global pendant qu'on renvoie ce raccourci fenêtre par fenêtre.
        if getattr(self,"_recall_busy",False): return
        self._recall_busy=True
        from recall_macro import quick_recall_potion
        key=self.config.get("recall_key","")
        quick_recall_potion(self.config,self,key,on_done=lambda: setattr(self,"_recall_busy",False))
    def trigger_bonta_potion(self):
        # Même principe que trigger_recall_potion (même macro générique,
        # juste une autre touche déjà bind côté jeu).
        if getattr(self,"_bonta_busy",False): return
        self._bonta_busy=True
        from recall_macro import quick_recall_potion
        key=self.config.get("bonta_key","")
        quick_recall_potion(self.config,self,key,on_done=lambda: setattr(self,"_bonta_busy",False))
    def trigger_brakmar_potion(self):
        if getattr(self,"_brakmar_busy",False): return
        self._brakmar_busy=True
        from recall_macro import quick_recall_potion
        key=self.config.get("brakmar_key","")
        quick_recall_potion(self.config,self,key,on_done=lambda: setattr(self,"_brakmar_busy",False))
    def trigger_inventaire(self):
        # Même principe que trigger_recall_potion : le raccourci renvoyé dans
        # chaque fenêtre est le même que le déclencheur global → verrou pour
        # ne pas se re-déclencher soi-même pendant qu'on le renvoie.
        if getattr(self,"_inv_busy",False): return
        self._inv_busy=True
        from inventaire_macro import quick_inventaire
        key=self.config.get("inventaire_key","")
        quick_inventaire(self.config,self,key,on_done=lambda: setattr(self,"_inv_busy",False))
    def trigger_spam_click(self):
        if getattr(self,"_spam_busy",False): return
        self._spam_busy=True
        from spam_click_macro import quick_spam_click
        quick_spam_click(self.config,self,on_done=lambda: setattr(self,"_spam_busy",False))
    def switch_to_index(self,i):
        lst=self.get_cycle_list()
        if 0<=i<len(lst): self._idx=i; self.focus_window(lst[i]["hwnd"])
    def switch_to_name(self,name):
        for i,a in enumerate(self.get_cycle_list()):
            if a["name"]==name: self._idx=i; self.focus_window(a["hwnd"]); return

    def _sync_order(self,lst):
        order=self.config.get("custom_order",[])
        idx=[order.index(a["name"]) for a in lst if a["name"] in order]
        names=[a["name"] for a in lst if a["name"] in order]
        for i,n in zip(sorted(idx),names): order[i]=n
        self.config.set("custom_order",order); self.config.save()
        self.all_accounts.sort(key=lambda x:order.index(x["name"]) if x["name"] in order else 999)

    def move_account(self,name,d):
        active=self.get_cycle_list(); names=[a["name"] for a in active]
        if name not in names: return
        i=names.index(name); j=i+d
        if 0<=j<len(active): active[i],active[j]=active[j],active[i]; self._sync_order(active)

    def apply_preset(self,preset_order):
        """Apply a preset order to custom_order and sort taskbar."""
        current=self.config.get("custom_order",[])
        # Put preset chars first in their order, then the rest
        new_order=list(preset_order)+[n for n in current if n not in preset_order]
        self.config.set("custom_order",new_order); self.config.save()
        # Also update all_accounts order
        self.all_accounts.sort(key=lambda x:new_order.index(x["name"]) if x["name"] in new_order else 999)
        self.sort_taskbar()

    def apply_roster(self,members):
        """Active uniquement les persos du roster (les autres sortent du cycle
        Tab/fermer team/etc. sans être supprimés de la liste)."""
        members=set(members)
        state=self.config.get("accounts_state",{})
        for name in self.config.get("custom_order",[]):
            state[name]=name in members
        self.config.set("accounts_state",state); self.config.save()
        for a in self.all_accounts: a["active"]=a["name"] in members

    def set_leader(self,name):
        self.config.set("leader_name",name); self.config.save()
        self.leader_hwnd=None
        for a in self.all_accounts:
            if a["name"]==name: self.leader_hwnd=a["hwnd"]

    def refresh_all(self):
        for a in self.get_cycle_list():
            try: win32api.PostMessage(a["hwnd"],win32con.WM_KEYDOWN,win32con.VK_F5,0)
            except: pass

    def sort_taskbar(self,return_focus=False):
        """return_focus=True : une fois le tri fini, refocus DofusTeam
        (app_hwnd) au lieu du chef — pour le bouton "Trier" de l'UI, où
        l'utilisateur veut continuer à travailler dans l'app plutôt que se
        retrouver renvoyé dans le jeu et devoir rouvrir DofusTeam à la main.
        Le raccourci clavier global garde le défaut (retour au chef), lui est
        pressé EN jeu — y rester est le but recherché dans ce cas-là."""
        active=self.get_cycle_list()
        if not active: return
        def _s():
            for a in active: win32gui.ShowWindow(a["hwnd"],win32con.SW_HIDE)
            time.sleep(0.3)
            for a in active: win32gui.ShowWindow(a["hwnd"],win32con.SW_SHOW); time.sleep(0.1)
            if return_focus and self.app_hwnd:
                self.focus_window(self.app_hwnd)
            elif self.leader_hwnd:
                self.focus_window(self.leader_hwnd)
        threading.Thread(target=_s,daemon=True).start()

    def paste_active(self):
        """Colle + valide (clic position chat calibrée, Ctrl+V, Entrée x2) sur le
        chef de groupe — utilisable depuis N'IMPORTE QUELLE fenêtre (ex: un site
        web de chasse au trésor où on vient de copier des coordonnées) : bascule
        automatiquement vers le chef avant de coller, pas besoin d'être déjà sur
        une fenêtre Dofus. Sans chef défini, se rabat sur la fenêtre Dofus active.
        Double Entrée : la 1ère valide l'autocomplétion Dofus (ex: /travel), la
        2e envoie réellement le message.

        Verrouillée comme trigger_recall_potion/trigger_inventaire : spammer
        la touche sans garde empilait plusieurs threads _do() en parallèle,
        qui se marchaient dessus (chacun fait focus_window() + clic/touches,
        des actions globales non ciblées) — d'où gels et fenêtres sautées."""
        if not WINDOWS or not PYAUTOGUI_OK: return
        if getattr(self,"_paste_busy",False): return
        cp=self.config.get("macro_positions",{}).get("chat_position")
        if not cp: return
        target_hwnd=self.leader_hwnd
        if not target_hwnd:
            try: fg=win32gui.GetForegroundWindow()
            except Exception: fg=None
            if not any(a["hwnd"]==fg for a in self.all_accounts): return
            target_hwnd=fg
        self._paste_busy=True
        def _do():
            try:
                with self._focus_lock:
                    self.focus_window(target_hwnd); time.sleep(0.2)
                    pyautogui.click(cp[0],cp[1]); time.sleep(0.15)
                    pyautogui.hotkey("ctrl","v"); time.sleep(0.08)
                    pyautogui.press("enter"); time.sleep(0.15)
                    pyautogui.press("enter")
            except Exception as e:
                print(f"[paste_active] {e}")
            finally:
                self._paste_busy=False
        threading.Thread(target=_do,daemon=True).start()

def _typing_in_app():
    """True si DofusTeam (et pas Dofus) a le focus OS et qu'un champ de saisie
    y est actif — évite qu'une lettre tapée dans l'appli (ex: "i" dans un nom
    de roster) déclenche un raccourci global (ex: touche Inventaire)."""
    if QApplication.activeWindow() is None:
        return False
    w=QApplication.focusWidget()
    return isinstance(w,(QLineEdit,QTextEdit,QPlainTextEdit))

# ── Hotkeys ───────────────────────────────────────────────────────────────────
class HotkeyManager:
    # next_key/prev_key restent enregistrées via add_hotkey classique pour que
    # l'appui simple reste instantané (déclenché par le hook clavier, pas par un
    # polling) — un _poll_hold séparé et rapide vient juste EN PLUS pour détecter
    # le maintien de la touche et faire défiler en boucle sans devoir relâcher/
    # rappuyer à chaque changement de fenêtre (le focus steal de focus_window()
    # vers la fenêtre Dofus casse le ré-armement normal de add_hotkey en continu).
    _HOLD_INITIAL_DELAY = 0.38   # secondes avant que la répétition démarre
    _HOLD_REPEAT_INTERVAL = 0.14  # secondes entre deux répétitions
    _POLL_MS = 15

    def __init__(self,config,logic):
        self.config=config; self.logic=logic; self.active=False
        self._hold_keys={}; self._hold_state={}; self.last_errors=[]; self.bar_toggle=None   # bar_toggle : rappel (thread-safe, signal Qt) posé par MainWindow
        self._poll_timer=QTimer(); self._poll_timer.timeout.connect(self._poll_hold)
    def enable(self):
        if not KEYBOARD_OK or self.active: return
        self.active=True; self.last_errors=[]; self._reg_all(); self._poll_timer.start(self._POLL_MS)
    def disable(self):
        if not self.active: return
        self.active=False
        self._poll_timer.stop(); self._hold_state={}
        try: keyboard.unhook_all_hotkeys()
        except: pass
    def reload(self): was=self.active; self.disable(); was and self.enable()
    def _reg(self,key,fn):
        if key:
            def guarded(fn=fn):
                if _typing_in_app(): return
                fn()
            try: keyboard.add_hotkey(key,guarded,suppress=False)
            except Exception as e:
                # print() seul est invisible dans l'exe packagé (--noconsole) —
                # sans last_errors, une touche qui échoue à l'enregistrement
                # (ex: nom de touche mal reconnu par la lib keyboard) ne se
                # manifeste que par "rien ne se passe" en jeu, sans indice.
                print(f"[HK] {key}: {e}")
                self.last_errors.append((key,str(e)))
    def _reg_all(self):
        c=self.config
        def on(name): return c.get(f"{name}_on",True)
        self._hold_keys={
            "next":c.get("next_key") if on("next_key") else "",
            "prev":c.get("prev_key") if on("prev_key") else "",
        }
        self._hold_state={}
        self._reg(c.get("refresh_key") if on("refresh_key") else "",self.logic.refresh_all)
        self._reg(c.get("sort_taskbar_key"),self.logic.sort_taskbar)
        self._reg(c.get("paste_active_key") if on("paste_active_key") else "",self.logic.paste_active)
        # recall_key / inventaire_key ne sont PAS des raccourcis globaux : ce sont
        # les touches bind côté jeu, utilisées comme donnée par trigger_recall_potion/
        # trigger_inventaire pour savoir quoi renvoyer aux fenêtres Dofus. Les
        # enregistrer ici comme hotkey global faisait que taper "i" dans une
        # simple conversation privée en jeu déclenchait la macro Inventaire —
        # ces deux macros ne se lancent que via le bouton de la navbar (b_recall/b_inv).
        self._reg(c.get("spam_click_key") if on("spam_click_key") else "",self.logic.trigger_spam_click)
        self._reg(c.get("bar_toggle_key") if on("bar_toggle_key") else "",lambda: self.bar_toggle() if self.bar_toggle else None)
        # appui simple : instantané, géré par le hook clavier (pas le polling)
        self._reg(c.get("next_key") if on("next_key") else "",self.logic.switch_next)
        self._reg(c.get("prev_key") if on("prev_key") else "",self.logic.switch_prev)
        for i,b in enumerate(c.get("cycle_row_binds",[])):
            self._reg(b,lambda idx=i: self.logic.switch_to_index(idx))

    def _poll_hold(self):
        # Ne gère QUE la répétition sur maintien — le premier déclenchement est
        # déjà fait par add_hotkey ci-dessus, donc on ne tire rien ici tant que
        # le délai initial n'est pas écoulé.
        now=time.time()
        for action,key in self._hold_keys.items():
            if not key: continue
            fn=self.logic.switch_next if action=="next" else self.logic.switch_prev
            st=self._hold_state.get(key)
            try: down=keyboard.is_pressed(key)
            except Exception: down=False
            if down:
                if st is None:
                    self._hold_state[key]={"t0":now,"last":now}
                elif now-st["t0"]>=self._HOLD_INITIAL_DELAY and now-st["last"]>=self._HOLD_REPEAT_INTERVAL:
                    if not _typing_in_app(): fn()
                    st["last"]=now
            elif st is not None:
                self._hold_state.pop(key,None)

# ── Account Row ───────────────────────────────────────────────────────────────
class AccountRow(QFrame):
    sig_remove=pyqtSignal(str); sig_up=pyqtSignal(str); sig_down=pyqtSignal(str); sig_leader=pyqtSignal(str)

    def __init__(self,acc,config,pos_num=0,parent=None):
        super().__init__(parent)
        self.acc=acc; self.config=config
        name=acc["name"]; live=acc.get("hwnd") is not None
        self.setFixedHeight(36)
        self.setStyleSheet("""
            AccountRow { background: transparent; border: none; border-bottom: 1px solid rgba(255,255,255,0.05); }
            AccountRow:hover { background: rgba(255,255,255,0.02); border: none; border-bottom: 1px solid rgba(255,255,255,0.05); }
        """)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 4, 8, 4)
        lay.setSpacing(8)

        # Position number — plain text
        num = QLabel(str(pos_num))
        num.setFixedWidth(16)
        num.setAlignment(Qt.AlignmentFlag.AlignCenter)
        num.setAutoFillBackground(False)
        num.setStyleSheet(f"color:{MUT};font-size:10px;font-weight:700;background:transparent;border:none;")
        lay.addWidget(num)

        # Live dot
        dot = QLabel("●" if live else "○")
        dot.setFixedWidth(10)
        dot.setAutoFillBackground(False)
        dot.setStyleSheet(f"color:{GREEN if live else '#2a3040'};font-size:9px;background:transparent;border:none;")
        lay.addWidget(dot)

        # Avatar — no border, no background — clic = bascule homme/femme
        av = ClickableAvatar()
        av.setFixedSize(28,28)
        av.setAlignment(Qt.AlignmentFlag.AlignCenter)
        av.setAutoFillBackground(False)
        av.setStyleSheet("background:transparent;border:none;")
        av.setCursor(Qt.CursorShape.PointingHandCursor)
        av.setToolTip("Clique pour changer le sexe de l'icône")
        self.av = av
        self._refresh_avatar()
        av.clicked.connect(self._toggle_sexe)
        lay.addWidget(av)

        # Name + class — une seule ligne, densifié
        name_lbl = QLabel(
            f"<span style='font-weight:600;font-size:12px;color:{TEXT};'>{name}</span>"
            f"<span style='font-size:10px;color:{MUT};'>  ·  {acc.get('classe','').upper() or 'INCONNU'}</span>"
        )
        name_lbl.setStyleSheet("background:transparent;border:none;")
        name_lbl.setMinimumWidth(100)
        lay.addWidget(name_lbl)
        lay.addStretch()

        # ── Right side buttons — plats, neutres, colorés seulement à l'état actif ──
        def icon_btn(text, tip, active=False, active_color=None, active_bg="rgba(200,160,0,0.15)", size=(26,24)):
            b = QPushButton(text); b.setFixedSize(*size); b.setToolTip(tip)
            bg = active_bg if active else "transparent"
            fg = (active_color or MUT) if active else MUT
            b.setStyleSheet(f"QPushButton{{background:{bg};color:{fg};border:none;border-radius:5px;font-size:11px;font-weight:700;}}QPushButton:hover{{background:rgba(255,255,255,0.06);}}")
            return b

        btn_up = icon_btn("▲", "Monter")
        btn_up.clicked.connect(lambda: self.sig_up.emit(name)); lay.addWidget(btn_up)
        btn_dn = icon_btn("▼", "Descendre")
        btn_dn.clicked.connect(lambda: self.sig_down.emit(name)); lay.addWidget(btn_dn)

        # Star — accent quand chef
        is_leader = config.get("leader_name") == name
        self.star = icon_btn("★", "Définir comme chef", active=is_leader, active_color=GOLD)
        self.star.clicked.connect(lambda: self.sig_leader.emit(name)); lay.addWidget(self.star)

        # Remove
        rm = icon_btn("✕", "Retirer de la liste", size=(26,24))
        rm.clicked.connect(lambda: self.sig_remove.emit(name)); lay.addWidget(rm)

    def _refresh_avatar(self):
        name = self.acc["name"]
        sexe = self.config.get("sexes",{}).get(name,"h")
        pix = make_avatar(self.acc.get("classe",""), 26, sexe)
        if pix: self.av.setPixmap(pix)
        else: self.av.setText("?"); self.av.setStyleSheet(f"color:{MUT};font-size:13px;background:transparent;")

    def _toggle_sexe(self):
        name = self.acc["name"]
        sexes = self.config.get("sexes",{})
        sexes[name] = "f" if sexes.get(name,"h")=="h" else "h"
        self.config.set("sexes",sexes); self.config.save()
        self._refresh_avatar()

# ── Preset Panel ──────────────────────────────────────────────────────────────
class PresetPanel(QWidget):
    preset_applied = pyqtSignal()

    def __init__(self,config,logic,parent=None):
        super().__init__(parent); self.config=config; self.logic=logic
        lay=QVBoxLayout(self); lay.setContentsMargins(0,0,0,0); lay.setSpacing(8)
        hrow=QHBoxLayout()
        hrow.addWidget(section_label("PRESETS D'INITIATIVE")); hrow.addStretch()
        add=QPushButton("+"); add.setFixedSize(24,24)
        add.setStyleSheet(f"background:rgba(255,138,30,0.12);color:{ACC};border:1px solid rgba(255,138,30,0.3);border-radius:5px;font-size:14px;font-weight:700;")
        add.setToolTip("Nouveau preset"); add.clicked.connect(self._new_preset); hrow.addWidget(add)
        lay.addLayout(hrow)
        self.scroll=QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setMaximumHeight(160)
        self.container=QWidget(); self.vlay=QVBoxLayout(self.container)
        self.vlay.setContentsMargins(0,0,0,0); self.vlay.setSpacing(4); self.vlay.addStretch()
        self.scroll.setWidget(self.container); lay.addWidget(self.scroll)
        self.refresh_presets()

    def refresh_presets(self):
        while self.vlay.count()>1:
            item=self.vlay.takeAt(0)
            if item.widget(): item.widget().deleteLater()
        presets=self.config.get("presets",[])
        if not presets:
            empty=QLabel("Aucun preset — crée-en un avec +")
            empty.setStyleSheet(f"color:{MUT};font-size:11px;"); self.vlay.insertWidget(0,empty); return
        classes=self.config.get("classes",{})
        sexes=self.config.get("sexes",{})
        for i,p in enumerate(presets):
            row=QWidget(); rl=QHBoxLayout(row); rl.setContentsMargins(8,4,8,4); rl.setSpacing(8)
            row.setObjectName(f"PresetRow{i}")
            row.setStyleSheet(f"QWidget#PresetRow{i}{{background:{BG2};border-radius:6px;}}")
            p_order=p.get("order",[])
            if p_order:
                icon_av=QLabel(); icon_av.setFixedSize(20,20)
                icon_av.setStyleSheet("background:transparent;")
                icon_pix=make_avatar(classes.get(p_order[0],""),20,sexes.get(p_order[0],"h"))
                if icon_pix: icon_av.setPixmap(icon_pix)
                rl.addWidget(icon_av)
            name_lbl=QLabel(p["name"]); name_lbl.setStyleSheet(f"font-weight:700;font-size:12px;color:{TEXT};"); rl.addWidget(name_lbl)
            count=QLabel(f"{len(p.get('order',[]))} persos"); count.setStyleSheet(f"color:{MUT};font-size:10px;"); rl.addWidget(count)
            rl.addStretch()
            apply=QPushButton("▶ Appliquer")
            apply.setStyleSheet(f"background:rgba(255,138,30,0.1);color:{ACC};border:1px solid rgba(255,138,30,0.25);border-radius:5px;padding:3px 10px;font-size:11px;font-weight:700;")
            apply.clicked.connect(lambda _,p=p: self._apply(p)); rl.addWidget(apply)
            edit=QPushButton("✏"); edit.setFixedSize(24,24)
            edit.setStyleSheet(f"background:rgba(255,255,255,0.04);color:{MUT};border:none;border-radius:4px;"); edit.clicked.connect(lambda _,idx=i: self._edit_preset(idx)); rl.addWidget(edit)
            rm=QPushButton("✕"); rm.setFixedSize(24,24)
            rm.setStyleSheet(f"QPushButton{{background:transparent;color:rgba(224,85,85,0.35);border:none;border-radius:4px;}}QPushButton:hover{{color:{RED};background:rgba(224,85,85,0.1);}}")
            rm.clicked.connect(lambda _,idx=i: self._delete(idx)); rl.addWidget(rm)
            self.vlay.insertWidget(self.vlay.count()-1,row)

    def _apply(self,preset):
        self.logic.apply_preset(preset.get("order",[]))
        self.preset_applied.emit()

    def _delete(self,idx):
        presets=self.config.get("presets",[]); presets.pop(idx)
        self.config.set("presets",presets); self.config.save(); self.refresh_presets()

    def _new_preset(self): self._open_editor(-1)
    def _edit_preset(self,idx): self._open_editor(idx)

    def _open_editor(self,idx):
        dlg=PresetEditor(self.config,idx,self); dlg.saved.connect(self.refresh_presets); dlg.exec()

class _AvailCharRow(QWidget):
    """Ligne perso disponible (colonne de gauche du PresetEditor) — se
    glisse vers la colonne de droite pour rejoindre le preset. Même
    technique de drag manuel que TeamSlotCard (mes_equipes.py) : mimeData
    texte = nom, un QDrag démarré depuis mouseMoveEvent."""
    def __init__(self,name,pix,parent=None):
        super().__init__(parent)
        self.name=name
        self._press_pos=None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setObjectName("AvailRow")
        self.setStyleSheet(
            f"QWidget#AvailRow{{background:{BG3};border-radius:8px;}}"
            f"QWidget#AvailRow:hover{{background:rgba(255,138,30,0.10);}}"
        )
        lay=QHBoxLayout(self); lay.setContentsMargins(10,8,10,8); lay.setSpacing(10)
        av=QLabel(); av.setFixedSize(30,30); av.setStyleSheet("background:transparent;")
        if pix: av.setPixmap(pix)
        lay.addWidget(av)
        lbl=QLabel(name); lbl.setStyleSheet(f"font-weight:600;color:{TEXT};font-size:12.5px;background:transparent;")
        lay.addWidget(lbl,stretch=1)
        grip=QLabel("⠿"); grip.setStyleSheet(f"color:{MUT};background:transparent;")
        lay.addWidget(grip)

    def mousePressEvent(self,e):
        if e.button()==Qt.MouseButton.LeftButton: self._press_pos=e.position().toPoint()
        super().mousePressEvent(e)

    def mouseMoveEvent(self,e):
        if self._press_pos is None or not (e.buttons() & Qt.MouseButton.LeftButton):
            super().mouseMoveEvent(e); return
        if (e.position().toPoint()-self._press_pos).manhattanLength()<QApplication.startDragDistance():
            super().mouseMoveEvent(e); return
        drag=QDrag(self); mime=QMimeData(); mime.setText(self.name); drag.setMimeData(mime)
        drag.setPixmap(self.grab()); drag.setHotSpot(e.position().toPoint())
        self._press_pos=None
        drag.exec(Qt.DropAction.MoveAction)


class _SelectedCharRow(QWidget):
    """Ligne perso sélectionné (colonne de droite) — avatar + nom + un
    numéro de position (1..N) réassigné directement plutôt que par glisser-
    déposer, plus simple pour choisir un ordre précis sur 2 à 8 persos.
    Boutons ▲▼ faits main (pas de QSpinBox) : ses flèches natives sont
    quasi invisibles/peu cliquables sur ce thème sombre personnalisé."""
    removed=pyqtSignal(str)
    moved=pyqtSignal(str,int)  # (nom, delta : -1 monte, +1 descend)

    def __init__(self,name,pix,pos,count,parent=None):
        super().__init__(parent)
        self.name=name
        self.setObjectName("SelRow")
        self.setStyleSheet(f"QWidget#SelRow{{background:{BG3};border-radius:8px;}}")
        lay=QHBoxLayout(self); lay.setContentsMargins(10,8,10,8); lay.setSpacing(12)

        self.pos_lbl=QLabel(str(pos))
        self.pos_lbl.setFixedSize(30,30)
        self.pos_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pos_lbl.setStyleSheet(
            f"background:{BG};color:{ACC};border:1px solid rgba(255,255,255,0.1);"
            f"border-radius:6px;font-weight:700;font-size:13px;"
        )
        lay.addWidget(self.pos_lbl)

        stepper=QVBoxLayout(); stepper.setSpacing(2)
        up=QPushButton("▲"); dn=QPushButton("▼")
        for b,delta in ((up,-1),(dn,1)):
            # Boutons trop petits/police trop fine (9px) : la flèche ne
            # rendait quasiment pas — agrandis + padding à 0 (le padding par
            # défaut de Qt poussait le glyphe hors de la zone visible sur un
            # bouton aussi petit).
            b.setFixedSize(26,20)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton{{background:{BG};color:{MUT};border:1px solid rgba(255,255,255,0.08);"
                f"border-radius:4px;font-size:12px;padding:0;}}"
                f"QPushButton:hover{{color:{ACC};background:rgba(255,138,30,0.15);border-color:{ACC};}}"
            )
            b.clicked.connect(lambda _,d=delta: self.moved.emit(self.name,d))
            stepper.addWidget(b)
        lay.addLayout(stepper)

        av=QLabel(); av.setFixedSize(30,30); av.setStyleSheet("background:transparent;")
        if pix: av.setPixmap(pix)
        lay.addWidget(av)
        lbl=QLabel(name); lbl.setStyleSheet(f"font-weight:600;color:{TEXT};font-size:12.5px;background:transparent;")
        lay.addWidget(lbl,stretch=1)

        rm=QPushButton("✕"); rm.setFixedSize(26,26)
        rm.setCursor(Qt.CursorShape.PointingHandCursor)
        rm.setStyleSheet(
            f"QPushButton{{background:transparent;color:{MUT};border:none;border-radius:4px;font-size:12px;}}"
            f"QPushButton:hover{{color:#ff5c5c;background:rgba(224,85,85,0.1);}}"
        )
        rm.clicked.connect(lambda: self.removed.emit(self.name))
        lay.addWidget(rm)

    def set_pos(self,pos):
        self.pos_lbl.setText(str(pos))


class _PresetDropZone(QWidget):
    """Widget interne posé dans le QScrollArea de droite du PresetEditor —
    accepte le dépôt d'un nom de perso glissé depuis la colonne de gauche
    (_AvailCharRow). Doit être le widget réellement sous le curseur (le
    viewport d'un QScrollArea intercepte les drops avant le QScrollArea
    lui-même), d'où setWidget(ce widget) plutôt que setAcceptDrops sur le
    QScrollArea parent."""
    dropped=pyqtSignal(str)

    def __init__(self,parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self,e):
        if e.mimeData().hasText(): e.acceptProposedAction()

    def dragMoveEvent(self,e):
        e.acceptProposedAction()

    def dropEvent(self,e):
        self.dropped.emit(e.mimeData().text())
        e.acceptProposedAction()


class PresetEditor(DtDialog):
    saved=pyqtSignal()
    def __init__(self,config,idx,parent=None,initial_order=None):
        super().__init__(parent,"Preset d'initiative","Choisis les personnages et leur ordre de passage.",icon="icon_group.png",width=700,height=560)
        self.config=config; self.idx=idx
        presets=self.config.get("presets",[])
        if idx>=0 and idx<len(presets):
            self.preset=presets[idx].copy()
        else:
            self.preset={"name":"","order":list(initial_order) if initial_order else []}
        self._selected=list(self.preset.get("order",[]))
        self._build()

    def _all_known(self):
        # "classes" garde tout perso jamais vu (jamais purgé), contrairement à
        # custom_order (ne garde que les fenêtres actuellement détectées
        # depuis un scan) — sans l'union des deux, un perso hors ligne était
        # invisible ici et se faisait silencieusement retirer du preset au
        # premier enregistrement, même s'il y était déjà.
        known=list(self.config.get("classes",{}).keys())
        return list(dict.fromkeys(list(self.config.get("custom_order",[]))+known+self._selected))

    def _build(self):
        lay=self.body
        lay.addWidget(self.section("Nom du preset"))
        self.name_inp=QLineEdit(self.preset.get("name","")); self.name_inp.setPlaceholderText("Ex : Farm Abysse")
        self.name_inp.setFixedHeight(36)
        lay.addWidget(self.name_inp)

        cols=QHBoxLayout(); cols.setSpacing(16)

        left=QVBoxLayout(); left.setSpacing(8)
        lt=QLabel("Personnages scannés"); lt.setStyleSheet(f"color:{MUT};font-size:11px;font-weight:700;letter-spacing:0.04em;text-transform:uppercase;")
        left.addWidget(lt)
        lhint=QLabel("Glisse un perso à droite pour l'ajouter"); lhint.setStyleSheet(f"color:{MUT};font-size:10.5px;")
        left.addWidget(lhint)
        self.avail_scroll=QScrollArea(); self.avail_scroll.setWidgetResizable(True)
        self.avail_scroll.setStyleSheet(f"QScrollArea{{background:{BG2};border:none;border-radius:8px;}}")
        self.avail_container=QWidget(); self.avail_container.setStyleSheet("background:transparent;")
        self.avail_lay=QVBoxLayout(self.avail_container)
        self.avail_lay.setContentsMargins(8,8,8,8); self.avail_lay.setSpacing(6)
        self.avail_scroll.setWidget(self.avail_container)
        left.addWidget(self.avail_scroll,stretch=1)
        cols.addLayout(left,stretch=1)

        right=QVBoxLayout(); right.setSpacing(8)
        rt=QLabel("Dans ce preset — ordre"); rt.setStyleSheet(f"color:{MUT};font-size:11px;font-weight:700;letter-spacing:0.04em;text-transform:uppercase;")
        right.addWidget(rt)
        rhint=QLabel("Change le numéro pour réordonner"); rhint.setStyleSheet(f"color:{MUT};font-size:10.5px;")
        right.addWidget(rhint)
        self.sel_zone=QScrollArea(); self.sel_zone.setWidgetResizable(True)
        self.sel_zone.setStyleSheet(f"QScrollArea{{background:{BG2};border:1px dashed rgba(255,138,30,0.3);border-radius:8px;}}")
        self.sel_container=_PresetDropZone(); self.sel_container.setStyleSheet("background:transparent;")
        self.sel_container.dropped.connect(self._on_dropped)
        self.sel_lay=QVBoxLayout(self.sel_container)
        self.sel_lay.setContentsMargins(8,8,8,8); self.sel_lay.setSpacing(6)
        self.sel_zone.setWidget(self.sel_container)
        right.addWidget(self.sel_zone,stretch=1)
        cols.addLayout(right,stretch=1)

        lay.addLayout(cols,stretch=1)
        self._rebuild_lists()

        self.add_button("Annuler","ghost",self.reject)
        self.add_button("Sauvegarder","primary",self._save)

    def _clear_lay(self,lay):
        while lay.count():
            item=lay.takeAt(0)
            if item.widget(): item.widget().deleteLater()

    def _rebuild_lists(self):
        self._clear_lay(self.avail_lay)
        self._clear_lay(self.sel_lay)
        classes=self.config.get("classes",{})
        sexes=self.config.get("sexes",{})

        avail_names=[n for n in self._all_known() if n not in self._selected]
        if not avail_names:
            empty=QLabel("Tous les persos connus sont déjà dans ce preset.")
            empty.setStyleSheet(f"color:{MUT};font-size:11px;")
            empty.setWordWrap(True)
            self.avail_lay.addWidget(empty)
        for name in avail_names:
            pix=make_avatar(classes.get(name,""),30,sexes.get(name,"h"))
            self.avail_lay.addWidget(_AvailCharRow(name,pix))
        self.avail_lay.addStretch()

        if not self._selected:
            empty=QLabel("Glisse des persos ici pour construire le preset.")
            empty.setStyleSheet(f"color:{MUT};font-size:11px;")
            empty.setWordWrap(True)
            self.sel_lay.addWidget(empty)
        count=len(self._selected)
        self._sel_rows={}
        for i,name in enumerate(self._selected):
            pix=make_avatar(classes.get(name,""),30,sexes.get(name,"h"))
            row=_SelectedCharRow(name,pix,i+1,count)
            row.removed.connect(self._on_removed)
            row.moved.connect(self._on_moved)
            self.sel_lay.addWidget(row)
            self._sel_rows[name]=row
        self.sel_lay.addStretch()

    def _on_dropped(self,name):
        if name and name not in self._selected:
            self._selected.append(name)
            self._rebuild_lists()

    def _on_removed(self,name):
        if name in self._selected:
            self._selected.remove(name)
            self._rebuild_lists()

    def _on_moved(self,name,delta):
        if name not in self._selected: return
        idx=self._selected.index(name)
        new_idx=max(0,min(idx+delta,len(self._selected)-1))
        if new_idx==idx: return
        self._selected.pop(idx)
        self._selected.insert(new_idx,name)
        self._rebuild_lists()

    def _save(self):
        name=self.name_inp.text().strip()
        if not name:
            self.name_inp.setStyleSheet(f"border:1px solid {RED};"); self.name_inp.setPlaceholderText("Donne un nom au preset"); self.name_inp.setFocus(); return
        preset={"name":name,"order":list(self._selected)}
        presets=self.config.get("presets",[])
        if self.idx>=0 and self.idx<len(presets): presets[self.idx]=preset
        else: presets.append(preset)
        self.config.set("presets",presets); self.config.save()
        self.saved.emit(); self.accept()

class RosterPanel(QWidget):
    """Presets de roster : chaque roster est une liste indépendante de persos
    (un même perso peut appartenir à plusieurs rosters). Appliquer un roster
    active ces persos-là et désactive les autres dans le cycle Tab/fermer
    team/etc. via DofusLogic.apply_roster() — ne touche pas à l'ordre."""
    roster_applied = pyqtSignal()

    def __init__(self,config,logic,parent=None):
        super().__init__(parent); self.config=config; self.logic=logic
        lay=QVBoxLayout(self); lay.setContentsMargins(0,0,0,0); lay.setSpacing(8)
        hrow=QHBoxLayout()
        hrow.addWidget(section_label("ROSTERS")); hrow.addStretch()
        add=QPushButton("+"); add.setFixedSize(24,24)
        add.setStyleSheet(f"background:rgba(255,138,30,0.12);color:{ACC};border:1px solid rgba(255,138,30,0.3);border-radius:5px;font-size:14px;font-weight:700;")
        add.setToolTip("Nouveau roster"); add.clicked.connect(self._new_roster); hrow.addWidget(add)
        lay.addLayout(hrow)
        self.container=QWidget(); self.vlay=QVBoxLayout(self.container)
        self.vlay.setContentsMargins(0,0,0,0); self.vlay.setSpacing(4); self.vlay.addStretch()
        lay.addWidget(self.container)
        self.refresh_rosters()

    def refresh_rosters(self):
        while self.vlay.count()>1:
            item=self.vlay.takeAt(0)
            if item.widget(): item.widget().deleteLater()
        rosters=self.config.get("team_presets",[])
        if not rosters:
            empty=QLabel("Aucun roster — crée-en un avec +")
            empty.setStyleSheet(f"color:{MUT};font-size:11px;"); self.vlay.insertWidget(0,empty); return
        classes=self.config.get("classes",{})
        sexes=self.config.get("sexes",{})
        for i,r in enumerate(rosters):
            row=QWidget(); rl=QHBoxLayout(row); rl.setContentsMargins(8,4,8,4); rl.setSpacing(8)
            row.setObjectName(f"RosterRow{i}")
            row.setStyleSheet(f"QWidget#RosterRow{i}{{background:{BG2};border-radius:6px;}}")
            members=r.get("members",[])
            if members:
                icon_av=QLabel(); icon_av.setFixedSize(20,20)
                icon_av.setStyleSheet("background:transparent;")
                icon_pix=make_avatar(classes.get(members[0],""),20,sexes.get(members[0],"h"))
                if icon_pix: icon_av.setPixmap(icon_pix)
                rl.addWidget(icon_av)
            name_lbl=QLabel(r["name"]); name_lbl.setStyleSheet(f"font-weight:700;font-size:12px;color:{TEXT};"); rl.addWidget(name_lbl)
            count=QLabel(f"{len(members)} persos"); count.setStyleSheet(f"color:{MUT};font-size:10px;"); rl.addWidget(count)
            rl.addStretch()
            apply=QPushButton("▶ Appliquer")
            apply.setStyleSheet(f"background:rgba(255,138,30,0.1);color:{ACC};border:1px solid rgba(255,138,30,0.25);border-radius:5px;padding:3px 10px;font-size:11px;font-weight:700;")
            apply.clicked.connect(lambda _,r=r: self._apply(r)); rl.addWidget(apply)
            edit=QPushButton("✏"); edit.setFixedSize(24,24)
            edit.setStyleSheet(f"background:rgba(255,255,255,0.04);color:{MUT};border:none;border-radius:4px;"); edit.clicked.connect(lambda _,idx=i: self._edit_roster(idx)); rl.addWidget(edit)
            rm=QPushButton("✕"); rm.setFixedSize(24,24)
            rm.setStyleSheet(f"QPushButton{{background:transparent;color:rgba(224,85,85,0.35);border:none;border-radius:4px;}}QPushButton:hover{{color:{RED};background:rgba(224,85,85,0.1);}}")
            rm.clicked.connect(lambda _,idx=i: self._delete(idx)); rl.addWidget(rm)
            self.vlay.insertWidget(self.vlay.count()-1,row)

    def _apply(self,roster):
        self.logic.apply_roster(roster.get("members",[]))
        self.roster_applied.emit()

    def _delete(self,idx):
        rosters=self.config.get("team_presets",[])
        if not (0<=idx<len(rosters)): return
        if not ui_confirm(self,"Supprimer ce roster ?",f"Le roster « {rosters[idx].get('name','?')} » sera supprimé définitivement.",ok="Supprimer",danger=True): return
        rosters.pop(idx)
        self.config.set("team_presets",rosters); self.config.save(); self.refresh_rosters()

    def _new_roster(self): self._open_editor(-1)
    def _edit_roster(self,idx): self._open_editor(idx)

    def _open_editor(self,idx):
        dlg=RosterEditor(self.config,idx,self); dlg.saved.connect(self.refresh_rosters); dlg.exec()

class RosterEditor(DtDialog):
    saved=pyqtSignal()
    def __init__(self,config,idx,parent=None):
        super().__init__(parent,"Roster d'équipe","Coche les personnages qui font partie de cette équipe.",icon="icon_group.png",width=420,height=560)
        self.config=config; self.idx=idx
        rosters=self.config.get("team_presets",[])
        if idx>=0 and idx<len(rosters):
            self.roster=rosters[idx].copy()
        else:
            self.roster={"name":"","members":[]}
        self._build()

    def _build(self):
        lay=self.body
        lay.addWidget(self.section("Nom du roster"))
        self.name_inp=QLineEdit(self.roster.get("name","")); self.name_inp.setPlaceholderText("Ex : Farm Abysse"); self.name_inp.setFixedHeight(36); lay.addWidget(self.name_inp)
        lay.addWidget(self.section("Personnages"))

        scroll=QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setStyleSheet(f"QScrollArea{{background:{BG2};border:1px solid {BORDER};border-radius:8px;}}")
        list_w=QWidget(); list_l=QVBoxLayout(list_w); list_l.setContentsMargins(6,6,6,6); list_l.setSpacing(2)
        scroll.setWidget(list_w); lay.addWidget(scroll,1)
        self._build_char_list(list_l)
        self.add_button("Annuler","ghost",self.reject)
        self.add_button("Sauvegarder","primary",self._save)

    def _build_char_list(self,list_l):
        all_known=self.config.get("custom_order",[])
        members=self.roster.get("members",[])
        self.checks={}
        for name in all_known:
            row=QWidget(); rl=QHBoxLayout(row); rl.setContentsMargins(8,6,8,6); rl.setSpacing(10)
            chk=QCheckBox(); chk.setChecked(name in members); rl.addWidget(chk)
            av=QLabel(); av.setFixedSize(28,28)
            av.setStyleSheet("background:transparent;border:none;")
            pix=make_avatar(self.config.get("classes",{}).get(name,""),28,self.config.get("sexes",{}).get(name,"h"))
            if pix: av.setPixmap(pix)
            rl.addWidget(av)
            lbl=QLabel(name); lbl.setStyleSheet(f"font-weight:600;color:{TEXT};background:transparent;border:none;"); rl.addWidget(lbl)
            rl.addStretch()
            self.checks[name]=chk
            list_l.addWidget(row)
        list_l.addStretch()

    def _save(self):
        name=self.name_inp.text().strip()
        if not name:
            self.name_inp.setStyleSheet(f"border:1px solid {RED};"); self.name_inp.setPlaceholderText("Donne un nom au roster"); self.name_inp.setFocus(); return
        members=[n for n,chk in self.checks.items() if chk.isChecked()]
        roster={"name":name,"members":members}
        rosters=self.config.get("team_presets",[])
        if self.idx>=0 and self.idx<len(rosters): rosters[self.idx]=roster
        else: rosters.append(roster)
        self.config.set("team_presets",rosters); self.config.save()
        self.saved.emit(); self.accept()

# ── Mini Toolbar ──────────────────────────────────────────────────────────────
class _InstantTooltipStyle(QProxyStyle):
    """Tooltip sans délai — le style Qt par défaut attend ~700ms avant
    d'afficher le tooltip, ce qui rend le survol des avatars peu réactif."""
    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.StyleHint.SH_ToolTip_WakeUpDelay:
            return 0
        return super().styleHint(hint, option, widget, returnData)


def _tb_qss(hover, text_size, radius=9):
    """Style commun des boutons de la barre flottante."""
    return (f"QPushButton{{background:transparent;color:{MUT};border:none;border-radius:{radius}px;font-size:{text_size}px;font-weight:700;}}"
            f"QPushButton:hover{{background:{hover};color:{TEXT};}}QPushButton:pressed{{background:rgba(255,255,255,0.15);}}")


class ArtButton(QPushButton):
    """Bouton dont l'image est dessinée à la main, au pixel près : taille physique = taille logique × ratio de CET écran,
    position alignée sur la grille de pixels, réduction par paliers. Une QIcon classique est étirée par Qt quand le ratio
    est fractionnaire (125 %, 150 %) et sans lissage dans un bouton — d'où des icônes floues ou en escalier."""
    def __init__(self, *a):
        super().__init__(*a); self._src = None; self._n = 0; self._cache = {}

    def set_art(self, src, n):
        self._src = src; self._n = n; self._cache = {}; self.update()

    def paintEvent(self, e):
        super().paintEvent(e)            # fond / bordure / texte éventuel (QSS)
        if self._src is None: return
        d = self.devicePixelRatioF(); t = max(1, round(self._n * d))
        pm = self._cache.get(t)
        if pm is None:
            pm = smooth_scale(self._src, t); pm.setDevicePixelRatio(d); self._cache[t] = pm
        x = round((self.width() * d - pm.width()) / 2) / d
        y = round((self.height() * d - pm.height()) / 2) / d
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(QPointF(x, y), pm)


class _BarFrame(QWidget):
    """Fond de la barre flottante, dessiné à la main (antialiasing propre, contrairement à un border-radius QSS
    sur fenêtre translucide) : dégradé sombre, filet 1px discret et liseré orange sur le bord de départ."""
    def __init__(self, parent=None, radius=16):
        super().__init__(parent); self.radius = radius; self.vertical = False
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rad = min(self.radius, r.height() / 2, r.width() / 2)
        path = QPainterPath(); path.addRoundedRect(r, rad, rad)
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, QColor("#1a2029")); g.setColorAt(1, QColor("#0f141b"))
        p.fillPath(path, g)
        p.setPen(QPen(QColor(255, 255, 255, 30), 1)); p.drawPath(path)
        # liseré orange : fin trait lumineux le long du bord haut (ou gauche en vertical)
        inset = rad + 4
        if self.vertical:
            a, b = QPointF(r.left() + 0.5, r.top() + inset), QPointF(r.left() + 0.5, r.bottom() - inset)
        else:
            a, b = QPointF(r.left() + inset, r.top() + 0.5), QPointF(r.right() - inset, r.top() + 0.5)
        lg = QLinearGradient(a, b)
        lg.setColorAt(0, QColor(255, 138, 30, 0)); lg.setColorAt(0.5, QColor(255, 138, 30, 120)); lg.setColorAt(1, QColor(255, 138, 30, 0))
        p.setPen(QPen(QBrush(lg), 1)); p.drawLine(a, b)


class _ResizeHandle(QWidget):
    """Poignée de redimensionnement au coin de la barre : on tire pour l'allonger / l'épaissir (voir MiniToolbar._on_resize)."""
    def __init__(self, parent, cb):
        super().__init__(parent); self._cb = cb
        self.setFixedSize(14, 14); self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        self.setToolTip("Tirer pour redimensionner la barre\n(horizontal : longueur / vertical : épaisseur — selon le sens de la barre)")

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(255, 138, 30, 170))
        for i in range(3):
            for j in range(3):
                if i + j >= 2: p.drawEllipse(QPointF(3 + i * 4, 3 + j * 4), 1.1, 1.1)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton: self._cb("start", e.globalPosition().toPoint())
    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton: self._cb("move", e.globalPosition().toPoint())
    def mouseReleaseEvent(self, e): self._cb("end", e.globalPosition().toPoint())


class _Grip(QWidget):
    """Poignée de déplacement : 6 points, orientée selon le sens de la barre."""
    def __init__(self):
        super().__init__(); self._v = False; self._k = 1.0
        self.setCursor(Qt.CursorShape.SizeAllCursor); self.set_vertical(False)

    def set_vertical(self, v, k=None):
        self._v = v; self._k = self._k if k is None else k
        a, b = round(24 * self._k), max(4, round(10 * self._k))
        self.setFixedSize(*((a, b) if v else (b, a))); self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(122, 125, 138, 190))
        cols, rows = (3, 2) if self._v else (2, 3)
        g = 5 * self._k; r = max(0.7, 1.2 * self._k)
        x0 = (self.width() - (cols - 1) * g) / 2; y0 = (self.height() - (rows - 1) * g) / 2
        for i in range(cols):
            for j in range(rows):
                p.drawEllipse(QPointF(x0 + i * g, y0 + j * g), r, r)


class _Sep(QWidget):
    """Séparateur fin ; devient horizontal quand la barre est verticale."""
    def __init__(self):
        super().__init__(); self._k = 1.0; self.set_vertical(False)

    def set_vertical(self, v, k=None):
        self._k = self._k if k is None else k; n = max(6, round(22 * self._k))
        self.setFixedSize(*((n, 1) if v else (1, n))); self.update()

    def paintEvent(self, _):
        QPainter(self).fillRect(self.rect(), QColor(255, 255, 255, 26))


class MiniToolbar(QWidget):
    """Barre flottante : poignée + logo, bande d'avatars des personnages détectés (anneau orange sur le perso actif,
    pastille de statut), actions rapides (havre-sac, zaap, potions, inventaire), puis pivoter / réduire / fermer.
    Horizontale ou verticale (réglage mémorisé : mini_toolbar_vertical). « Réduire » replie la barre en pastille (self.nub)."""

    def __init__(self,config,logic,on_show,on_navigate=None):
        super().__init__(None,Qt.WindowType.Tool|Qt.WindowType.FramelessWindowHint|Qt.WindowType.WindowStaysOnTopHint)
        self.config=config; self.logic=logic; self.on_show=on_show; self.on_navigate=on_navigate; self._drag=None
        self._collapsed=False
        self._instant_tooltip=_InstantTooltipStyle()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self._vertical=bool(config.get("mini_toolbar_vertical",False))
        M=self._MARGIN

        def mkb(icon,tip,icon_file=None,size=(40,36),icon_size=30,hover="rgba(255,255,255,0.09)",text_size=15,scalable=True,chrome=False):
            b=ArtButton("" if icon_file else icon); b.setFixedSize(*size); b.setToolTip(tip)
            if scalable: self._scal.append((b,size,icon_size,icon_file))
            if chrome: self._chrome.append((b,size,text_size,hover))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(_tb_qss(hover,text_size))
            if icon_file:
                art=load_art(icon_file)
                if art is not None: b.set_art(art,icon_size)
                else: b.setText(icon)  # PNG absent du skin/ → fallback emoji
            return b
        self._seps=[]; self._scal=[]; self._chrome=[]; self._accounts_last=[]
        def sep():
            s=_Sep(); self._seps.append(s); return s

        # ── Barre complète ──────────────────────────────────────────────
        bar=_BarFrame(self)
        lay=QBoxLayout(QBoxLayout.Direction.LeftToRight,bar); lay.setSpacing(6)
        self.bar=bar; self._inner_lay=lay

        self._grip=_Grip(); self._grip.setToolTip("Glisser pour déplacer — clic droit : régler la taille"); lay.addWidget(self._grip)

        egg=load_icon("logo.png",20)
        logo=ArtButton(); logo.setFixedSize(30,30)
        logo.setCursor(Qt.CursorShape.PointingHandCursor)
        logo.setToolTip("Réafficher la fenêtre principale de DofusTeam")
        if load_art("logo.png") is not None: logo.set_art(load_art("logo.png"),22)
        logo.setStyleSheet("QPushButton{background:transparent;border:none;border-radius:9px;}QPushButton:hover{background:rgba(255,255,255,0.09);}")
        logo.clicked.connect(lambda: self.on_show())
        self._logo=logo
        self._upd_dot=QLabel(logo); self._upd_dot.setFixedSize(10,10); self._upd_dot.hide()
        self._upd_dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._upd_dot.setStyleSheet("background:#ff8a1e;border:2px solid #0f141b;border-radius:5px;")
        self._scal.append((logo,(30,30),22,"logo.png"))
        lay.addWidget(logo)

        # Bande d'avatars — peuplée par _rebuild_char_icons(), séparateur affiché
        # seulement quand des comptes sont détectés (garde l'aspect « replié » avant scan).
        self._char_sep=sep(); self._char_sep.setVisible(False)
        lay.addWidget(self._char_sep)
        self._char_container=QWidget()
        self._char_lay=QGridLayout(self._char_container)   # 1 ligne (≤ 4 persos) ou 2 lignes/colonnes au-delà
        self._char_lay.setContentsMargins(0,0,0,0); self._char_lay.setSpacing(6)
        self._char_stacks=[]; self._char_badges=[]; self._settings=None
        lay.addWidget(self._char_container)
        self._char_btns=[]

        lay.addWidget(sep())

        self.b_hsac=mkb("🏠","Havre-sac + Zaap",icon_file="havre-sac.png")
        self.b_zaap=mkb("⚡","Zaap favoris ⭐ (3.7)\nColle /zaap x y dans le chat du chef : tout le groupe se téléporte avec lui",icon_file="icon_zaap.png")
        self.b_recall=mkb("🧪","Potion de rappel\nSwitch de fenêtre + renvoie le raccourci de rappel sur tous les persos (déjà bind côté jeu)",icon_file="potion-rappel.png")
        self.b_bonta=mkb("🔵","Potion de Bonta\nSwitch de fenêtre + renvoie le raccourci Bonta sur tous les persos (déjà bind côté jeu)",icon_file="potion-bonta.png")
        self.b_brakmar=mkb("🔴","Potion de Brakmar\nSwitch de fenêtre + renvoie le raccourci Brakmar sur tous les persos (déjà bind côté jeu)",icon_file="potion-brakmar.png")
        self.b_inv=mkb("🎒","Inventaire\nSwitch de fenêtre + renvoie le raccourci inventaire sur tous les persos (déjà bind côté jeu)",icon_file="inventaire.png")
        self.b_hsac.clicked.connect(self._quick_hsac)
        self.b_hsac.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.b_hsac.customContextMenuRequested.connect(lambda: self._show_zaap_menu())
        self.b_hsac.setToolTip("Havre-sac + Zaap\nClic gauche: ouvrir tous les havresacs\nClic droit: zaap favoris ⭐")
        self.b_zaap.clicked.connect(self._quick_zaap)
        self.b_recall.clicked.connect(lambda: self.logic.trigger_recall_potion() if self.logic else None)
        self.b_bonta.clicked.connect(lambda: self.logic.trigger_bonta_potion() if self.logic else None)
        self.b_brakmar.clicked.connect(lambda: self.logic.trigger_brakmar_potion() if self.logic else None)
        self.b_inv.clicked.connect(lambda: self.logic.trigger_inventaire() if self.logic else None)
        for w in (self.b_hsac,self.b_zaap,self.b_recall,self.b_bonta,self.b_brakmar,self.b_inv): lay.addWidget(w)
        # Boutons optionnels — cachés si l'utilisateur décoche le raccourci
        # correspondant dans la page Raccourcis (voir refresh_quick_actions).
        # b_zaap (Zaap favoris) n'a pas de touche/case associée, il reste
        # toujours affiché.
        self._quick_potion_btns={
            "game_haven_key":self.b_hsac,"recall_key":self.b_recall,
            "bonta_key":self.b_bonta,"brakmar_key":self.b_brakmar,
            "inventaire_key":self.b_inv,
        }

        lay.addWidget(sep())

        self.b_rot=mkb("⇅","",size=(28,28),text_size=16,scalable=False,chrome=True)
        self.b_min=mkb("–","Réduire en pastille",size=(28,28),text_size=16,scalable=False,chrome=True)
        self.b_close=mkb("✕","Fermer la barre (revenir à DofusTeam)",size=(28,28),hover="rgba(224,92,92,0.28)",text_size=13,scalable=False,chrome=True)
        self.b_rot.clicked.connect(self._toggle_orientation)
        self.b_min.clicked.connect(self._toggle_collapse)
        self.b_close.clicked.connect(lambda:(self.hide(),self.on_show()))
        for w in (self.b_rot,self.b_min,self.b_close): lay.addWidget(w)

        # ── Pastille repliée (état « minimisé ») ────────────────────────
        nub=_BarFrame(self,radius=20)
        nlay=QHBoxLayout(nub); nlay.setContentsMargins(9,5,5,5); nlay.setSpacing(4)
        nub_logo=QLabel(); nub_logo.setStyleSheet("background:transparent;")
        if egg: nub_logo.setPixmap(egg.pixmap(QSize(20,20),device_ratio()))
        nlay.addWidget(nub_logo)
        expand=mkb("»","Déplier la barre",size=(26,26),text_size=15,scalable=False)
        expand.clicked.connect(self._toggle_collapse)
        nlay.addWidget(expand)
        nub.adjustSize(); nub.hide()
        self.nub=nub

        self._handle=_ResizeHandle(self,self._on_resize); self._rs=None
        self._apply_metrics()
        self.refresh_quick_actions()   # appelle _fit() : taille de la fenêtre = barre + marge d'ombre
        self._apply_orientation()
        self.move(config.get("mini_toolbar_x",100),config.get("mini_toolbar_y",100))

    _MARGIN=12   # marge transparente autour de la barre : sert à l'ombre portée

    def paintEvent(self,_):
        """Ombre portée dessinée à la main (couches de rectangles arrondis translucides). Un QGraphicsDropShadowEffect
        faisait rendre la barre et ses icônes dans un pixmap à la taille logique, étiré ensuite → rendu pixélisé."""
        t=self.nub if self._collapsed else self.bar
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setPen(Qt.PenStyle.NoPen)
        r=QRectF(t.geometry()); rad=min(getattr(t,"radius",16),r.height()/2)
        for i in range(11,0,-1):
            p.setBrush(QColor(0,0,0,9))
            p.drawRoundedRect(r.adjusted(-i,-i+3,i,i+3),rad+i,rad+i)

    def _fit(self):
        """Recalcule la taille de la fenêtre d'après la barre (ou la pastille) + marge d'ombre. Le conteneur d'avatars
        a sa propre layout imbriquée : on l'active avant celle de la barre, sinon adjustSize() lit un sizeHint périmé."""
        M=self._MARGIN
        # Taille du conteneur d'avatars CALCULÉE (et non lue dans la grille, dont le sizeHint est parfois périmé juste après
        # une reconstruction → conteneur trop étroit, avatars écrasés les uns sur les autres).
        n=len(self._char_stacks)
        if n:
            st=self._char_stacks[0].width(); sp=self._spacing(); cols=self._char_cols(); rows=-(-n//cols)
            along=cols*st+(cols-1)*sp; across=rows*st+(rows-1)*sp
            self._char_container.setFixedSize(*((across,along) if self._vertical else (along,across)))
        else:
            self._char_container.setFixedSize(0,0)
        self._char_lay.invalidate(); self._char_lay.activate()
        self.bar.layout().activate(); self.bar.adjustSize()
        self.bar.move(M,M); self.nub.move(M,M)
        t=self.nub if self._collapsed else self.bar
        self.resize(t.width()+2*M,t.height()+2*M)
        self._place_settings()
        self._handle.setVisible(not self._collapsed)
        self._handle.move(M+t.width()-6,M+t.height()-6); self._handle.raise_()

    def _scale(self): return max(40,min(250,int(self.config.get("mini_toolbar_scale",100))))/100
    def _spacing(self): return max(2,min(60,int(self.config.get("mini_toolbar_spacing",6))))

    def _chrome_scale(self): return max(0.4,min(1.0,self._scale()))

    def _apply_margins(self):
        k=self._chrome_scale(); a,b=round(12*k),round(8*k)
        self._inner_lay.setContentsMargins(*((b,a,b,b) if self._vertical else (a,b,b,b)))

    def _av(self):
        """Tailles de l'avatar d'après l'échelle : (pastille, icône, rayon)."""
        st=round(36*self._scale()); return st,round(30*self._scale()),st//2

    def _apply_metrics(self):
        """Applique l'échelle (taille des boutons/avatars) et l'espacement réglés par l'utilisateur."""
        sc=self._scale(); sp=self._spacing()
        ck=self._chrome_scale()
        for b,(w,h),isz,f in self._scal:
            b.setFixedSize(max(8,round(w*sc)),max(8,round(h*sc))); n=max(6,round(isz*sc))
            if f and load_art(f) is not None: b.set_art(load_art(f),n)
        # poignée, séparateurs, boutons pivoter/réduire/fermer et marges : suivent l'échelle sans passer sous 40 %
        for b,(w,h),ts,hv in self._chrome:
            b.setFixedSize(max(10,round(w*ck)),max(10,round(h*ck))); b.setStyleSheet(_tb_qss(hv,max(8,round(ts*ck)),max(4,round(9*ck))))
        self._grip.set_vertical(self._vertical,ck)
        if self._upd_dot.isVisible(): self._upd_dot.move(self._logo.width()-11,0)
        for sp_ in self._seps: sp_.set_vertical(self._vertical,ck)
        self._apply_margins()
        self._inner_lay.setSpacing(sp); self._char_lay.setHorizontalSpacing(sp); self._char_lay.setVerticalSpacing(sp)
        if self._accounts_last: self._rebuild_char_icons(self._accounts_last)
        else: self._fit()

    def contextMenuEvent(self,e):
        """Clic droit sur la barre : ouvre / ferme le panneau de réglages (taille, espacement, profils)."""
        if self._collapsed: return
        if self._settings is not None and self._settings.isVisible(): self._settings.close(); return
        self._open_settings()

    def _open_settings(self):
        """Panneau de réglage : une vraie petite fenêtre flottante, PAS un menu popup. Un menu se fermait (et la jauge
        « disparaissait ») dès que la barre se redimensionnait pendant qu'on déplaçait un curseur."""
        v=self._vertical
        panel=QFrame(None,Qt.WindowType.Tool|Qt.WindowType.FramelessWindowHint|Qt.WindowType.WindowStaysOnTopHint)
        panel.setObjectName("BarSettings"); panel.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        panel.setStyleSheet(
            f"QFrame#BarSettings{{background:{PANEL_GRAD};border:1px solid {PANEL_BORDER};border-radius:14px;}}"
            f"QLabel{{background:transparent;color:{TEXT};font-size:12px;}}"
            "QSlider::groove:horizontal{height:4px;border-radius:2px;background:rgba(255,255,255,0.14);}"
            f"QSlider::sub-page:horizontal{{border-radius:2px;background:{ACC};}}"
            f"QSlider::handle:horizontal{{width:14px;height:14px;margin:-5px 0;border-radius:7px;background:{ACC};}}")
        lay=QVBoxLayout(panel); lay.setContentsMargins(14,10,14,12); lay.setSpacing(8)
        head=QHBoxLayout(); ttl=QLabel("Réglage de la barre"); ttl.setStyleSheet(f"color:{MUT};font-size:11px;font-weight:700;letter-spacing:1px;")
        head.addWidget(ttl); head.addStretch()
        x=QPushButton("✕"); x.setFixedSize(22,22); x.setCursor(Qt.CursorShape.PointingHandCursor)
        x.setStyleSheet(f"background:transparent;color:{MUT};border:none;padding:0;font-size:12px;"); x.clicked.connect(panel.close); head.addWidget(x)
        lay.addLayout(head)
        sliders=[]
        def add(label,lo,hi,key,default,fmt):
            row=QHBoxLayout(); row.setSpacing(10)
            name=QLabel(label); name.setMinimumWidth(56)
            sl=QSlider(Qt.Orientation.Horizontal); sl.setRange(lo,hi); sl.setFixedWidth(150); sl.setValue(int(self.config.get(key,default)))
            val=QLabel(fmt(sl.value())); val.setMinimumWidth(44); val.setAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
            tm=QTimer(panel); tm.setSingleShot(True); tm.setInterval(25); tm.timeout.connect(self._apply_metrics)   # un recalcul de la barre au plus toutes les 25 ms
            def changed(xv,key=key,val=val,fmt=fmt,tm=tm):
                val.setText(fmt(xv)); self.config.set(key,xv); tm.start()
            sl.valueChanged.connect(changed)
            for w in (name,sl,val): row.addWidget(w)
            lay.addLayout(row); sliders.append((sl,default))
        add("Largeur" if v else "Hauteur",40,250,"mini_toolbar_scale",100,lambda xv:f"{xv} %")
        add("Hauteur" if v else "Largeur",2,60,"mini_toolbar_spacing",6,lambda xv:f"{xv} px")
        foot=QHBoxLayout(); foot.setSpacing(8)
        prof=QPushButton("🗂  Profils ▾"); prof.setCursor(Qt.CursorShape.PointingHandCursor)
        def show_profiles():
            m=QMenu(panel); self._fill_profiles(m); m.exec(prof.mapToGlobal(prof.rect().bottomLeft()))
        prof.clicked.connect(show_profiles); foot.addWidget(prof)
        rst=QPushButton("↺  Réinitialiser"); rst.setCursor(Qt.CursorShape.PointingHandCursor)
        rst.clicked.connect(lambda:[sl.setValue(d) for sl,d in sliders]); foot.addWidget(rst)
        lay.addLayout(foot)
        panel.destroyed.connect(lambda:(self.config.save(),setattr(self,"_settings",None)))
        self._settings=panel; panel.adjustSize(); self._place_settings(); panel.show(); panel.raise_()

    def _place_settings(self):
        """Colle le panneau sous la barre (au-dessus s'il n'y a pas la place), sans sortir de l'écran."""
        p=self._settings
        if p is None: return
        scr=QGuiApplication.screenAt(self.frameGeometry().center()) or QGuiApplication.primaryScreen(); sg=scr.availableGeometry()
        x=self.x()+self._MARGIN; y=self.y()+self.height()+4
        if y+p.height()>sg.bottom(): y=self.y()-p.height()-4
        p.move(max(sg.left()+4,min(x,sg.right()-p.width()-4)),max(sg.top()+4,y))

    _PROFILE_BTN_KEYS=("game_haven_key_on","recall_key_on","bonta_key_on","brakmar_key_on","inventaire_key_on")

    def _profile_snapshot(self):
        c=self.config
        return {"scale":int(c.get("mini_toolbar_scale",100)),"spacing":int(c.get("mini_toolbar_spacing",6)),
                "vertical":bool(c.get("mini_toolbar_vertical",False)),"ring":self._ring(),
                "buttons":{k:bool(c.get(k,True)) for k in self._PROFILE_BTN_KEYS}}

    def apply_profile(self,name):
        p=self.config.get("mini_profiles",{}).get(name)
        if not p: return
        c=self.config
        c.set("mini_toolbar_scale",p.get("scale",100)); c.set("mini_toolbar_spacing",p.get("spacing",6))
        c.set("mini_toolbar_vertical",bool(p.get("vertical",False))); c.set("mini_toolbar_avatar_ring",bool(p.get("ring",False)))
        for k,v in (p.get("buttons") or {}).items(): c.set(k,bool(v))
        c.set("mini_profile_active",name); c.save()
        self._vertical=bool(p.get("vertical",False))
        for key,btn in self._quick_potion_btns.items(): btn.setVisible(c.get(f"{key}_on",True))
        self._apply_orientation(); self._apply_metrics()

    def _profiles_menu(self,menu):
        """Sous-menu « Profils » : mémorise taille, espacement, orientation, cercle des avatars et boutons visibles."""
        self._fill_profiles(menu.addMenu("🗂  Profils de barre"))

    def _fill_profiles(self,sub):
        profs=self.config.get("mini_profiles",{}) or {}
        cur=self.config.get("mini_profile_active","")
        for n in profs:
            sub.addAction(("● " if n==cur else "    ")+n).triggered.connect(lambda _,n=n:self.apply_profile(n))
        if profs: sub.addSeparator()
        def save():
            name=ui_ask_text(self,"Enregistrer le profil","Nom du profil :",text=cur or "",placeholder="ex. 8 persos")
            if not name or not name.strip(): return
            name=name.strip()[:24]; d=dict(self.config.get("mini_profiles",{}) or {}); d[name]=self._profile_snapshot()
            self.config.set("mini_profiles",d); self.config.set("mini_profile_active",name); self.config.save()
        sub.addAction("＋  Enregistrer la barre actuelle…").triggered.connect(save)
        if profs:
            dele=sub.addMenu("🗑  Supprimer")
            for n in profs:
                def rm(_,n=n):
                    d=dict(self.config.get("mini_profiles",{}) or {}); d.pop(n,None); self.config.set("mini_profiles",d)
                    if self.config.get("mini_profile_active","")==n: self.config.set("mini_profile_active","")
                    self.config.save()
                dele.addAction(n).triggered.connect(rm)

    def _gaps(self):
        """Nombre d'espaces entre éléments (barre + bande d'avatars) : sert à convertir un déplacement en espacement."""
        n=sum(1 for i in range(self._inner_lay.count()) if (w:=self._inner_lay.itemAt(i).widget()) is not None and not w.isHidden())
        return max(1,(n-1)+max(0,self._char_cols()-1))

    def _on_resize(self,phase,gpos):
        """Tirer la poignée : le sens de la barre (longueur) règle l'espacement, l'autre sens (épaisseur) règle l'échelle."""
        if phase=="start":
            self._rs=dict(p=gpos,w=self.bar.width(),h=self.bar.height(),sc=int(self.config.get("mini_toolbar_scale",100)),
                          sp=int(self.config.get("mini_toolbar_spacing",6)),gaps=self._gaps()); return
        if not self._rs: return
        r=self._rs
        if phase=="end":
            self.config.save(); self._rs=None; return
        dx=gpos.x()-r["p"].x(); dy=gpos.y()-r["p"].y(); v=self._vertical
        along,across=(dy,dx) if v else (dx,dy)
        thick=r["w"] if v else r["h"]
        sp=max(2,min(60,round(r["sp"]+along/r["gaps"])))
        sc=max(40,min(250,round(r["sc"]*(thick+across)/thick)))
        if (sp,sc)!=(int(self.config.get("mini_toolbar_spacing",6)),int(self.config.get("mini_toolbar_scale",100))):
            self.config.set("mini_toolbar_spacing",sp); self.config.set("mini_toolbar_scale",sc); self._apply_metrics()

    def _apply_orientation(self):
        v=self._vertical
        d=QBoxLayout.Direction.TopToBottom if v else QBoxLayout.Direction.LeftToRight
        self._inner_lay.setDirection(d)
        self._apply_margins()
        ck=self._chrome_scale(); self._grip.set_vertical(v,ck)
        for s in self._seps: s.set_vertical(v,ck)
        self.bar.vertical=v; self.bar.update()
        for i in range(self._inner_lay.count()):
            w=self._inner_lay.itemAt(i).widget()
            if w: self._inner_lay.setAlignment(w,Qt.AlignmentFlag.AlignCenter)
        self._layout_chars()
        self.b_rot.setText("⇄" if v else "⇅")
        self.b_rot.setToolTip("Passer la barre en horizontal" if v else "Passer la barre en vertical")
        self._fit()

    def _toggle_orientation(self):
        self._vertical=not self._vertical
        self.config.set("mini_toolbar_vertical",self._vertical); self.config.save()
        self._apply_orientation()

    def set_update(self,tag):
        """Pastille orange sur le logo : une nouvelle version est disponible (cliquer le logo ouvre l'appli)."""
        self._upd_dot.move(self._logo.width()-11,0); self._upd_dot.show(); self._upd_dot.raise_()
        self._logo.setToolTip(f"{tag} disponible — clique pour ouvrir DofusTeam et l'installer")

    def _toggle_collapse(self):
        self._collapsed = not self._collapsed
        self.bar.setVisible(not self._collapsed)
        self.nub.setVisible(self._collapsed)
        self._fit()

    def update_focus(self,name): self.focus_lbl.setText(name[:10] if name else "—")
    def _quick_zaap(self):
        """Clic sur ⚡ Zaap → liste des favoris (menu identique à l'ancien clic
        droit sur 🏠) : sélectionner un favori ouvre tout + colle/valide la
        destination directement, sans étape manuelle de copier-coller."""
        if self._zaap_chat_warning(): return
        from zaap_popup import ZaapQuickPopup
        from zaap_macro import send_zaap_command
        def pick(_name,x,y):
            send_zaap_command(self.config,self.logic,x,y,on_status=lambda m:print(f"[zaap]{m}"))
        self._zaap_popup=ZaapQuickPopup(self.config,pick,self._open_fav_manager)
        self._zaap_popup.popup_at(self.b_zaap,self._vertical)

    def _zaap_chat_warning(self):
        """Avant d'ouvrir la liste zaap : /zaap n'est envoyé qu'au chef de groupe, il faut donc un chef désigné et son
        chat calibré. True si l'envoi est impossible (la liste ne s'ouvre pas)."""
        if not self.logic or not self.logic.get_cycle_list(): return False   # aucune fenêtre détectée : la liste reste consultable
        from zaap_macro import zaap_leader
        leader=zaap_leader(self.config,self.logic)
        if not leader:
            if ui_confirm(self,"Aucun chef désigné","Le zaap est envoyé au chef de groupe uniquement (le groupe se téléporte avec lui).\n"
                    "Désigne le chef dans « Mes équipes ».",ok="Choisir le chef",cancel="Plus tard") and self.on_navigate:
                self.on_show(); self.on_navigate("mes_equipes")
            return True
        if (self.config.get("macro_positions",{}).get("chat_positions",{}) or {}).get(leader["name"]): return False
        if ui_confirm(self,"Chat du chef non calibré",f"Le zaap est envoyé au chef de groupe ({leader['name']}) uniquement : "
                "son chat doit être calibré.",ok="Calibrer maintenant",cancel="Plus tard") and self.on_navigate:
            self.on_show(); self.on_navigate("calibration")
        return True

    def _quick_hsac(self):
        if not PYAUTOGUI_OK or not self.logic: return
        from zaap_macro import quick_havresac_zaap
        quick_havresac_zaap(self.config, self.logic, on_status=lambda m:print(f"[hsac]{m}"))

    def _show_zaap_menu(self):
        """Clic sur ⚡ Zaap → menu des favoris. Envoie désormais la commande
        3.7 (send_zaap_command — /zaap x y collé dans chaque fenêtre
        calibrée "Chat (3.7)"), plutôt que l'ancien run_zaap_to_destination
        (havre-sac + clic zaap + recherche), resté dans zaap_favorites.py en
        fallback mais plus déclenché depuis ce menu."""
        if self._zaap_chat_warning(): return
        from zaap_data import ZAAPS, get_favorites
        from zaap_macro import send_zaap_command
        coords_by_name = {z["name"]: z["coords"] for z in ZAAPS}
        favs = get_favorites(self.config)
        menu = QMenu(self)   # style commun : APP_STYLE (ui_kit), même rendu que tous les menus de l'appli
        menu.addAction("⭐  Gérer les favoris").triggered.connect(self._open_fav_manager)
        if favs:
            menu.addSeparator()
            for name in favs:
                coords = coords_by_name.get(name)
                if not coords: continue
                x, y = coords
                menu.addAction(f"{name}").triggered.connect(
                    lambda _, x=x, y=y: send_zaap_command(self.config, self.logic, x, y,
                        on_status=lambda m: print(f"[zaap_fav]{m}"))
                )
        menu.exec(self.b_hsac.mapToGlobal(self.b_hsac.rect().bottomLeft()))

    def _open_fav_manager(self):
        if self.on_navigate:
            self.on_show()
            self.on_navigate("zaap_menu")
            return
        from zaap_favorites import ZaapFavoritesDialog
        ZaapFavoritesDialog(self.config, self).exec()

    def _rebuild_char_icons(self, accounts):
        """Rebuild character icon strip after scan — avatars ronds + pastille de statut
        (style bande d'avatars DoFrame), peuplés dans self._char_lay (voir __init__)."""
        for w in self._char_stacks:
            self._char_lay.removeWidget(w)
            w.hide(); w.setParent(None); w.deleteLater()   # détaché tout de suite : sinon il reste affiché jusqu'au prochain tour de boucle
        self._char_stacks = []; self._char_btns = []; self._char_badges = []
        # Défensif : un même hwnd ne doit apparaître qu'une fois (évite un
        # doublon si un scan renvoie deux fois la même fenêtre).
        seen_hwnds = set()
        deduped = []
        for acc in accounts:
            h = acc.get("hwnd")
            if h is not None and h in seen_hwnds:
                continue
            if h is not None:
                seen_hwnds.add(h)
            deduped.append(acc)
        accounts = deduped; self._accounts_last = accounts
        self._char_sep.setVisible(bool(accounts))

        for acc in accounts:
            st, isz, rad = self._av()
            stack = QWidget(); stack.setFixedSize(st, st)
            b = ArtButton(stack); b.setGeometry(0, 0, st, st)
            b.setToolTip(f"{acc['name']} — {acc.get('classe') or 'classe inconnue'}")
            b.setStyle(self._instant_tooltip); b.setCursor(Qt.CursorShape.PointingHandCursor)
            src = avatar_source(acc.get("classe", ""), self.config.get("sexes", {}).get(acc["name"], "h"))
            if src is not None: b.set_art(src, isz)
            else: b.setText((acc["name"] or "?")[:1].upper())   # classe inconnue : initiale du perso
            b.setStyleSheet(self._avatar_qss(False, rad, self._ring()))
            b.clicked.connect(lambda _, n=acc["name"]: self.logic.switch_to_name(n) if self.logic else None)
            ds = max(4, min(22, round(10 * self._scale())))   # pastille de statut proportionnelle
            dot = QLabel(stack); dot.setGeometry(st - ds - 1, st - ds - 1, ds, ds)
            dot.setStyleSheet(f"background:{GREEN}; border-radius:{ds // 2}px; border:{2 if ds >= 8 else 1}px solid #0f141b;")
            bd = QLabel(stack); bd.setGeometry(st - ds - 1, 0, ds, ds); bd.setAlignment(Qt.AlignmentFlag.AlignCenter)
            bd.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents); bd.setProperty("name", acc["name"]); bd.setProperty("ds", ds)
            self._char_badges.append(bd)
            stack.show()
            self._char_stacks.append(stack); self._char_btns.append(b)
        self._layout_chars()
        self._update_calib_badges()

        # La fenêtre a une taille fixe posée au __init__ — sans ce ré-ajustement,
        # les icônes de personnages ajoutées ci-dessus sont coupées par le bord de la fenêtre.
        # Le conteneur d'avatars a sa propre layout imbriquée : il faut l'activer avant
        # celle de la barre, sinon adjustSize() lit un sizeHint pas encore recalculé.
        self._fit()

        if not hasattr(self, '_focus_timer'):
            self._focus_timer = QTimer(); self._focus_timer.timeout.connect(self._update_focus_highlight)
            self._focus_timer.start(100)

    def _ring(self): return bool(self.config.get("mini_toolbar_avatar_ring",False))

    _ROW_MAX=4   # au-delà de 4 personnages, la bande d'avatars passe sur 2 lignes (2 colonnes en vertical)

    def _char_cols(self):
        """Nombre d'avatars dans le sens de la barre : tous s'il y en a ≤ 4, sinon la moitié (arrondie au-dessus)."""
        n=len(self._char_stacks)
        return n if n<=self._ROW_MAX else -(-n//2)

    def _layout_chars(self):
        """Replace les avatars dans la grille : 1re moitié sur la 1re ligne (colonne en vertical), le reste sur la 2e."""
        lay=self._char_lay
        for w in self._char_stacks: lay.removeWidget(w)
        n=self._char_cols(); v=self._vertical
        for i,w in enumerate(self._char_stacks):
            a,b=divmod(i,n) if n else (0,0)     # a = n° de ligne (0/1), b = rang le long de la barre
            lay.addWidget(w,b if v else a,a if v else b,Qt.AlignmentFlag.AlignCenter)
        if self.isVisible() or self._char_stacks: self._fit()

    @staticmethod
    def _avatar_qss(active, r=18, ring=True):
        """Pastille d'avatar : anneau orange (DA DofusTeam) sur le perso dont la fenêtre est au premier plan. Avec
        ring=False (réglage mini_toolbar_avatar_ring), les avatars au repos n'ont ni fond ni cercle autour."""
        if not ring:
            if active:
                return (f"QPushButton{{background:rgba(255,138,30,0.14);border:2px solid #ff8a1e;border-radius:{r}px;color:#e8e9ed;font-weight:700;}}")
            return (f"QPushButton{{background:transparent;border:none;border-radius:{r}px;color:#7a7d8a;font-weight:700;}}"
                    "QPushButton:hover{background:rgba(255,255,255,0.08);}")
        if active:
            return (f"QPushButton{{background:rgba(255,138,30,0.14);border:2px solid #ff8a1e;border-radius:{r}px;color:#e8e9ed;font-weight:700;}}")
        return (f"QPushButton{{background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.10);border-radius:{r}px;color:#7a7d8a;font-weight:700;}}"
                "QPushButton:hover{background:rgba(255,138,30,0.10);border-color:rgba(255,138,30,0.65);}")

    def _update_calib_badges(self):
        """Pastille « ! » orange sur l'avatar du CHEF tant que son chat n'est pas calibré (/zaap ne passe que par lui) ;
        elle disparaît une fois calibré."""
        pos = self.config.get("macro_positions", {}).get("chat_positions", {}) or {}
        for bd in getattr(self, "_char_badges", []):
            name = bd.property("name"); ds = bd.property("ds") or 10
            ok = bool(pos.get(name)) or name != self.config.get("leader_name","")
            key = (ok, ds)
            if bd.property("_k") == key: continue
            bd.setProperty("_k", key)
            col = "#ff8a1e"
            bd.setText("!")
            bd.setStyleSheet(f"background:{col};color:#0b0f14;border:{2 if ds >= 8 else 1}px solid #0f141b;border-radius:{ds // 2}px;font-size:{max(5, round(ds * 0.62))}px;font-weight:900;")
            bd.setToolTip("Chat du chef non calibré — nécessaire pour /zaap (page Calibration)")
            bd.setVisible(ds >= 7 and not ok)   # calibré : la pastille disparaît

    def _update_focus_highlight(self):
        self._update_calib_badges()
        if not WINDOWS or not hasattr(self, '_char_btns'): return
        try: fg = win32gui.GetForegroundWindow()
        except: return
        accounts = self.logic.get_cycle_list() if self.logic else []
        hwnd_map = {a["hwnd"]: a["name"] for a in accounts if a.get("hwnd")}
        fg_name = hwnd_map.get(fg)
        active = None
        for i, b in enumerate(self._char_btns):
            if i < len(accounts) and accounts[i]["name"] == fg_name: active = i
            qss = self._avatar_qss(False, self._av()[2], self._ring())
            if b.styleSheet() != qss: b.setStyleSheet(qss)
        self._glide_to(active, fg_name)

    def _glide_to(self, index, name):
        """Place l'anneau orange sur l'avatar actif (il glisse depuis le précédent)."""
        if getattr(self, "_glide", None) is None: self._glide = Glide(self._char_container)
        if index is None or index >= len(self._char_stacks):
            self._glide.follow(None, None); return
        self._glide.follow(name, self._char_stacks[index].geometry())

    def refresh_quick_actions(self):
        """Affiche/cache les boutons potion selon leur case à cocher dans la
        page Raccourcis (clé_on) — appelé au démarrage et à chaque
        modification de cette page (voir on_change dans MainWindow)."""
        for key,btn in self._quick_potion_btns.items():
            btn.setVisible(self.config.get(f"{key}_on",True))
        # Recalcul de la taille : activer un bouton élargit (ou allonge) la barre au lieu d'écraser le reste.
        self._fit()

    def mousePressEvent(self,e):
        if e.button()==Qt.MouseButton.LeftButton: self._drag=e.globalPosition().toPoint()-self.frameGeometry().topLeft()
    def mouseMoveEvent(self,e):
        if self._drag and e.buttons()==Qt.MouseButton.LeftButton: self.move(e.globalPosition().toPoint()-self._drag); self._place_settings()
    def mouseReleaseEvent(self,e):
        if self._drag:
            self.config.set("mini_toolbar_x",self.x()); self.config.set("mini_toolbar_y",self.y()); self.config.save(); self._drag=None

# ── Scan Thread ───────────────────────────────────────────────────────────────
class ScanThread(QThread):
    done=pyqtSignal(list)
    def __init__(self,logic): super().__init__(); self.logic=logic
    def run(self): self.done.emit(self.logic.scan_slots())

# ── Main Window ───────────────────────────────────────────────────────────────
class _BackgroundWidget(QWidget):
    """Widget racine peignant le fond décoratif DofusTeam : une base statique
    mise en cache (vignette + étoiles, skin/bg_app_base.jpg) + 3 halos orange
    qui dérivent très lentement en direct — version allégée du fond animé du
    site (BackgroundFX.tsx). Repaint à ~7 fps seulement (le mouvement est lent,
    58-84s par boucle) et coupé quand la fenêtre est cachée, pour ne pas peser
    sur le CPU pendant que Dofus tourne en multi-compte à côté."""

    FLOWS = [
        dict(sx=-0.35, sy=0.22, ex=1.35, ey=0.60, speed=1/58000, r=0.40, alpha=0.055, elong=2.8),
        dict(sx=1.35, sy=0.72, ex=-0.25, ey=0.28, speed=1/72000, r=0.34, alpha=0.042, elong=2.5),
        dict(sx=0.05, sy=1.18, ex=0.88, ey=-0.08, speed=1/84000, r=0.30, alpha=0.038, elong=2.2),
    ]

    def __init__(self,parent=None):
        super().__init__(parent)
        p=SKIN_DIR/"bg_app_base.jpg"
        self._base=QPixmap(str(p)) if p.exists() else None
        self._scaled_base=None
        self._clock=QElapsedTimer(); self._clock.start()
        self._timer=QTimer(self); self._timer.setInterval(140); self._timer.timeout.connect(self.update)
        self._timer.start()

    def hideEvent(self,ev):
        self._timer.stop(); super().hideEvent(ev)

    def showEvent(self,ev):
        self._timer.start(); super().showEvent(ev)

    def resizeEvent(self,ev):
        self._scaled_base=None; super().resizeEvent(ev)

    def paintEvent(self,ev):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h=self.width(),self.height()
        if self._base and not self._base.isNull():
            if self._scaled_base is None or self._scaled_base.size()!=self.size():
                scaled=self._base.scaled(self.size(),Qt.AspectRatioMode.KeepAspectRatioByExpanding,Qt.TransformationMode.SmoothTransformation)
                x=(scaled.width()-w)//2; y=(scaled.height()-h)//2
                self._scaled_base=scaled.copy(x,y,w,h)
            painter.drawPixmap(0,0,self._scaled_base)
        else:
            painter.fillRect(self.rect(),QColor(BG))

        elapsed=self._clock.elapsed()
        for f in self.FLOWS:
            t=(elapsed*f["speed"])%1.0
            px=(f["sx"]+(f["ex"]-f["sx"])*t)*w
            py=(f["sy"]+(f["ey"]-f["sy"])*t)*h
            angle=math.degrees(math.atan2((f["ey"]-f["sy"])*h,(f["ex"]-f["sx"])*w))
            r=f["r"]*min(w,h)
            painter.save()
            painter.translate(px,py)
            painter.rotate(angle)
            painter.scale(f["elong"],1)
            outer=QRadialGradient(0,0,r)
            outer.setColorAt(0.0,QColor(255,138,30,int(f["alpha"]*255)))
            outer.setColorAt(0.42,QColor(255,138,30,int(f["alpha"]*0.28*255)))
            outer.setColorAt(1.0,QColor(255,138,30,0))
            painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(outer)
            painter.drawEllipse(QPointF(0,0),r,r)
            inner=QRadialGradient(0,0,r*0.28)
            inner.setColorAt(0.0,QColor(255,180,80,int(f["alpha"]*1.5*255)))
            inner.setColorAt(1.0,QColor(255,138,30,0))
            painter.setBrush(inner)
            painter.drawEllipse(QPointF(0,0),r*0.28,r*0.28)
            painter.restore()
        super().paintEvent(ev)


class HeaderSwitch(QPushButton):
    """Interrupteur de l'en-tête : libellé + curseur ; allumé = orange, éteint = gris."""
    def __init__(self,label,parent=None):
        super().__init__(parent)
        self._label=label; self._on=False
        self.setFixedSize(150,36); self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hover=False
    def setOn(self,on): self._on=bool(on); self.update()
    def enterEvent(self,e): self._hover=True; self.update(); super().enterEvent(e)
    def leaveEvent(self,e): self._hover=False; self.update(); super().leaveEvent(e)
    def paintEvent(self,_):
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r=QRectF(0.5,0.5,self.width()-1,self.height()-1)
        p.setPen(QPen(QColor(255,255,255,33 if self._hover else 18),1)); p.setBrush(QColor(BG3))
        p.drawRoundedRect(r,8,8)
        p.setPen(QColor(TEXT if self._on else MUT)); f=QFont("DM Sans",10); f.setBold(True); p.setFont(f)
        p.drawText(QRectF(14,0,80,self.height()),Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignLeft,self._label)
        # curseur
        tw,th=34,18; tx=self.width()-14-tw; ty=(self.height()-th)/2
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(ACC if self._on else BG4))
        p.drawRoundedRect(QRectF(tx,ty,tw,th),th/2,th/2)
        kx=tx+tw-th+2 if self._on else tx+2
        p.setBrush(QColor(BG if self._on else MUT)); p.drawEllipse(QRectF(kx,ty+2,th-4,th-4))
        p.end()

class MainWindow(QMainWindow):
    bar_toggle_sig=pyqtSignal()   # le raccourci clavier tourne dans le thread de la lib keyboard : on repasse par un signal

    def __init__(self):
        super().__init__()
        self.config=Config(); self.logic=DofusLogic(self.config)
        self.logic.app_hwnd=int(self.winId())  # pour sort_taskbar(return_focus=True)
        self.hk=HotkeyManager(self.config,self.logic)
        self.hk.bar_toggle=self.bar_toggle_sig.emit; self.bar_toggle_sig.connect(self._toggle_bar)
        self._hk=False; self._spam=False
        self.mini=MiniToolbar(self.config,self.logic,self._show_self,on_navigate=self._navigate)
        self.setWindowTitle(f"{APP_NAME}  {VERSION}")
        self.setMinimumWidth(700); self.setMinimumHeight(560)
        self.setStyleSheet(STYLE + SIDEBAR_STYLE)
        if (SKIN_DIR/"logo.png").exists(): self.setWindowIcon(QIcon(str(SKIN_DIR/"logo.png")))
        self._build_ui()
        # Char selector (rectangle)
        from char_selector import CharSelector
        self._char_selector = CharSelector()
        self._char_selector.char_selected.connect(self.logic.switch_to_name)

        if KEYBOARD_OK:
            def _guarded(fn):
                def _f():
                    if not _typing_in_app(): fn()
                return _f
            for cfg_key,default,fn in [("toggle_app_key","",self._toggle_vis),("calib_key","f4",self._open_calib)]:
                key=self.config.get(cfg_key,default)
                if key and self.config.get(f"{cfg_key}_on",True):
                    try: keyboard.add_hotkey(key,_guarded(fn))
                    except: pass
            # Char selector key (configurable)
            sel_key = self.config.get("selector_key","")
            if sel_key and self.config.get("selector_key_on",True):
                try: keyboard.add_hotkey(sel_key,_guarded(self._open_char_selector))
                except: pass
            # Raccourcis suivant/précédent/chef/etc. (HotkeyManager) — activés par
            # défaut au démarrage, comme les autres raccourcis ci-dessus. Avant, il
            # fallait cliquer manuellement sur "Raccourcis : désactivés" à chaque
            # lancement, sinon Tab/< ne faisaient rien silencieusement.
            self._toggle_hk()

    def _build_ui(self):
        from pages.mes_equipes import MesEquipesPage
        from pages.rosters import RostersPage
        from pages.presets import PresetsPage
        from pages.raccourcis import RaccourcisPage
        from pages.chasse_tresor import ChasseTresorPage
        from pages.zaap_menu import ZaapMenuPage
        from pages.automatisations_zaap import AutomatisationsZaapPage
        from pages.fenetres_scan import FenetresScanPage
        from pages.calibration import CalibrationPage
        from pages.donjons import DonjonsPage
        from pages.classes import ClassesPage

        root=_BackgroundWidget(); self.setCentralWidget(root)
        vl=QVBoxLayout(root); vl.setContentsMargins(12,10,12,0); vl.setSpacing(0)
        vl.addWidget(self._mk_header())

        # Corps : sidebar de navigation | pile de pages
        body=QWidget(); body.setStyleSheet("background:transparent;")
        bl=QHBoxLayout(body); bl.setContentsMargins(0,10,0,8); bl.setSpacing(12)

        self.sidebar=Sidebar(VERSION)
        self.sidebar.sig_navigate.connect(self._navigate)
        bl.addWidget(self.sidebar)

        self.stack=QStackedWidget(); self.stack.setStyleSheet("background:transparent;")
        self.page_mes_equipes=MesEquipesPage(self.config,self.logic)
        self.page_rosters=RostersPage(self.config,self.logic)
        self.page_presets=PresetsPage(self.config,self.logic)
        def _on_raccourcis_change():
            self.hk.reload()
            self.mini.refresh_quick_actions()
        self.page_raccourcis=RaccourcisPage(self.config,self.logic,on_change=_on_raccourcis_change)
        self.page_chasse_tresor=ChasseTresorPage(self.config,self.logic)
        self.page_zaap_menu=ZaapMenuPage(self.config,self.logic)
        self.page_automatisations_zaap=AutomatisationsZaapPage(self.config,self.logic)
        self.page_fenetres_scan=FenetresScanPage(self.config,self.logic)
        self.page_calibration=CalibrationPage(self.config,self.logic)
        self.page_donjons=DonjonsPage(self.config,self.logic)
        self.page_classes=ClassesPage(self.config,self.logic)

        self._bind_pnj_key()
        self.pages={
            "mes_equipes":self.page_mes_equipes,
            "rosters":self.page_rosters,
            "presets":self.page_presets,
            "raccourcis":self.page_raccourcis,
            "chasse_tresor":self.page_chasse_tresor,
            "zaap_menu":self.page_zaap_menu,
            "automatisations_zaap":self.page_automatisations_zaap,
            "fenetres_scan":self.page_fenetres_scan,
            "calibration":self.page_calibration,
            "donjons":self.page_donjons,
            "classes":self.page_classes,
        }
        for page in self.pages.values(): self.stack.addWidget(page)
        bl.addWidget(self.stack, 1)

        vl.addWidget(body, 1)
        vl.addWidget(self._mk_status_bar())

        # Inter-pages : rester découplées, MainWindow fait le lien via signaux
        self.page_presets.preset_applied.connect(self.page_mes_equipes.refresh)
        self.page_presets.preset_applied.connect(self._on_order_changed)
        self.page_mes_equipes.order_changed.connect(self._on_order_changed)
        self.page_rosters.roster_applied.connect(self._on_order_changed)
        self.page_fenetres_scan.accounts_changed.connect(self._on_accounts_changed)
        self.page_automatisations_zaap.open_calibration.connect(lambda: self._open_calib_mode("zaap"))
        self.page_calibration.open_calibration.connect(self._open_calib_mode)

        self._navigate("mes_equipes")
        self._update_tag=""; self._update_url=""; self._new_exe_path=None; self._update_notes=""; self._update_sha_url=""
        QTimer.singleShot(3000,self._check_update)
        # Vérification périodique (toutes les 10 min) : une version publiée pendant que l'appli tourne est annoncée sans redémarrage.
        self._update_busy=False; self._notified_tag=""
        self._update_timer=QTimer(self); self._update_timer.setInterval(10*60*1000); self._update_timer.timeout.connect(self._check_update)
        self._update_timer.start()
        # Scan automatique au lancement : sans ça, self.logic.all_accounts
        # est vide tant que l'utilisateur n'a pas cliqué "Scanner" une
        # première fois — appliquer un preset ou trier la barre Windows ne
        # faisait donc rien juste après un redémarrage (aucune fenêtre
        # connue), même si Dofus était déjà ouvert.
        QTimer.singleShot(600,self.page_mes_equipes._scan)

    # ── Auto-update ──────────────────────────────────────────────────────────
    def _check_update(self):
        if self._update_busy or self._new_exe_path: return      # téléchargement en cours / mise à jour déjà prête
        if getattr(self,"_checker",None) is not None and self._checker.isRunning(): return
        self._checker=UpdateCheckThread(VERSION)
        self._checker.done.connect(self._on_update_checked)
        self._checker.start()

    def _on_update_checked(self,tag,url,size):
        if not tag or self._update_busy or self._new_exe_path: return
        self._update_tag=tag; self._update_url=url
        self._update_notes=getattr(self._checker,"notes",""); self._update_sha_url=getattr(self._checker,"sha_url","")
        if can_self_update():
            self.version_btn.setText(f"{tag} disponible")
            self._paint_version_btn(GOLD)
            try: self.version_btn.clicked.disconnect()
            except Exception: pass
            self.version_btn.clicked.connect(self._start_update_download)
        else:
            self.version_btn.setText(f"{tag} disponible (git pull)")
            self._paint_version_btn(GOLD)
        if tag!=self._notified_tag:      # annoncée une seule fois par version, même si la vérification se répète
            self._notified_tag=tag; self._announce_update(tag)

    def _announce_update(self,tag):
        """Annonce discrète : pastille orange sur l'œuf de la barre flottante (reste affichée jusqu'à l'installation) et,
        si la fenêtre principale est ouverte, un bandeau de 15 s. Aucune notification système Windows."""
        self.mini.set_update(tag)
        if self.isVisible(): self._show_update_toast(tag)

    def _show_update_toast(self,tag):
        old=getattr(self,"_update_toast",None)
        if old is not None: old.deleteLater()
        t=QFrame(self.centralWidget()); t.setObjectName("UpdateToast")
        t.setStyleSheet(f"QFrame#UpdateToast{{background:{PANEL_GRAD};border:1px solid {ACC};border-radius:14px;}}QLabel{{background:transparent;}}")
        lay=QHBoxLayout(t); lay.setContentsMargins(16,10,10,10); lay.setSpacing(12)
        msg=QLabel(f"<b>{tag}</b> vient de sortir"); msg.setStyleSheet(f"color:{TEXT};font-size:13px;"); lay.addWidget(msg)
        go=QPushButton("Voir"); go.setProperty("role","primary"); go.setCursor(Qt.CursorShape.PointingHandCursor)
        go.clicked.connect(lambda:(t.hide(),self._start_update_download())); lay.addWidget(go)
        x=QPushButton("✕"); x.setFixedSize(26,26); x.setCursor(Qt.CursorShape.PointingHandCursor)
        x.setStyleSheet(f"background:transparent;color:{MUT};border:none;font-size:12px;padding:0;"); x.clicked.connect(t.hide); lay.addWidget(x)
        t.adjustSize(); self._update_toast=t; self._place_toast(); t.show(); t.raise_()
        QTimer.singleShot(15000,lambda:t.hide() if t is getattr(self,"_update_toast",None) else None)

    def _place_toast(self):
        t=getattr(self,"_update_toast",None)
        if t is not None:
            c=self.centralWidget(); t.move(max(8,c.width()-t.width()-24),max(8,c.height()-t.height()-46))

    def resizeEvent(self,e):
        super().resizeEvent(e); self._place_toast()

    def _start_update_download(self):
        if not self._update_url: return
        notes=(self._update_notes or "").strip()
        if notes and not ui_confirm(self,f"{self._update_tag} disponible",f"Quoi de neuf :\n\n{notes[:700]}",ok="Installer",cancel="Plus tard"):
            return
        try: self.version_btn.clicked.disconnect()
        except Exception: pass
        self._update_busy=True
        self.version_btn.setText("Téléchargement… 0%")
        self._paint_version_btn(BLUE)
        dest=APP_DIR/"DofusTeam_new.exe"
        self._downloader=UpdateDownloadThread(self._update_url,dest,getattr(self,"_update_sha_url",""))
        self._downloader.progress.connect(lambda p: self.version_btn.setText(f"Téléchargement… {p}%"))
        self._downloader.done.connect(self._on_update_downloaded)
        self._downloader.start()

    def _on_update_downloaded(self,ok,err):
        if not ok:
            # Avant : réaffichait "À jour" en vert sur échec — indiscernable
            # d'une vraie absence de mise à jour, donc un téléchargement qui
            # échoue en silence (antivirus/Accès contrôlé aux dossiers
            # Windows Defender bloquant l'écriture d'un .exe non signé sur le
            # Bureau, p.ex.) passait inaperçu : la popup de redémarrage
            # n'apparaissait jamais et rien n'expliquait pourquoi.
            self._update_busy=False
            self.version_btn.setText(f"Échec mise à jour — {err[:40]}" if err else "Échec de la mise à jour")
            self._paint_version_btn(RED)
            self.version_btn.clicked.connect(self._start_update_download)
            return
        self._new_exe_path=APP_DIR/"DofusTeam_new.exe"
        self.version_btn.setText(f"Redémarrer pour appliquer {self._update_tag}")
        self._paint_version_btn(ACC)
        self.version_btn.clicked.connect(self._apply_update)

    def _apply_update(self):
        if self._new_exe_path:
            ui_info(self, "Mise à jour prête",
                "DofusTeam va se fermer, installer la mise à jour puis se relancer tout seul.\n"
                "Si rien ne s'ouvre au bout de quelques secondes, relance-le depuis ton raccourci habituel.")
            apply_update_and_restart(self._new_exe_path)

    def _paint_version_btn(self,color):
        self.version_btn.setStyleSheet(f"background:rgba({self._to_rgb(color)},0.10);color:{color};border:none;border-radius:12px;padding:0 12px;")

    @staticmethod
    def _to_rgb(hexcolor):
        h=hexcolor.lstrip("#")
        return ",".join(str(int(h[i:i+2],16)) for i in (0,2,4))

    def _navigate(self,page_key):
        from sidebar import NON_PAGE_KEYS
        if page_key in NON_PAGE_KEYS:
            if page_key=="parametres": self._settings()
            elif page_key=="chasse_tresor": self._open_chasse_tresor()
            elif page_key=="pnj": self._open_pnj()
            return
        page=self.pages.get(page_key)
        if page is None: return
        if page is not self.stack.currentWidget():
            fade_in(self, self.stack, lambda: self.stack.setCurrentWidget(page))
        self.sidebar.set_active(page_key)

    def _open_pnj(self):
        """Overlay PNJ (fenêtre flottante). Créé à la demande ; le raccourci global bascule son affichage."""
        if not hasattr(self,"_pnj_overlay"):
            from pages.pnj_overlay import PnjOverlay
            self._pnj_overlay=PnjOverlay(self.config,self.logic)
            self._pnj_overlay.hotkey_changed.connect(self._bind_pnj_key)
            self._sync_pnj_data()
        self._pnj_overlay.show_overlay()

    def _sync_pnj_data(self):
        """Met à jour les données PNJ (version comparée au site) sans bloquer l'interface."""
        def _run():
            import pnj_data
            try:
                changed=pnj_data.refresh("pnj") | pnj_data.refresh("packs")
            except Exception: changed=False
            if changed and hasattr(self,"_pnj_overlay"):
                QTimer.singleShot(0,self._reload_pnj_data)
        threading.Thread(target=_run,daemon=True).start()

    def _reload_pnj_data(self):
        import pnj_data
        o=self._pnj_overlay
        o.data=pnj_data.load_pnj(); o.packs=pnj_data.load_packs(); o._build()

    def _bind_pnj_key(self,key=None):
        """(Ré)enregistre le raccourci global d'affichage de l'overlay PNJ (suppress=False obligatoire)."""
        if not KEYBOARD_OK: return
        if getattr(self,"_pnj_hk",None):
            try: keyboard.remove_hotkey(self._pnj_hk)
            except Exception: pass
            self._pnj_hk=None
        key=self.config.get("pnj_overlay_key","f7") if key is None else key
        if not key: return
        def _fire():
            if not hasattr(self,"_pnj_overlay"): QTimer.singleShot(0,self._open_pnj)
            else: self._pnj_overlay.toggle_requested.emit()
        try: self._pnj_hk=keyboard.add_hotkey(key,_fire,suppress=False)
        except Exception: self._pnj_hk=None

    def _open_chasse_tresor(self):
        # Popup toujours au-dessus plutôt qu'une page dans la nav — pour
        # garder la chasse au trésor visible en jouant, sans devoir
        # ramener toute la fenêtre principale de DofusTeam au premier plan.
        if not hasattr(self,"_chasse_dialog"):
            # parent=None (comme MiniToolbar/CalibOverlay) plutôt que self :
            # un QDialog parenté à la fenêtre principale devient une "owned
            # window" Win32, que Windows ne garde au-dessus que de son
            # propriétaire (la fenêtre DofusTeam) — pas au-dessus de Dofus.
            # Combiné à WindowStaysOnTopHint, ça produit aussi un rendu non
            # rafraîchi (fond noir) au premier affichage sur certaines
            # machines. Sans parent, c'est une fenêtre top-level indépendante
            # et réellement topmost, comme les deux autres popups "toujours
            # au-dessus" de l'appli.
            self._chasse_dialog=QDialog(None,Qt.WindowType.Window|Qt.WindowType.WindowStaysOnTopHint)
            self._chasse_dialog.setWindowTitle("Chasse au trésor")
            self._chasse_dialog.resize(640,540)
            self._chasse_dialog.setStyleSheet(STYLE)
            dlay=QVBoxLayout(self._chasse_dialog)
            dlay.setContentsMargins(0,0,0,0)
            dlay.addWidget(self.page_chasse_tresor)
            # page_chasse_tresor a aussi été ajoutée à self.stack (boucle
            # "for page in self.pages.values(): self.stack.addWidget(page)")
            # — un QStackedWidget cache tout widget qui n'est pas sa page
            # courante, et cet état caché survit au changement de parent vers
            # ce QDialog : sans ce setVisible(True) explicite, le contenu
            # restait invisible dans la popup (fond noir = le QDialog se
            # peint bien via STYLE, mais la page à l'intérieur ne se montre
            # jamais).
            self.page_chasse_tresor.setVisible(True)
        self.page_chasse_tresor._refresh_accounts()
        self._chasse_dialog.show()
        self._chasse_dialog.raise_()
        self._chasse_dialog.activateWindow()
        self._chasse_dialog.repaint()

    # ── Header ────────────────────────────────────────────────────────────────
    def _mk_header(self):
        w=QWidget(); w.setObjectName("Header"); w.setStyleSheet(f"QWidget#Header{{background:{PANEL_GRAD};border:1px solid {PANEL_BORDER};border-radius:18px;}}"); TopLine(w,24); w.setFixedHeight(64)
        lay=QHBoxLayout(w); lay.setContentsMargins(20,0,20,0); lay.setSpacing(12)

        # Logo — load_icon() recadre la marge transparente du PNG source, sinon
        # le logo ressort visiblement plus petit que les autres icônes une fois
        # mis à l'échelle (même souci que les icônes de la mini-toolbar).
        logo=QLabel()
        icon=load_icon("logo.png",40)
        if icon:
            logo.setPixmap(icon.pixmap(40,40))
        logo.setStyleSheet("background:transparent;")
        lay.addWidget(logo,0,Qt.AlignmentFlag.AlignVCenter)

        # Nom (même graphie que la barre du site : Space Mono)
        tl=QLabel(f"<span style='color:{TEXT};'>Dofus</span><span style='color:{ACC};'>Team</span>")
        tl.setFont(mono(15,True))
        tl.setStyleSheet("background:transparent;")
        lay.addWidget(tl,0,Qt.AlignmentFlag.AlignVCenter)

        sep=QFrame(); sep.setFixedSize(1,22); sep.setStyleSheet(f"background:{BORDER2};border:none;")
        lay.addWidget(sep,0,Qt.AlignmentFlag.AlignVCenter)

        # Version : pastille discrète, colorée selon l'état (à jour / mise à jour disponible / erreur)
        self.version_btn=QPushButton(f"{VERSION} · À jour")
        self.version_btn.setFont(mono(9))
        self.version_btn.setFixedHeight(24)
        self.version_btn.setCursor(Qt.CursorShape.ArrowCursor)
        self._paint_version_btn(GREEN)
        lay.addWidget(self.version_btn,0,Qt.AlignmentFlag.AlignVCenter)
        lay.addStretch()

        # Raccourcis : interrupteur (l'état se lit sur le curseur et la couleur)
        self.hk_btn=HeaderSwitch("Raccourcis")
        self.hk_btn.setToolTip("Active / désactive les raccourcis clavier (suivant, précédent, chef...)")
        self.hk_btn.clicked.connect(self._toggle_hk)
        lay.addWidget(self.hk_btn,0,Qt.AlignmentFlag.AlignVCenter)

        # Paramètres
        s=QPushButton(); s.setFixedSize(36,36); s.setToolTip("Paramètres"); s.setCursor(Qt.CursorShape.PointingHandCursor)
        ic=load_icon("icon_settings.png",18)
        if ic: s.setIcon(ic); s.setIconSize(QSize(18,18))
        s.setStyleSheet(f"QPushButton{{background:{BG3};border:1px solid {BORDER};border-radius:8px;padding:0;}}QPushButton:hover{{background:{BG4};border-color:{BORDER2};}}")
        s.clicked.connect(self._settings); lay.addWidget(s,0,Qt.AlignmentFlag.AlignVCenter)
        return w

    # ── Status Bar ────────────────────────────────────────────────────────────
    def _sb_sep(self):
        line=QFrame(); line.setFrameShape(QFrame.Shape.VLine)
        line.setStyleSheet("background:rgba(255,255,255,0.08);border:none;")
        line.setFixedWidth(1); line.setFixedHeight(14)
        return line

    def _mk_status_bar(self):
        w=QWidget(); w.setObjectName("StatusBar"); w.setStyleSheet(f"QWidget#StatusBar{{background:{BG};border-top:1px solid rgba(255,255,255,0.05);}}"); w.setFixedHeight(34)
        lay=QHBoxLayout(w); lay.setContentsMargins(20,0,14,0); lay.setSpacing(10)

        self._sb_dot=QLabel("●"); self._sb_dot.setStyleSheet(f"color:{MUT};font-size:8px;")
        lay.addWidget(self._sb_dot)
        self._sb_conn=QLabel("Dofus non détecté"); self._sb_conn.setFont(mono(9)); self._sb_conn.setStyleSheet(f"color:{MUT};")
        lay.addWidget(self._sb_conn)
        lay.addWidget(self._sb_sep())

        self._sb_wincount=QLabel("0 fenêtre(s) détectée(s)"); self._sb_wincount.setFont(mono(9)); self._sb_wincount.setStyleSheet(f"color:{MUT};")
        lay.addWidget(self._sb_wincount)
        lay.addWidget(self._sb_sep())

        self.scan_msg=QLabel("Prêt — Lance un scan pour détecter les personnages")
        self.scan_msg.setFont(mono(9)); self.scan_msg.setStyleSheet(f"color:{MUT};")
        lay.addWidget(self.scan_msg)

        lay.addStretch()

        self._sb_last_scan=QLabel("Aucun scan encore"); self._sb_last_scan.setFont(mono(9)); self._sb_last_scan.setStyleSheet(f"color:{MUT};")
        lay.addWidget(self._sb_last_scan)

        refresh=QPushButton("⟳"); refresh.setFixedSize(22,22); refresh.setToolTip("Relancer un scan des fenêtres")
        refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh.setStyleSheet(f"background:transparent;color:{MUT};border:none;font-size:13px;")
        refresh.clicked.connect(lambda: self.page_fenetres_scan._scan())
        lay.addWidget(refresh)
        lay.addWidget(self._sb_sep())

        self._sb_clock=QLabel(""); self._sb_clock.setFont(mono(9)); self._sb_clock.setStyleSheet(f"color:{MUT};")
        lay.addWidget(self._sb_clock)
        lay.addWidget(self._sb_sep())

        hide=QPushButton("Mini-toolbar  ↓"); hide.setStyleSheet(f"background:transparent;color:{MUT};border:none;font-size:11px;")
        hide.clicked.connect(self._hide_to_mini); lay.addWidget(hide)

        self._last_scan_ts=None
        self._sb_timer=QTimer(self); self._sb_timer.setInterval(1000); self._sb_timer.timeout.connect(self._tick_status_bar)
        self._sb_timer.start()
        self._tick_status_bar()
        return w

    def _tick_status_bar(self):
        self._sb_clock.setText(time.strftime("%H:%M"))
        accounts=self.logic.all_accounts or []
        live=len([a for a in accounts if a.get("hwnd")])
        connected=live>0
        self._sb_dot.setStyleSheet(f"color:{GREEN if connected else MUT};font-size:8px;")
        self._sb_conn.setText("Dofus connecté" if connected else "Dofus non détecté")
        self._sb_conn.setStyleSheet(f"color:{TEXT};font-weight:600;" if connected else f"color:{MUT};")
        self._sb_wincount.setText(f"{live} fenêtre(s) détectée(s)")
        if self._last_scan_ts is None:
            self._sb_last_scan.setText("Aucun scan encore")
        else:
            secs=int(time.time()-self._last_scan_ts)
            if secs<60: txt=f"il y a {secs}s"
            elif secs<3600: txt=f"il y a {secs//60} min"
            else: txt=f"il y a {secs//3600} h"
            self._sb_last_scan.setText(f"Dernier scan : {txt}")

    # ── Account management ────────────────────────────────────────────────────
    def _on_accounts_changed(self,accounts):
        """Branché sur FenetresScanPage.accounts_changed — tient la mini-toolbar
        et les autres pages à jour sans dépendance directe entre elles."""
        self.mini._rebuild_char_icons(accounts)
        self.page_mes_equipes.refresh()
        self.page_chasse_tresor._refresh_accounts()
        self._last_scan_ts=time.time()
        self._tick_status_bar()

    def _on_order_changed(self):
        """Branché sur preset_applied (page Presets) et order_changed (page Mes
        équipes) — l'application d'un preset trie déjà la barre des tâches
        Windows et l'ordre d'initiative via DofusLogic.apply_preset(), mais la
        bande d'avatars de la mini-toolbar n'était sinon reconstruite qu'après
        un scan : on la rafraîchit ici pour qu'elle suive le nouvel ordre."""
        self.mini._rebuild_char_icons(self.logic.get_cycle_list())

    # ── Actions ───────────────────────────────────────────────────────────────
    def _toggle_hk(self):
        self._hk=not self._hk
        if self._hk:
            self.hk.enable()
            self.hk_btn.setOn(True)
            if self.hk.last_errors:
                bad=", ".join(k for k,_ in self.hk.last_errors)
                self.scan_msg.setText(f"Raccourcis actifs mais touche(s) invalide(s) : {bad}")
                self.scan_msg.setStyleSheet(f"color:{GOLD}; font-weight:700;")
            else:
                self.scan_msg.setText("Raccourcis actifs — " + (self.config.get("next_key","?") or "?") + " = perso suivant")
                self.scan_msg.setStyleSheet(f"color:{MUT};")
        else:
            self.hk.disable()
            self.hk_btn.setOn(False)

    def _hide_to_mini(self): self.hide(); self.mini.show(); self.mini.raise_()
    def _toggle_bar(self):
        """Raccourci « Afficher la barre » : montre/cache la barre flottante sans toucher à la fenêtre principale."""
        if self.mini.isVisible(): self.mini.hide()
        else: self.mini.show(); self.mini.raise_()
    def _show_self(self): self.mini.hide(); self.show(); self.raise_(); self.activateWindow()
    def _toggle_vis(self):
        if self.isVisible(): self._hide_to_mini()
        else: self._show_self()

    def _open_char_selector(self):
        accounts = self.logic.get_cycle_list()
        if not accounts: return
        current = None
        lst = self.logic.get_cycle_list()
        if 0 <= self.logic._idx < len(lst): current = lst[self.logic._idx]["name"]
        sexes = self.config.get("sexes", {})
        for a in accounts: a["sexe"] = sexes.get(a["name"], "h")   # le sélecteur affiche le sexe défini dans l'ordre d'initiative
        self._char_selector.show_for(accounts, current)

    def _open_calib(self): self._open_calib_mode("zaap","")

    def _open_calib_mode(self, mode, target_name=""):
        from calibrator import CalibrationManager
        label = {"zaap":"Zaap","chat":"Chat","chat_multi":"Chat (3.7)","inventaire":"Inventaire"}.get(mode, mode)
        if target_name:
            label = f"{label} — {target_name}"
        if not self.logic.scan_slots():
            ui_warn(self,f"Calibration {label}","Aucune fenêtre Dofus détectée.\nOuvre Dofus et lance d'abord un scan des fenêtres."); return
        self._calib_mgr=CalibrationManager(self.config,self.logic,self,mode=mode,target_name=target_name or None)
        self._calib_mgr.status.connect(lambda m: self.scan_msg.setText(m[:60]))
        def _done():
            self.scan_msg.setText(f"{label} calibré")
            self.scan_msg.setStyleSheet(f"color:{GREEN}; font-weight:700;")
            QTimer.singleShot(1500, lambda: self.scan_msg.setStyleSheet(f"color:{MUT};"))
            self.page_fenetres_scan._refresh()
            self.page_calibration.refresh(just_calibrated=target_name)
        self._calib_mgr.finished.connect(_done)
        self._calib_mgr.start()

    def _settings(self):
        dlg=DtDialog(self,"Paramètres avancés","Raccourcis de cycle rapide et réglages fins.",icon="icon_settings.png",width=560)
        lay=dlg.body; lay.setSpacing(14)
        lay.addWidget(dlg.section("Raccourcis de cycle rapide"))
        sub=QLabel("Ctrl+F1 à Ctrl+F8 : bascule directement sur le personnage du slot correspondant.")
        sub.setWordWrap(True)
        sub.setStyleSheet(f"color:{MUT}; font-size:12px; background:transparent;")
        lay.addWidget(sub)

        binds=self.config.get("cycle_row_binds",[]); grid=QGridLayout()
        grid.setHorizontalSpacing(18); grid.setVerticalSpacing(14)
        inps=[]
        for i in range(8):
            cell=QWidget(); cl=QVBoxLayout(cell); cl.setContentsMargins(0,0,0,0); cl.setSpacing(4)
            lbl=QLabel(f"SLOT {i+1}")
            lbl.setStyleSheet(f"color:{MUT}; font-size:10.5px; font-weight:700; letter-spacing:1px; background:transparent;")
            cl.addWidget(lbl)
            inp=KeyCaptureEdit(binds[i] if i<len(binds) else "")
            inp.setFixedHeight(32)
            inp.setAlignment(Qt.AlignmentFlag.AlignCenter)
            inp.setPlaceholderText("—")
            inp.setStyleSheet(
                f"background:{BG3}; border:1px solid {BORDER}; border-radius:6px;"
                f"padding:4px 8px; font-size:13px; color:{ACC}; font-family:'Space Mono'; font-weight:700;"
            )
            cl.addWidget(inp)
            grid.addWidget(cell,i//4,i%4)
            inps.append(inp)
        lay.addLayout(grid)

        lay.addWidget(dlg.section("Autres réglages"))
        sr=QHBoxLayout(); sr.setSpacing(10)
        sr_lbl=QLabel("Intervalle du spam clic (secondes)")
        sr_lbl.setStyleSheet(f"color:{TEXT}; font-size:12px; background:transparent;")
        sr.addWidget(sr_lbl)
        si=QLineEdit(str(self.config.get("spam_click_interval",0.1))); si.setFixedWidth(70); si.setFixedHeight(30)
        sr.addWidget(si); sr.addStretch()
        lay.addLayout(sr)

        lay.addStretch()
        def _sv():
            self.config.set("cycle_row_binds",[i.text().strip() for i in inps])
            try: self.config.set("spam_click_interval",float(si.text()))
            except: pass
            self.config.save(); (self.hk.reload() if self._hk else None); dlg.close()
        dlg.add_button("Annuler","ghost",dlg.reject); dlg.add_button("Sauvegarder","primary",_sv); dlg.exec()

    def closeEvent(self,e): self._spam=False; self.hk.disable(); self.config.save(); e.accept()
    def keyPressEvent(self,e):
        pass  # No Escape handling - avoid accidental window switches

# ── Tray ──────────────────────────────────────────────────────────────────────
class AppTray(QSystemTrayIcon):
    def __init__(self,app,window):
        super().__init__(app); self.window=window
        pix=QPixmap(32,32); pix.fill(QColor(ACC))
        icon=load_icon("logo.png",32)
        if icon: pix=icon.pixmap(32,32)
        self.setIcon(QIcon(pix)); self.setToolTip(f"{APP_NAME} {VERSION}")
        menu=QMenu()
        menu.addAction("▸  Afficher").triggered.connect(window._show_self)
        menu.addAction("▪  Cacher").triggered.connect(window._hide_to_mini)
        menu.addSeparator(); menu.addAction("✕  Quitter").triggered.connect(QApplication.quit)
        self.setContextMenu(menu); self.activated.connect(lambda r: window._show_self() if r==QSystemTrayIcon.ActivationReason.DoubleClick else None)
        self.show()

# ── Entry ─────────────────────────────────────────────────────────────────────
def main():
    if sys.platform == "win32":
        # Sans AppUserModelID explicite, Windows regroupe le process sous une
        # icône générique dans la barre des tâches (le systray, lui, s'affiche
        # correctement car QSystemTrayIcon fixe son icône indépendamment).
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"DofusTeam.Organizer.{VERSION}")
        except Exception:
            pass
    tk_root=tk.Tk(); tk_root.withdraw()
    app=QApplication(sys.argv); app.setApplicationName(APP_NAME); app.setQuitOnLastWindowClosed(False)
    from theme import load_fonts; load_fonts()
    install_app_chrome(app)
    import single_instance
    if not single_instance.acquire():
        ui_warn(None,"DofusTeam est déjà ouvert",
                "Une autre fenêtre de DofusTeam tourne déjà.\n\n"
                "Cherche-la dans la barre des tâches ou dans la zone de notification (à côté de l'horloge). "
                "Deux instances en même temps doubleraient les raccourcis et écraseraient tes réglages.")
        sys.exit(0)
    if (SKIN_DIR/"logo.png").exists(): app.setWindowIcon(QIcon(str(SKIN_DIR/"logo.png")))
    window=MainWindow(); window.show(); tray=AppTray(app,window)

    from radial_menu import RadialMenuController
    radial=RadialMenuController(tk_root,window.config,window.logic,SKIN_DIR)
    radial.enable()

    def _tk():
        while True:
            try:
                radial.poll(); tk_root.update(); time.sleep(0.016)
            except: break
    threading.Thread(target=_tk,daemon=True).start(); sys.exit(app.exec())

if __name__=="__main__": main()
