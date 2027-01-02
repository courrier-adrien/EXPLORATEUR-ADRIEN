# -*- coding: utf-8 -*-
"""EXPLORATEUR ADRIEN — remplace AC Browser Plus (05/10/2026, demandé).

Étape 1 : 1 à 12 fenêtres rangées automatiquement SANS changer leur ordre,
navigation clavier, couper/copier/coller/supprimer/renommer, glisser =
toujours copier, boutons de disques automatiques, rafraîchissement
automatique, espaces de travail (barre du bas), thème blanc ou sombre.

Les copies/déplacements/suppressions passent par SHFileOperationW : c'est
Windows lui-même qui affiche la progression, la question « remplacer ? » et
envoie à la corbeille — même comportement que l'Explorateur."""

import os
import re
import sys
import json
import time
import ctypes
import shutil
import struct
import subprocess
import threading
import traceback
from collections import OrderedDict
from ctypes import wintypes

from PySide6.QtCore import (Qt, QAbstractTableModel, QModelIndex, QTimer, QUrl,
                            QMimeData, QFileSystemWatcher, QFileInfo, QThread,
                            Signal, QRect, QItemSelection, QItemSelectionModel,
                            QByteArray, QSize, QPoint, QPointF, QRectF, QProcess,
                            QObject, QEvent)
from PySide6.QtGui import (QColor, QFont, QPainter, QDrag, QKeySequence,
                           QShortcut, QBrush, QFontMetrics, QIcon, QAction,
                           QImage, QImageReader, QPixmap, QPen, QCursor)
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QFrame,
                               QVBoxLayout, QHBoxLayout, QTreeView, QLineEdit,
                               QLabel, QPushButton, QToolButton, QSplitter,
                               QAbstractItemView, QHeaderView, QMessageBox,
                               QStyledItemDelegate, QFileIconProvider, QMenu, QListView,
                               QDialog, QInputDialog, QListWidget, QListWidgetItem, QAbstractButton,
                               QLayout, QSizePolicy, QTabBar, QStyle)


def dossier_app():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


NOM_APPLI = "EXPLORATEUR ADRIEN"
VERSION = "1.3"          # à augmenter à chaque build (affichée dans À propos)


def dossier_donnees():
    """Réglages, espaces, favoris, index : à côté du script chez l'auteur ;
    %LOCALAPPDATA%\\EXPLORATEUR ADRIEN dans la version diffusée (31/12/2026),
    pour que remplacer le dossier du programme ne perde rien."""
    if getattr(sys, 'frozen', False):
        d = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), NOM_APPLI)
        os.makedirs(d, exist_ok=True)
        return d
    return dossier_app()


def dossier_ressources():
    """Icônes : embarquées dans la version diffusée, sinon à côté du script."""
    return getattr(sys, "_MEIPASS", dossier_app()) if getattr(sys, 'frozen', False) else dossier_app()


# recherche.py est à côté de ce script (lancé par l'exe via runpy : son
# dossier n'est pas forcément dans sys.path).
if dossier_app() not in sys.path:
    sys.path.insert(0, dossier_app())
import recherche
import contenu
import sauvegarde
import proprietes
from glisser import glisser_windows

DOSSIER_ESPACES = os.path.join(dossier_donnees(), "ESPACES")
FICHIER_SESSION = os.path.join(dossier_donnees(), "session.json")
FICHIER_ERREURS = os.path.join(dossier_donnees(), "erreurs.log")
MAX_FENETRES = 12

# Couleurs reprises de PHOTOS : rouge des boutons, or du bouton RELIEF.
ROUGE = "#A52A2A"
ROUGE_FONCE = "#6b1a1a"
OR = "#DAA520"
OR_FONCE = "#8B6914"
# Fichier/dossier sélectionné : le blé clair du mail sélectionné dans COURRIER, texte noir.
SELECTION = "#F5DEB3"

THEMES = {
    "blanc": {
        "fond_appli": "#d6d3ce", "fond_liste": "#ffffff", "fond_ligne": "#ececec", "texte": "#000000",
        "entete_fond": "#ece9e4", "entete_texte": "#000000",
        "statut_fond": "#ece9e4", "statut_texte": "#000000",
        "sel_inactive": "#d9c7c7", "cache": "#8a8a8a",
        "saisie_fond": "#ffffff", "saisie_texte": "#000000",
    },
    "sombre": {
        "fond_appli": "#2a2a2a", "fond_liste": "#000000", "fond_ligne": "#2a2a2a", "texte": "#ffffff",
        "entete_fond": "#3a3a3a", "entete_texte": "#dddddd",
        "statut_fond": "#2a2a2a", "statut_texte": "#cccccc",
        "sel_inactive": "#4d3a3a", "cache": "#808080",
        "saisie_fond": "#4a4a4a", "saisie_texte": "#ffffff",
    },
}

STYLE_BOUTON = f"""
    QPushButton, QToolButton {{
        background-color: {ROUGE}; color: white; border: none;
        border-bottom: 3px solid {ROUGE_FONCE}; border-right: 2px solid {ROUGE_FONCE};
        padding: 3px 9px; font-family: Verdana; font-size: 11px; font-weight: bold;
    }}
    QPushButton:pressed, QToolButton:pressed {{
        border-bottom: 1px solid {ROUGE_FONCE}; border-right: 1px solid {ROUGE_FONCE};
    }}
"""
STYLE_BOUTON_OR = f"""
    QPushButton {{
        background-color: {OR}; color: black; border: none;
        border-bottom: 3px solid {OR_FONCE}; border-right: 2px solid {OR_FONCE};
        padding: 3px 9px; font-family: Verdana; font-size: 11px; font-weight: bold;
    }}
    QPushButton:pressed {{ border-bottom: 1px solid {OR_FONCE}; border-right: 1px solid {OR_FONCE}; }}
"""
# Menus contextuels au design ADRIEN, ceux de COURRIER (27/10/2026, demandé) :
# fond anthracite, texte blanc, ligne survolée rouge. Posé sur chaque menu par
# FiltreMenus, y compris les menus standard de Qt (clic droit dans la barre du
# chemin, le renommage F2, RECHERCHE...).
STYLE_MENU = f"""
    QMenu {{
        background-color: #2a2a2a; color: white; border: 1px solid #5a5a5a;
        font-family: Verdana; font-size: 11px;
    }}
    QMenu::item {{ padding: 6px 20px; background-color: transparent; color: white; }}
    QMenu::item:selected {{ background-color: {ROUGE}; color: white; }}
    QMenu::item:disabled {{ color: #777777; }}
    QMenu::item:checked {{ color: #ffcc00; }}
    QMenu::separator {{ height: 1px; background: #5a5a5a; margin: 4px 8px; }}
"""


# Menu standard des champs de saisie en français (28/10/2026, demandé, comme
# dans COURRIER) : Qt ne charge pas de traduction, ses libellés restent en
# anglais. Clé = libellé sans « & » ni raccourci, en minuscules.
TEXTES_MENU_SAISIE = {
    "undo": "Annuler", "redo": "Rétablir", "cut": "Couper", "copy": "Copier",
    "paste": "Coller", "delete": "Supprimer", "select all": "Tout sélectionner",
    "copy link location": "Copier l'adresse du lien",
    "step up": "Augmenter", "step down": "Diminuer",
}


class FiltreMenus(QObject):
    """Style appliqué sur l'instance de chaque QMenu plutôt qu'en style global :
    un menu hérite de la feuille de style de son parent (barre du chemin,
    listes...), qui l'emporterait sur celle de l'application. Les libellés
    anglais des menus standard de Qt sont traduits au passage, raccourci
    clavier conservé (« Copier\tCtrl+C »)."""
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Polish and isinstance(obj, QMenu) and obj.styleSheet() != STYLE_MENU:
            obj.setStyleSheet(STYLE_MENU)
            for action in obj.actions():
                libelle, tab, raccourci = action.text().partition("\t")
                traduit = TEXTES_MENU_SAISIE.get(libelle.replace("&", "").strip().lower())
                if traduit:
                    action.setText(traduit + tab + raccourci)
        return False

EXT_ARCHIVES = {"zip", "rar", "7z"}
EXT_IMAGES = {"jpg", "jpeg", "png", "gif", "bmp", "tif", "tiff", "webp", "ico"}
TAILLE_VIGNETTE = 140
ICONE_DOSSIER_VIGNETTE = None     # chargée par charger_icone_dossier() depuis ICONES\dossier.ico


def icone_sans_teinte(pixmap):
    """QIcon dont l'image reste identique quand l'élément est sélectionné
    (sinon Qt la colore en bleu ; le fond blé suffit à montrer la sélection)."""
    icone = QIcon()
    for mode in (QIcon.Normal, QIcon.Selected, QIcon.Active):
        icone.addPixmap(pixmap, mode)
    return icone


def charger_icone_dossier():
    """À appeler une fois QApplication créée (une QIcon ne peut pas l'être avant)."""
    global ICONE_DOSSIER_VIGNETTE
    chemin = os.path.join(dossier_ressources(), "ICONES", "dossier.ico")
    if os.path.exists(chemin):
        ICONE_DOSSIER_VIGNETTE = icone_sans_teinte(
            QIcon(chemin).pixmap(TAILLE_VIGNETTE, TAILLE_VIGNETTE))


# Icônes de nos logiciels pour les types de fichiers (25/10/2026, demandé :
# mêmes icônes que PHOTOS et COURRIER) : ICONES\types\<nom>.ico, générés par
# C:\PHOTOS\icone\_installer_icones.py. Les autres types gardent l'icône de
# Windows. Chaque .ico contient toutes les tailles, les petites (liste, 16 px)
# étant cadrées pour remplir la case.
TYPES_ICONES = {
    "pdf": "pdf",
    "doc": "word", "docx": "word", "odt": "word", "rtf": "word",
    "xls": "excel", "xlsx": "excel", "ods": "excel", "csv": "excel",
    "ppt": "ppt", "pptx": "ppt", "odp": "ppt",
    "zip": "zip", "rar": "zip", "7z": "zip", "tar": "zip", "gz": "zip",
    "mp4": "video", "m4v": "video", "mov": "video", "avi": "video", "mkv": "video",
    "wmv": "video", "webm": "video", "mpg": "video", "mpeg": "video", "3gp": "video",
    "flv": "video",
    "mp3": "audio", "wav": "audio", "flac": "audio", "ogg": "audio", "m4a": "audio",
    "wma": "audio", "aac": "audio",
    "txt": "txt", "log": "txt",
    "py": "py", "pyw": "py",
    **{ext: "img" for ext in EXT_IMAGES if ext != "ico"},
    "<dossier>": "dossier",
}
_icones_types = {}


def icone_type(ext):
    """QIcon de ICONES\\types pour cette extension, sans teinte à la
    sélection, ou None (pas de .ico pour ce type : icône de Windows)."""
    nom = TYPES_ICONES.get(ext)
    if nom is None:
        return None
    if nom not in _icones_types:
        chemin = os.path.join(dossier_ressources(), "ICONES", "types", nom + ".ico")
        icone = None
        if os.path.exists(chemin):
            source = QIcon(chemin)
            icone = QIcon()
            for taille in source.availableSizes():
                for mode in (QIcon.Normal, QIcon.Selected, QIcon.Active):
                    icone.addPixmap(source.pixmap(taille), mode)
        _icones_types[nom] = icone
    return _icones_types[nom]


class IconesArbre(QFileIconProvider):
    """Arbre des dossiers : notre icône de dossier, celle de Windows pour
    les lecteurs (C:, D:…). L'icône est préparée ici, dans le fil principal :
    QFileSystemModel appelle icon() depuis son fil de lecture du disque, où
    l'on ne doit pas créer de QPixmap."""
    def __init__(self):
        super().__init__()
        self._dossier = icone_type("<dossier>")

    def icon(self, quoi):
        if (self._dossier is not None and isinstance(quoi, QFileInfo)
                and quoi.isDir() and not quoi.isRoot()):
            return self._dossier
        return super().icon(quoi)

FORMAT_EFFET = 'application/x-qt-windows-mime;value="Preferred DropEffect"'
MIME_FENETRE = "application/x-explorateur-fenetre"


# ---------------------------------------------------------------------------
# Windows : opérations sur fichiers, disques
# ---------------------------------------------------------------------------

kernel32 = ctypes.windll.kernel32
shell32 = ctypes.windll.shell32
ole32 = ctypes.windll.ole32

# Pas de boîte « Aucun disque » quand un lecteur vide est interrogé.
kernel32.SetErrorMode(0x0001 | 0x8000)

FO_MOVE, FO_COPY, FO_DELETE = 1, 2, 3
FOF_RENAMEONCOLLISION = 0x0008
FOF_ALLOWUNDO = 0x0040
FOF_NOCONFIRMMKDIR = 0x0200
FOF_WANTNUKEWARNING = 0x4000


class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT),
                ("pFrom", ctypes.c_void_p), ("pTo", ctypes.c_void_p),
                ("fFlags", wintypes.WORD), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


def _double_nul(chemins):
    s = "\0".join(chemins) + "\0\0"
    return ctypes.create_unicode_buffer(s, len(s))


class OperationShell(QThread):
    """Lance SHFileOperationW dans un thread : la fenêtre de progression de
    Windows s'affiche et EXPLORATEUR reste utilisable pendant la copie."""
    terminee = Signal(object)

    def __init__(self, op, sources, destination, drapeaux, hwnd):
        super().__init__()
        self.op, self.sources, self.destination = op, sources, destination
        self.drapeaux, self.hwnd = drapeaux, hwnd
        self.reussie = False

    def run(self):
        ole32.CoInitializeEx(None, 2)
        try:
            src = _double_nul(self.sources)
            dst = _double_nul([self.destination]) if self.destination else None
            s = SHFILEOPSTRUCTW()
            s.hwnd = self.hwnd
            s.wFunc = self.op
            s.pFrom = ctypes.cast(src, ctypes.c_void_p)
            s.pTo = ctypes.cast(dst, ctypes.c_void_p) if dst is not None else None
            s.fFlags = self.drapeaux
            code = shell32.SHFileOperationW(ctypes.byref(s))
            self.reussie = code == 0 and not s.fAnyOperationsAborted
        finally:
            ole32.CoUninitialize()
        self.terminee.emit(self)


def lecteurs_presents():
    masque = kernel32.GetLogicalDrives()
    return [chr(65 + i) for i in range(26) if masque & (1 << i)]


def nom_volume(lettre):
    if kernel32.GetDriveTypeW(f"{lettre}:\\") not in (2, 3):  # amovible, fixe
        return ""
    buf = ctypes.create_unicode_buffer(261)
    if kernel32.GetVolumeInformationW(f"{lettre}:\\", buf, 261, None, None, None, None, 0):
        return buf.value
    return ""


def dossier_bureau():
    """Vrai dossier du Bureau (suit une redirection OneDrive ou réseau)."""
    buf = ctypes.create_unicode_buffer(261)
    if shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0:  # CSIDL_DESKTOPDIRECTORY
        return buf.value
    return os.path.join(os.path.expanduser("~"), "Desktop")


def creer_raccourcis(cibles, dossier):
    """Crée dans « dossier » un raccourci .lnk vers chaque cible (« nom -
    Raccourci.lnk », « (2) »… si pris). Renvoie les noms créés ; OSError si
    Windows refuse."""
    liens = []
    for cible in cibles:
        base = (os.path.basename(cible.rstrip("\\")) or cible[0] + " (lecteur)") + " - Raccourci"
        nom, n = base + ".lnk", 2
        while os.path.exists(os.path.join(dossier, nom)) or nom in liens:
            nom, n = f"{base} ({n}).lnk", n + 1
        liens.append(nom)
    # Chemins passés par l'environnement : aucun souci de guillemets ou d'apostrophes.
    script = ("$w = New-Object -ComObject WScript.Shell; $c = $env:EXPL_CIBLES -split '\\|'; "
              "$l = $env:EXPL_LIENS -split '\\|'; for ($i = 0; $i -lt $c.Count; $i++) { "
              "$r = $w.CreateShortcut($l[$i]); $r.TargetPath = $c[$i]; "
              "$r.WorkingDirectory = Split-Path -Parent $c[$i]; $r.Save() }")
    env = dict(os.environ, EXPL_CIBLES="|".join(cibles),
               EXPL_LIENS="|".join(os.path.join(dossier, n) for n in liens))
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                           env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=30,
                           stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as err:
        raise OSError(str(err))
    manquants = [n for n in liens if not os.path.exists(os.path.join(dossier, n))]
    if r.returncode != 0 or manquants:
        raise OSError((r.stderr or "").strip()[:300] or "raccourci non créé : " + ", ".join(manquants))
    return liens


_icones_lecteurs = {}


def icone_lecteur(lettre):
    if lettre not in _icones_lecteurs:
        _icones_lecteurs[lettre] = QFileIconProvider().icon(QFileInfo(f"{lettre}:\\"))
    return _icones_lecteurs[lettre]


# ---------------------------------------------------------------------------
# Utilitaires
# ---------------------------------------------------------------------------

def taille_lisible(n):
    if n < 1024:
        return f"{n} o"
    for unite in ("Ko", "Mo", "Go", "To"):
        n /= 1024
        if n < 1024 or unite == "To":
            return f"{n:.2f} {unite}".replace(".", ",")


def cle_naturelle(texte):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", texte.lower())]


# Vue virtuelle des lecteurs (C:, D:…), atteinte en remontant depuis la
# racine d'un lecteur (11/11/2026).
POSTE = "Poste de travail"


def nom_lecteur_poste(lettre):
    vol = nom_volume(lettre)
    return f"{lettre}:  {vol}" if vol else f"{lettre}:"


def parent_de(chemin):
    if chemin == POSTE:
        return None
    p = os.path.dirname(chemin.rstrip("\\"))
    if not p or p == chemin or p == chemin.rstrip("\\"):
        # Racine d'un lecteur : au-dessus, le poste de travail.
        return POSTE if len(chemin) <= 3 and chemin[1:2] == ":" else None
    if len(p) == 2 and p[1] == ":":
        p += "\\"
    return p


def normaliser(chemin):
    chemin = os.path.normpath(chemin)
    if len(chemin) == 2 and chemin[1] == ":":
        chemin += "\\"
    return chemin


def infos_disque(chemin):
    try:
        u = shutil.disk_usage(chemin)
        racine = os.path.splitdrive(chemin)[0] + "\\"
        return (f"{racine} {taille_lisible(u.free)} libres (sur {taille_lisible(u.total)}, "
                f"{taille_lisible(u.used)} utilisés)")
    except OSError:
        return ""


# Les boîtes de dialogue sont rattachées à la FENÊTRE principale, jamais à un
# panneau : sinon elles héritent du fond noir du bandeau avec un texte noir
# (illisible).
def message(parent, titre, texte, icone=QMessageBox.Warning):
    QMessageBox(icone, titre, texte, QMessageBox.Ok, parent.window()).exec()


STYLE_SAISIE = ("QWidget { background-color: #2a2a2a; color: white; font-family: Verdana; font-size: 11px; }"
                " QLineEdit { background-color: #4a4a4a; color: white; border: 1px solid #666; padding: 4px; }"
                " QPushButton { min-width: 70px; }")


def demander_texte(parent, titre, libelle, texte="", masque=False):
    """Boîte de saisie sombre et lisible, comme celles de PHOTOS.
    masque=True : saisie cachée (mot de passe)."""
    d = QInputDialog(parent.window())
    d.setWindowTitle(titre)
    d.setLabelText(libelle)
    if masque:
        d.setTextEchoMode(QLineEdit.Password)
    d.setTextValue(texte)
    d.setOkButtonText("OK")
    d.setCancelButtonText("Annuler")
    d.setStyleSheet(STYLE_SAISIE + STYLE_BOUTON)
    d.resize(380, d.sizeHint().height())
    ok = d.exec()
    return d.textValue(), bool(ok)


def demander_choix(parent, titre, libelle, choix):
    """Liste déroulante dans le même style que demander_texte."""
    d = QInputDialog(parent.window())
    d.setWindowTitle(titre)
    d.setLabelText(libelle)
    d.setComboBoxItems(choix)
    d.setComboBoxEditable(False)
    d.setOkButtonText("OK")
    d.setCancelButtonText("Annuler")
    d.setStyleSheet(STYLE_SAISIE + STYLE_BOUTON)
    d.resize(420, d.sizeHint().height())
    ok = d.exec()
    return d.textValue(), bool(ok)


# ---------------------------------------------------------------------------
# Effacement définitif (contenu écrasé, nom effacé, pas de Corbeille)
# ---------------------------------------------------------------------------

def fichiers_de(chemin):
    if os.path.isdir(chemin):
        for racine, _dossiers, fichiers in os.walk(chemin):
            for f in fichiers:
                yield os.path.join(racine, f)
    else:
        yield chemin


def fichier_verrouille(chemin):
    """Vrai si le fichier est encore ouvert ailleurs (Word le verrouille)."""
    try:
        with open(chemin, "r+b"):
            return False
    except PermissionError:
        try:
            os.chmod(chemin, 0o666)        # simple lecture seule : pas un verrou
            with open(chemin, "r+b"):
                return False
        except OSError:
            return True
    except OSError:
        return True


def effacer_fichier(chemin):
    """Écrase tout le contenu par des octets aléatoires, renomme le fichier
    (son nom ne reste pas sur le disque), puis le supprime."""
    os.chmod(chemin, 0o666)
    taille = os.path.getsize(chemin)
    bloc = os.urandom(1 << 20)
    with open(chemin, "r+b", buffering=0) as f:
        reste = taille
        while reste > 0:
            n = min(reste, len(bloc))
            f.write(bloc[:n])
            reste -= n
        os.fsync(f.fileno())
    anonyme = os.path.join(os.path.dirname(chemin), os.urandom(8).hex())
    os.replace(chemin, anonyme)
    os.remove(anonyme)


def effacer_definitivement(chemin):
    if os.path.isdir(chemin):
        for racine, dossiers, fichiers in os.walk(chemin, topdown=False):
            for f in fichiers:
                effacer_fichier(os.path.join(racine, f))
            for d in dossiers:
                os.rmdir(os.path.join(racine, d))
        os.rmdir(chemin)
    else:
        effacer_fichier(chemin)


# ---------------------------------------------------------------------------
# Modèle de la liste de fichiers
# ---------------------------------------------------------------------------

class DispositionFluide(QLayout):
    """Range les widgets de gauche à droite et passe à la ligne quand la place
    manque (barre des espaces de travail : jamais de débordement sur un petit écran)."""

    def __init__(self, parent=None, espace=4):
        super().__init__(parent)
        self.elements = []
        self.espace = espace

    def addItem(self, element):
        self.elements.append(element)

    def count(self):
        return len(self.elements)

    def itemAt(self, i):
        return self.elements[i] if 0 <= i < len(self.elements) else None

    def takeAt(self, i):
        return self.elements.pop(i) if 0 <= i < len(self.elements) else None

    def expandingDirections(self):
        return Qt.Orientations(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, largeur):
        return self._ranger(QRect(0, 0, largeur, 0), simuler=True)

    def setGeometry(self, zone):
        super().setGeometry(zone)
        self._ranger(zone, simuler=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        taille = QSize()
        for e in self.elements:
            taille = taille.expandedTo(e.minimumSize())
        m = self.contentsMargins()
        return taille + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _ranger(self, zone, simuler):
        m = self.contentsMargins()
        x, y = zone.x() + m.left(), zone.y() + m.top()
        droite = zone.right() - m.right()
        hauteur_ligne = 0
        for e in self.elements:
            t = e.sizeHint()
            if x + t.width() > droite + 1 and hauteur_ligne > 0:
                x = zone.x() + m.left()
                y += hauteur_ligne + self.espace
                hauteur_ligne = 0
            if not simuler:
                e.setGeometry(QRect(QPoint(x, y), t))
            x += t.width() + self.espace
            hauteur_ligne = max(hauteur_ligne, t.height())
        return y + hauteur_ligne - zone.y() + m.bottom()


class Entree:
    __slots__ = ("nom", "chemin", "dossier", "ext", "taille", "mtime", "attrs", "cache", "parent", "lecteur")

    def __init__(self, nom, chemin, dossier, taille=0, mtime=0.0, attributs=0, parent=False, lecteur=False):
        self.nom, self.chemin, self.dossier, self.parent = nom, chemin, dossier, parent
        self.lecteur = lecteur
        self.ext = "" if dossier else os.path.splitext(nom)[1][1:].lower()
        self.taille, self.mtime = taille, mtime
        self.cache = bool(attributs & 2)
        self.attrs = ("r" if attributs & 1 else "-") + ("a" if attributs & 0x20 else "-") \
            + ("h" if attributs & 2 else "-") + ("s" if attributs & 4 else "-")


COLONNES = ("Nom", "Ext", "Taille", "Date")


class ModeleFichiers(QAbstractTableModel):
    def __init__(self, panneau):
        super().__init__()
        self.panneau = panneau
        self.entrees = []
        self.colonne_tri, self.ordre_tri = 0, Qt.AscendingOrder
        self.icones = QFileIconProvider()
        self.cache_icones = {}
        self.police_dossier = QFont("Verdana", 8)
        self.police_dossier.setBold(True)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.entrees)

    def columnCount(self, parent=QModelIndex()):
        return len(COLONNES)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return COLONNES[section]
        return None

    def icone(self, e):
        if e.parent:
            return None
        if e.lecteur:
            return icone_lecteur(e.chemin[0])
        if e.dossier:
            # En vignettes : le dossier de ICONES\dossier.ico (grand, net),
            # s'il existe ; en liste, la petite icône de Windows.
            if self.panneau.mode_vignettes and ICONE_DOSSIER_VIGNETTE is not None:
                return ICONE_DOSSIER_VIGNETTE
            cle = "<dossier>"
            if cle not in self.cache_icones:
                self.cache_icones[cle] = (icone_type("<dossier>")
                                          or self.icones.icon(QFileIconProvider.Folder))
            return self.cache_icones[cle]
        cle = e.chemin if e.ext in ("exe", "lnk", "ico", "url", "cur", "scr") else e.ext
        if cle not in self.cache_icones:
            nouvelle = icone_type(e.ext)
            if nouvelle is not None:
                self.cache_icones[cle] = nouvelle
                return nouvelle
            self.cache_icones[cle] = self.icones.icon(QFileInfo(e.chemin))
        return self.cache_icones[cle]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        e, col = self.entrees[index.row()], index.column()
        if role in (Qt.DisplayRole, Qt.EditRole):
            if col == 0:
                return e.nom
            if e.parent:
                return ""
            if col == 1:
                return e.ext
            if col == 2:
                if not e.dossier:
                    return taille_lisible(e.taille)
                pr = self.panneau.principale
                t = pr.tailles.get(e.chemin.lower())
                if t is not None:
                    return taille_lisible(t[0])
                return "…" if e.chemin.lower() in pr.en_calcul else ""
            if col == 3:
                return time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(e.mtime)) if e.mtime else ""
        elif role == Qt.DecorationRole and col == 0:
            if self.panneau.mode_vignettes and not e.dossier and e.ext in EXT_IMAGES:
                vignette = self.panneau.principale.vignettes.icone(e)
                if vignette is not None:
                    return vignette
            return self.icone(e)
        elif role == Qt.FontRole and e.dossier and not e.parent:
            return self.police_dossier
        elif role == Qt.ForegroundRole:
            if e.parent or e.cache:
                return QBrush(QColor(THEMES[self.panneau.principale.theme]["cache"]))
        elif role == Qt.TextAlignmentRole and col == 2:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        elif role == Qt.UserRole:
            return e
        return None

    def flags(self, index):
        if not index.isValid():
            return Qt.ItemIsDropEnabled
        f = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        e = self.entrees[index.row()]
        if not e.parent and not e.lecteur:
            f |= Qt.ItemIsDragEnabled
            if index.column() == 0:
                f |= Qt.ItemIsEditable
        return f

    def setData(self, index, valeur, role=Qt.EditRole):
        if role != Qt.EditRole or index.column() != 0:
            return False
        e = self.entrees[index.row()]
        nouveau = str(valeur).strip()
        if not nouveau or nouveau == e.nom or e.parent:
            return False
        if re.search(r'[\\/:*?"<>|]', nouveau):
            message(self.panneau, "Renommer", 'Un nom ne peut pas contenir \\ / : * ? " < > |')
            return False
        cible = os.path.join(os.path.dirname(e.chemin), nouveau)
        try:
            if os.path.exists(cible) and nouveau.lower() != e.nom.lower():
                raise OSError(f"« {nouveau} » existe déjà.")
            os.rename(e.chemin, cible)
        except OSError as err:
            message(self.panneau, "Renommer", f"Impossible de renommer « {e.nom} » :\n{err}")
            return False
        e.nom, e.chemin = nouveau, cible
        if not e.dossier:
            e.ext = os.path.splitext(nouveau)[1][1:].lower()
        self.dataChanged.emit(self.index(index.row(), 0), self.index(index.row(), len(COLONNES) - 1))
        return True

    def _trier(self, entrees):
        col = self.colonne_tri
        cles = {
            0: lambda e: cle_naturelle(e.nom),
            1: lambda e: (e.ext, cle_naturelle(e.nom)),
            2: lambda e: (e.taille, cle_naturelle(e.nom)),
            3: lambda e: e.mtime,
        }
        inverse = self.ordre_tri == Qt.DescendingOrder
        parent = [e for e in entrees if e.parent]
        tailles = self.panneau.principale.tailles
        cle_dossier = {1: cles[0],
                       2: lambda e: (tailles.get(e.chemin.lower(), (-1,))[0], cle_naturelle(e.nom))}
        dossiers = sorted((e for e in entrees if e.dossier and not e.parent),
                          key=cle_dossier.get(col, cles[col]), reverse=inverse)
        fichiers = sorted((e for e in entrees if not e.dossier), key=cles[col], reverse=inverse)
        return parent + dossiers + fichiers

    def sort(self, colonne, ordre=Qt.AscendingOrder):
        self.colonne_tri, self.ordre_tri = colonne, ordre
        self.layoutAboutToBeChanged.emit()
        avant = self.entrees
        self.entrees = self._trier(avant)
        nouvelle_ligne = {id(e): i for i, e in enumerate(self.entrees)}
        vieux_index = self.persistentIndexList()
        self.changePersistentIndexList(
            vieux_index, [self.index(nouvelle_ligne[id(avant[i.row()])], i.column()) for i in vieux_index])
        self.layoutChanged.emit()

    def remplacer(self, entrees):
        self.beginResetModel()
        self.entrees = self._trier(entrees)
        self.endResetModel()

    def ligne_de(self, nom):
        for i, e in enumerate(self.entrees):
            if e.nom == nom and not e.parent:
                return i
        return -1


# ---------------------------------------------------------------------------
# Vue (liste) d'une fenêtre
# ---------------------------------------------------------------------------

class DelegueNom(QStyledItemDelegate):
    """F2 : sélectionne le nom SANS l'extension, comme l'Explorateur."""

    def setEditorData(self, editeur, index):
        super().setEditorData(editeur, index)
        e = index.data(Qt.UserRole)
        if e is not None and not e.dossier:
            pos = editeur.text().rfind(".")
            if pos > 0:
                QTimer.singleShot(0, lambda: editeur.setSelection(0, pos))


class ComportementVue:
    """Clavier, double-clic et glisser-déposer communs à la liste et aux
    vignettes (les deux vues d'une fenêtre partagent modèle et sélection)."""

    def _init_commun(self, panneau):
        self.panneau = panneau
        self.ligne_drop = -1
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditKeyPressed)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setFont(QFont("Verdana", 8))
        self.setItemDelegateForColumn(0, DelegueNom(self))

    # --- clavier -----------------------------------------------------------
    def event(self, ev):
        if ev.type() == ev.Type.KeyPress and ev.key() in (Qt.Key_Tab, Qt.Key_Backtab) \
                and self.state() != QAbstractItemView.EditingState:
            self.panneau.principale.fenetre_suivante(-1 if ev.key() == Qt.Key_Backtab else 1)
            return True
        return super().event(ev)

    def keyPressEvent(self, ev):
        p, touche, mods = self.panneau, ev.key(), ev.modifiers()
        ctrl = bool(mods & Qt.ControlModifier)
        if touche in (Qt.Key_Return, Qt.Key_Enter):
            # L'Entrée qui VALIDE un renommage (F2) remonte jusqu'ici après la
            # fermeture de l'éditeur : elle ne doit surtout pas ouvrir le fichier
            # (un .py, .bat ou .exe renommé se lançait !).
            if self.state() == QAbstractItemView.EditingState or getattr(self, "_entree_de_renommage", False):
                ev.accept()
            else:
                p.ouvrir_courant()
        elif touche == Qt.Key_Backspace:
            p.aller_parent()
        elif touche == Qt.Key_Delete and ctrl and mods & Qt.ShiftModifier:
            p.detruire()
        elif touche == Qt.Key_Delete:
            p.supprimer(definitif=bool(mods & Qt.ShiftModifier))
        elif ctrl and touche == Qt.Key_C:
            p.principale.presse_papiers_mettre(p.chemins_selectionnes(), couper=False)
        elif ctrl and touche == Qt.Key_X:
            p.principale.presse_papiers_mettre(p.chemins_selectionnes(), couper=True)
        elif ctrl and touche == Qt.Key_V:
            p.principale.coller(p)
        else:
            super().keyPressEvent(ev)

    def closeEditor(self, editeur, indice):
        # Fin d'un renommage : l'Entrée en cours de traitement lui appartient.
        self._entree_de_renommage = True
        QTimer.singleShot(0, lambda: setattr(self, "_entree_de_renommage", False))
        super().closeEditor(editeur, indice)

    def mouseDoubleClickEvent(self, ev):
        if self.indexAt(ev.position().toPoint()).isValid():
            self.panneau.ouvrir_courant()
        else:
            super().mouseDoubleClickEvent(ev)

    # --- glisser : toujours COPIER -------------------------------------------
    def startDrag(self, actions):
        chemins = self.panneau.chemins_selectionnes()
        if not chemins:
            return
        # Le glisser de Windows lui-même (comme l'Explorateur) : toutes les
        # applications reçoivent de vrais fichiers. Qt, lui, annonce aussi un
        # « lien », que certaines prennent à la place (elles collent file:///…).
        if glisser_windows(int(self.window().winId()), chemins):
            self.setState(QAbstractItemView.NoState)
            return
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(c) for c in chemins])
        md.setData(FORMAT_EFFET, QByteArray(struct.pack("<I", 1)))
        drag = QDrag(self)
        drag.setMimeData(md)
        if isinstance(self, QListView):
            # En vignettes, la miniature suit la souris pendant le glisser.
            icone = self.currentIndex().data(Qt.DecorationRole)
            if isinstance(icone, QIcon):
                pm = icone.pixmap(72, 72)
                drag.setPixmap(pm)
                drag.setHotSpot(QPoint(pm.width() // 2, pm.height() // 2))
        drag.exec(Qt.CopyAction, Qt.CopyAction)

    def _cible(self, pos):
        # Un dépôt va TOUJOURS dans le dossier affiché par la fenêtre, même
        # lâché sur un sous-dossier (demandé le 06/10/2026 : on ne doit jamais
        # se demander où c'est tombé). Pour copier DANS un dossier : l'ouvrir.
        return self.panneau.chemin, -1

    def _poser_ligne_drop(self, ligne):
        if ligne != self.ligne_drop:
            self.ligne_drop = ligne
            self.viewport().update()

    def _cadre_drop(self, painter, rect):
        # Dossier qui va recevoir la copie : cadre or épais.
        from PySide6.QtGui import QPen
        painter.save()
        painter.setPen(QPen(QColor(OR), 3))
        painter.drawRect(rect.adjusted(1, 1, -2, -3))
        painter.restore()

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls():
            ev.setDropAction(Qt.CopyAction)
            ev.accept()
        else:
            ev.ignore()

    def dragMoveEvent(self, ev):
        if not ev.mimeData().hasUrls():
            ev.ignore()
            return
        _, ligne = self._cible(ev.position().toPoint())
        self._poser_ligne_drop(ligne)
        ev.setDropAction(Qt.CopyAction)
        ev.accept()

    def dragLeaveEvent(self, ev):
        self._poser_ligne_drop(-1)

    def dropEvent(self, ev):
        self._poser_ligne_drop(-1)
        chemins = [normaliser(u.toLocalFile()) for u in ev.mimeData().urls() if u.isLocalFile()]
        if not chemins:
            ev.ignore()
            return
        cible, _ = self._cible(ev.position().toPoint())
        # Lâché dans le dossier où les fichiers sont déjà : rien à faire
        # (sinon Windows créerait des doublons « - Copie »).
        if all(normaliser(os.path.dirname(c)).lower() == normaliser(cible).lower() for c in chemins):
            ev.ignore()
            return
        ev.setDropAction(Qt.CopyAction)
        ev.accept()
        self.panneau.principale.copier_vers(chemins, cible)


class VueFichiers(ComportementVue, QTreeView):
    def __init__(self, panneau):
        super().__init__()
        self._init_commun(panneau)
        self.setRootIsDecorated(False)
        self.setItemsExpandable(False)
        self.setUniformRowHeights(True)
        self.setAllColumnsShowFocus(True)
        self.setSortingEnabled(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        # Colonne Nom : elle remplit la place libre tant qu'on ne l'a pas
        # réglée à la main ; ensuite elle garde la largeur choisie.
        self.nom_regle = False
        self._ajustement = False

    def drawRow(self, painter, option, index):
        super().drawRow(painter, option, index)
        if index.row() == self.ligne_drop:
            self._cadre_drop(painter, option.rect)

    def ajuster_nom(self):
        if self.nom_regle:
            return
        en_tete = self.header()
        autres = sum(en_tete.sectionSize(c) for c in range(1, en_tete.count()) if not en_tete.isSectionHidden(c))
        self._ajustement = True
        en_tete.resizeSection(0, max(120, self.viewport().width() - autres))
        self._ajustement = False

    def section_redimensionnee(self, colonne, ancienne, nouvelle):
        if self._ajustement:
            return
        if colonne == 0:
            self.nom_regle = True
        else:
            self.ajuster_nom()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.ajuster_nom()


class VueVignettes(ComportementVue, QListView):
    def __init__(self, panneau):
        super().__init__()
        self._init_commun(panneau)
        self.setViewMode(QListView.IconMode)
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Static)
        # setMovement(Static) coupe le glisser (Qt) : on le remet — glisser une
        # vignette = COPIER, comme dans la liste.
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)   # coupé lui aussi par setMovement(Static)
        self.setWrapping(True)
        self.setWordWrap(True)
        self.setUniformItemSizes(True)
        self.setTextElideMode(Qt.ElideMiddle)
        self.setSpacing(4)
        self.regler_taille(TAILLE_VIGNETTE)

    def regler_taille(self, taille):
        self.setIconSize(QSize(taille, taille))
        self.setGridSize(QSize(taille + 24, taille + 40))

    def paintEvent(self, ev):
        super().paintEvent(ev)
        if self.ligne_drop >= 0:
            p = QPainter(self.viewport())
            self._cadre_drop(p, self.visualRect(self.model().index(self.ligne_drop, 0)))
            p.end()


# ---------------------------------------------------------------------------
# Vignettes (chargées en arrière-plan) et visionneuse plein écran
# ---------------------------------------------------------------------------

class ChargeurVignettes(QThread):
    """Lit les images en taille réduite dans un thread : l'affichage ne
    bloque jamais, les vignettes arrivent une par une."""
    prete = Signal(str, float, QImage)

    def __init__(self):
        super().__init__()
        self.file = []
        self.cond = threading.Condition()
        self.actif = True

    def demander(self, chemin, mtime):
        with self.cond:
            self.file.append((chemin, mtime))
            self.cond.notify()

    def vider(self):
        with self.cond:
            self.file.clear()

    def arreter(self):
        with self.cond:
            self.actif = False
            self.cond.notify()
        self.wait(2000)

    def run(self):
        while True:
            with self.cond:
                while not self.file and self.actif:
                    self.cond.wait()
                if not self.actif:
                    return
                chemin, mtime = self.file.pop(0)
            lecteur = QImageReader(chemin)
            lecteur.setAutoTransform(True)   # photos tournées (EXIF) remises droites
            taille = lecteur.size()
            if taille.isValid() and (taille.width() > TAILLE_VIGNETTE or taille.height() > TAILLE_VIGNETTE):
                lecteur.setScaledSize(taille.scaled(TAILLE_VIGNETTE, TAILLE_VIGNETTE, Qt.KeepAspectRatio))
            image = lecteur.read()
            # Fermer le fichier TOUT DE SUITE : sinon la dernière image lue
            # reste ouverte et Windows refuse de la supprimer/déplacer.
            lecteur.setDevice(None)
            del lecteur
            # Certains formats ignorent setScaledSize : on réduit après coup.
            if not image.isNull() and (image.width() > TAILLE_VIGNETTE or image.height() > TAILLE_VIGNETTE):
                image = image.scaled(TAILLE_VIGNETTE, TAILLE_VIGNETTE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.prete.emit(chemin, mtime, image)


class CalculTaille(QThread):
    """Additionne la taille de tout ce que contient chaque dossier (sous-dossiers
    compris). Les jonctions/raccourcis de dossiers ne sont pas suivis (pas de
    boucle, pas de double comptage). Annulable à tout moment."""
    resultat = Signal(str, object, int, int)   # chemin, taille, nb fichiers, nb dossiers

    def __init__(self, chemins):
        super().__init__()
        self.chemins = list(chemins)
        self.annule = False

    def run(self):
        for chemin in self.chemins:
            total = nb_fichiers = nb_dossiers = 0
            pile = [chemin]
            while pile:
                if self.annule:
                    return
                try:
                    with os.scandir(pile.pop()) as it:
                        for x in it:
                            try:
                                if x.is_dir(follow_symlinks=False):
                                    pile.append(x.path)
                                    nb_dossiers += 1
                                else:
                                    total += x.stat(follow_symlinks=False).st_size
                                    nb_fichiers += 1
                            except OSError:
                                pass
                except OSError:
                    pass
            self.resultat.emit(chemin, total, nb_fichiers, nb_dossiers)


class GestionVignettes:
    MAX = 3000   # vignettes gardées en mémoire

    def __init__(self, principale):
        self.principale = principale
        self.cache = OrderedDict()
        self.demandees = set()
        self.chargeur = ChargeurVignettes()
        self.chargeur.prete.connect(self._prete)
        self.chargeur.start()

    def icone(self, e):
        cle = (e.chemin, e.mtime)
        if cle in self.cache:
            return self.cache[cle]
        if cle not in self.demandees:
            self.demandees.add(cle)
            self.chargeur.demander(e.chemin, e.mtime)
        return None

    def vider_file(self):
        self.chargeur.vider()
        self.demandees.clear()

    def _prete(self, chemin, mtime, image):
        cle = (chemin, mtime)
        self.demandees.discard(cle)
        if image.isNull():
            self.cache[cle] = None
            return
        # Toutes les vignettes sur un carré identique : grille bien alignée.
        toile = QPixmap(TAILLE_VIGNETTE, TAILLE_VIGNETTE)
        toile.fill(Qt.transparent)
        pt = QPainter(toile)
        pt.drawImage((TAILLE_VIGNETTE - image.width()) // 2, (TAILLE_VIGNETTE - image.height()) // 2, image)
        pt.end()
        self.cache[cle] = icone_sans_teinte(toile)
        while len(self.cache) > self.MAX:
            self.cache.popitem(last=False)
        dossier = normaliser(os.path.dirname(chemin)).lower()
        for p in self.principale.tous_panneaux():
            if p.mode_vignettes and p.chemin.lower() == dossier:
                ligne = p.modele.ligne_de(os.path.basename(chemin))
                if ligne >= 0:
                    i = p.modele.index(ligne, 0)
                    p.modele.dataChanged.emit(i, i, [Qt.DecorationRole])

    def arreter(self):
        self.chargeur.arreter()


class VisionneusePleinEcran(QWidget):
    """Plein écran noir ; défilement dans les images du dossier.
    → ↓ Espace PageSuiv molette : suivante · ← ↑ Retour PagePréc : précédente
    Début / Fin : première / dernière · + / - ou Ctrl+molette : zoom
    0 ou * : image entière · glisser à la souris : déplacer l'image zoomée
    Échap, Entrée, F3, double-clic : fermer."""

    def __init__(self, panneau, chemins, depart):
        super().__init__(None)
        self.panneau, self.chemins, self.i = panneau, chemins, depart
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("EXPLORATEUR ADRIEN - plein écran")
        self.image = None
        self.affichee = None
        self.zoom = None              # None = image entière ajustée à l'écran
        self.decalage = QPointF(0, 0)
        self._glisse = None
        self.charger()
        self.showFullScreen()

    def charger(self):
        lecteur = QImageReader(self.chemins[self.i])
        lecteur.setAutoTransform(True)
        image = lecteur.read()
        self.image = None if image.isNull() else QPixmap.fromImage(image)
        self.ajuster()

    def ajuster(self):
        self.zoom = None
        self.decalage = QPointF(0, 0)
        self._mettre_a_l_echelle()

    def _mettre_a_l_echelle(self):
        if self.image is None:
            self.affichee = None
        elif self.image.width() > self.width() or self.image.height() > self.height():
            self.affichee = self.image.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        else:
            self.affichee = self.image   # jamais agrandie au-delà de sa taille réelle
        self.setCursor(Qt.BlankCursor if self.zoom is None else Qt.OpenHandCursor)
        self.update()

    def echelle(self):
        if self.image is None:
            return 1.0
        if self.zoom is not None:
            return self.zoom
        return min(1.0, self.width() / self.image.width(), self.height() / self.image.height())

    def zoomer(self, facteur, point=None):
        if self.image is None:
            return
        ancien = self.echelle()
        nouveau = max(0.05, min(16.0, ancien * facteur))
        centre = QPointF(self.width() / 2, self.height() / 2)
        if point is None:
            point = centre
        # Le point visé (souris, ou centre de l'écran) reste sous le curseur.
        u = (point - centre - self.decalage) / ancien
        self.decalage = point - centre - u * nouveau
        self.zoom = nouveau
        self._limiter()
        self.setCursor(Qt.OpenHandCursor)
        self.update()

    def _limiter(self):
        z = self.echelle()
        for axe, ecran, cote in (("x", self.width(), self.image.width()), ("y", self.height(), self.image.height())):
            marge = max(0.0, (cote * z - ecran) / 2)
            v = getattr(self.decalage, axe)()
            v = max(-marge, min(marge, v))
            if axe == "x":
                self.decalage.setX(v)
            else:
                self.decalage.setY(v)

    def resizeEvent(self, ev):
        self._mettre_a_l_echelle()

    def paintEvent(self, ev):
        pt = QPainter(self)
        pt.fillRect(self.rect(), Qt.black)
        if self.image is None:
            pt.setPen(QColor("#aaaaaa"))
            pt.drawText(self.rect(), Qt.AlignCenter, "Image illisible")
        elif self.zoom is None:
            pt.drawPixmap((self.width() - self.affichee.width()) // 2,
                          (self.height() - self.affichee.height()) // 2, self.affichee)
        else:
            z = self.zoom
            largeur, hauteur = self.image.width() * z, self.image.height() * z
            x = (self.width() - largeur) / 2 + self.decalage.x()
            y = (self.height() - hauteur) / 2 + self.decalage.y()
            pt.setRenderHint(QPainter.SmoothPixmapTransform, z < 2)
            pt.drawPixmap(QRectF(x, y, largeur, hauteur), self.image, QRectF(self.image.rect()))
        pt.setFont(QFont("Verdana", 9))
        pt.fillRect(QRect(0, self.height() - 28, self.width(), 28), QColor(0, 0, 0, 170))
        pt.setPen(QColor("#bbbbbb"))
        zoom = f"    {round(self.echelle() * 100)} %" if self.zoom is not None else ""
        pt.drawText(QRect(10, self.height() - 26, self.width() - 20, 20), Qt.AlignLeft | Qt.AlignVCenter,
                    f"{self.i + 1} / {len(self.chemins)}    {os.path.basename(self.chemins[self.i])}{zoom}")
        pt.end()

    def aller(self, i):
        i = max(0, min(len(self.chemins) - 1, i))
        if i != self.i:
            self.i = i
            self.charger()

    def keyPressEvent(self, ev):
        k = ev.key()
        if k in (Qt.Key_Right, Qt.Key_Down, Qt.Key_Space, Qt.Key_PageDown):
            self.aller(self.i + 1)
        elif k in (Qt.Key_Left, Qt.Key_Up, Qt.Key_Backspace, Qt.Key_PageUp):
            self.aller(self.i - 1)
        elif k == Qt.Key_Home:
            self.aller(0)
        elif k == Qt.Key_End:
            self.aller(len(self.chemins) - 1)
        elif k in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoomer(1.25)
        elif k == Qt.Key_Minus:
            self.zoomer(0.8)
        elif k in (Qt.Key_0, Qt.Key_Asterisk):
            self.ajuster()
        elif k in (Qt.Key_Escape, Qt.Key_Return, Qt.Key_Enter, Qt.Key_F3):
            self.close()

    def wheelEvent(self, ev):
        plus = ev.angleDelta().y() > 0
        if ev.modifiers() & Qt.ControlModifier:
            self.zoomer(1.25 if plus else 0.8, ev.position())
        else:
            self.aller(self.i + (-1 if plus else 1))

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.zoom is not None:
            self._glisse = ev.position()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, ev):
        if self._glisse is not None:
            self.decalage += ev.position() - self._glisse
            self._glisse = ev.position()
            self._limiter()
            self.update()

    def mouseReleaseEvent(self, ev):
        if self._glisse is not None:
            self._glisse = None
            self.setCursor(Qt.OpenHandCursor)

    def mouseDoubleClickEvent(self, ev):
        self.close()

    def closeEvent(self, ev):
        # On revient sur la dernière image vue, sélectionnée dans la fenêtre.
        try:
            self.panneau.selectionner(os.path.basename(self.chemins[self.i]))
            self.panneau.principale.activateWindow()
            self.panneau.activer()
        except RuntimeError:
            pass
        super().closeEvent(ev)


# ---------------------------------------------------------------------------
# Barres de couleur (titre + bande verticale)
# ---------------------------------------------------------------------------

class BoutonFenetre(QAbstractButton):
    """Bouton _ □ ✕ dessiné comme ceux de Windows classique (gris, en relief,
    il s'enfonce quand on clique)."""

    def __init__(self, sorte, info, parent):
        super().__init__(parent)
        self.sorte = sorte
        self.setToolTip(info)
        self.setFixedSize(16, 14)
        self.setFocusPolicy(Qt.NoFocus)

    def paintEvent(self, ev):
        p = QPainter(self)
        w, h = self.width(), self.height()
        enfonce = self.isDown()
        p.fillRect(self.rect(), QColor("#d4d0c8"))
        blanc, gris, fonce = QColor("white"), QColor("#808080"), QColor("#404040")
        # cadre extérieur : clair en haut/à gauche, foncé en bas/à droite (inversé si enfoncé)
        p.setPen(fonce if enfonce else blanc)
        p.drawLine(0, 0, w - 2, 0)
        p.drawLine(0, 0, 0, h - 2)
        p.setPen(blanc if enfonce else fonce)
        p.drawLine(0, h - 1, w - 1, h - 1)
        p.drawLine(w - 1, 0, w - 1, h - 1)
        p.setPen(gris)
        if enfonce:
            p.drawLine(1, 1, w - 3, 1)
            p.drawLine(1, 1, 1, h - 3)
        else:
            p.drawLine(1, h - 2, w - 2, h - 2)
            p.drawLine(w - 2, 1, w - 2, h - 2)
        if enfonce:
            p.translate(1, 1)
        noir = QColor("black")
        p.setPen(noir)
        if self.sorte == "reduire":
            p.fillRect(4, 9, 6, 2, noir)
        elif self.sorte == "agrandir":
            p.drawRect(3, 2, 8, 7)
            p.drawLine(3, 3, 11, 3)
        elif self.sorte == "restaurer":
            p.drawRect(5, 1, 6, 5)
            p.drawLine(5, 2, 11, 2)
            p.fillRect(2, 4, 7, 6, QColor("#d4d0c8"))
            p.drawRect(2, 4, 6, 5)
            p.drawLine(2, 5, 8, 5)
        elif self.sorte == "fermer":
            for dx in (0, 1):
                p.drawLine(4 + dx, 3, 10 + dx, 9)
                p.drawLine(10 + dx, 3, 4 + dx, 9)
        p.end()


class BarreTitre(QWidget):
    """Chemin complet ; rouge, ou or si fenêtre active. Glisser la barre sur
    celle d'une autre fenêtre échange leurs places."""

    def __init__(self, panneau):
        super().__init__()
        self.panneau = panneau
        self.setFixedHeight(20)
        self.setAcceptDrops(True)
        self._depart = None
        pr = panneau.principale
        self.btn_reduire = BoutonFenetre("reduire", "Réduire (la fenêtre va dans la barre du bas)", self)
        self.btn_reduire.clicked.connect(lambda: pr.reduire(panneau))
        self.btn_agrandir = BoutonFenetre("agrandir", "Agrandir / restaurer (double-clic sur la barre)", self)
        self.btn_agrandir.clicked.connect(lambda: pr.basculer_agrandi(panneau))
        self.btn_fermer = BoutonFenetre("fermer", "Fermer cette fenêtre (Ctrl+W)", self)
        self.btn_fermer.clicked.connect(lambda: pr.fermer_fenetre(panneau))

    def maj_boutons(self):
        self.btn_agrandir.sorte = "restaurer" if self.panneau.principale.agrandi is self.panneau else "agrandir"
        self.btn_agrandir.update()

    def resizeEvent(self, ev):
        # Comme Windows : _ et □ collés, ✕ un peu à part.
        w = self.width()
        self.btn_fermer.move(w - 19, 3)
        self.btn_agrandir.move(w - 37, 3)
        self.btn_reduire.move(w - 53, 3)

    def mouseDoubleClickEvent(self, ev):
        self.panneau.principale.basculer_agrandi(self.panneau)

    def paintEvent(self, ev):
        actif = self.panneau.actif
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(OR if actif else ROUGE))
        police = QFont("Verdana", 8)
        police.setBold(True)
        p.setFont(police)
        p.setPen(QColor("black" if actif else "white"))
        zone = QRect(6, 0, self.width() - 76, self.height())
        texte = QFontMetrics(police).elidedText(self.panneau.chemin, Qt.ElideMiddle, zone.width())
        p.drawText(zone, Qt.AlignVCenter | Qt.AlignLeft, texte)

    def mousePressEvent(self, ev):
        self.panneau.activer()
        if ev.button() == Qt.LeftButton:
            self._depart = ev.position().toPoint()

    def mouseMoveEvent(self, ev):
        if self._depart is None or (ev.position().toPoint() - self._depart).manhattanLength() < 8:
            return
        self._depart = None
        md = QMimeData()
        md.setData(MIME_FENETRE, QByteArray(str(id(self.panneau)).encode()))
        drag = QDrag(self)
        drag.setMimeData(md)
        drag.exec(Qt.MoveAction)

    def mouseReleaseEvent(self, ev):
        self._depart = None

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasFormat(MIME_FENETRE):
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        ident = int(bytes(ev.mimeData().data(MIME_FENETRE).data()).decode())
        self.panneau.principale.echanger(ident, self.panneau)
        ev.acceptProposedAction()


class BandeVerticale(QWidget):
    """Nom du dossier écrit à la verticale, à gauche (comme ACB, sans
    « source / target »)."""

    def __init__(self, panneau):
        super().__init__()
        self.panneau = panneau
        self.setFixedWidth(20)
        self.setAcceptDrops(True)

    def paintEvent(self, ev):
        actif = self.panneau.actif
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(OR if actif else ROUGE))
        police = QFont("Verdana", 10)
        police.setBold(True)
        p.setFont(police)
        p.setPen(QColor("black" if actif else "white"))
        nom = os.path.basename(self.panneau.chemin.rstrip("\\")) or self.panneau.chemin
        p.translate(0, self.height())
        p.rotate(-90)
        zone = QRect(0, 0, self.height() - 8, self.width())
        p.drawText(zone, Qt.AlignVCenter | Qt.AlignRight,
                   QFontMetrics(police).elidedText(nom.upper(), Qt.ElideRight, zone.width()))

    def mousePressEvent(self, ev):
        self.panneau.activer()

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasFormat(MIME_FENETRE):
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        ident = int(bytes(ev.mimeData().data(MIME_FENETRE).data()).decode())
        self.panneau.principale.echanger(ident, self.panneau)
        ev.acceptProposedAction()


# ---------------------------------------------------------------------------
# Une fenêtre (panneau)
# ---------------------------------------------------------------------------

class Panneau(QFrame):
    def __init__(self, principale, etat):
        super().__init__()
        self.principale = principale
        self.chemin = ""
        self.actif = False
        self.reduit = bool(etat.get("reduit"))
        self.mode_vignettes = False
        chemin = etat.get("chemin", "C:\\")
        tri = tuple(etat.get("tri", (0, 0)))
        if not 0 <= tri[0] < len(COLONNES):
            tri = (0, 0)

        self.modele = ModeleFichiers(self)
        self.modele.colonne_tri = tri[0]
        self.modele.ordre_tri = Qt.DescendingOrder if tri[1] else Qt.AscendingOrder

        self.titre = BarreTitre(self)
        self.bande = BandeVerticale(self)
        self.vue = VueFichiers(self)
        self.vue.setModel(self.modele)
        # setModel() vient d'appliquer le tri par défaut de Qt (décroissant) :
        # on remet celui demandé.
        self.vue.sortByColumn(tri[0], Qt.DescendingOrder if tri[1] else Qt.AscendingOrder)
        en_tete = self.vue.header()
        en_tete.setStretchLastSection(False)
        largeurs = etat.get("colonnes") or [0, 45, 75, 152]
        for col in range(len(COLONNES)):
            en_tete.setSectionResizeMode(col, QHeaderView.Interactive)
            if col and col < len(largeurs):
                en_tete.resizeSection(col, largeurs[col])
        if etat.get("nom_regle") and largeurs[0]:
            self.vue.nom_regle = True
            en_tete.resizeSection(0, largeurs[0])
        en_tete.sectionResized.connect(self.vue.section_redimensionnee)

        # Vignettes : seconde vue sur le MÊME modèle et la MÊME sélection.
        self.vignettes = VueVignettes(self)
        self.vignettes.setModel(self.modele)
        self.vignettes.setSelectionModel(self.vue.selectionModel())
        self.mode_vignettes = False

        sm = self.vue.selectionModel()
        sm.selectionChanged.connect(self.maj_statut)
        # (chaque onglet a sa fenêtre active : seule celle de l'onglet affiché compte)
        sm.currentChanged.connect(lambda *_: self.principale.actif is self
                                  and self.principale.lateral.maj_infos(self))
        for v in (self.vue, self.vignettes):
            v.customContextMenuRequested.connect(self.menu_contextuel)

        # Ligne de navigation : ▲ dossier parent, ▼ ouvrir le dossier
        # sélectionné, puis le chemin complet (modifiable : taper + Entrée).
        self.btn_haut = QToolButton()
        self.btn_haut.setText("▲")
        self.btn_haut.setToolTip("Dossier parent (Retour arrière)")
        self.btn_haut.clicked.connect(self.aller_parent)
        self.btn_bas = QToolButton()
        self.btn_bas.setText("▼")
        self.btn_bas.setToolTip("Ouvrir le dossier sélectionné (Entrée)")
        self.btn_bas.clicked.connect(self.ouvrir_courant)
        self.saisie = QLineEdit()
        self.saisie.returnPressed.connect(self._saisie_validee)
        self.statut = QLabel()
        # Sur un petit écran, la fin du texte est coupée au lieu d'imposer sa
        # largeur au panneau (sinon 4 panneaux côte à côte débordent).
        self.statut.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.statut.setMinimumWidth(10)

        # Chemin complet, puis ▲ ▼, puis les boutons de disques de CETTE
        # fenêtre (mis à jour tout seuls quand une clé USB arrive/part).
        ligne_nav = QHBoxLayout()
        ligne_nav.setContentsMargins(2, 2, 2, 2)
        ligne_nav.setSpacing(2)
        ligne_nav.addWidget(self.saisie, 1)
        ligne_nav.addWidget(self.btn_haut)
        ligne_nav.addWidget(self.btn_bas)
        self.zone_lecteurs = QHBoxLayout()
        self.zone_lecteurs.setSpacing(2)
        self.zone_lecteurs.setContentsMargins(4, 0, 0, 0)
        ligne_nav.addLayout(self.zone_lecteurs)
        self.maj_lecteurs(principale.lecteurs)

        corps = QHBoxLayout()
        corps.setContentsMargins(0, 0, 0, 0)
        corps.setSpacing(0)
        corps.addWidget(self.bande)
        corps.addWidget(self.vue, 1)
        corps.addWidget(self.vignettes, 1)
        self.vignettes.hide()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.titre)
        lay.addLayout(ligne_nav)
        lay.addLayout(corps, 1)
        lay.addWidget(self.statut)

        # Rafraîchissement AUTOMATIQUE : Windows prévient quand le dossier
        # change ; on attend 250 ms que les changements se calment.
        self.surveillance = QFileSystemWatcher(self)   # disparaît avec la fenêtre
        self.surveillance.directoryChanged.connect(lambda _: self.minuterie.start())
        self.minuterie = QTimer(self)
        self.minuterie.setSingleShot(True)
        self.minuterie.setInterval(250)
        self.minuterie.timeout.connect(self.relire)

        self.appliquer_theme()
        if not self.naviguer(chemin):
            self.naviguer("C:\\")
        if etat.get("vignettes"):
            self.basculer_vignettes()

    # --- apparence ---------------------------------------------------------
    def appliquer_theme(self):
        t = THEMES[self.principale.theme]
        self.vue.setStyleSheet(f"""
            QTreeView {{ background-color: {t['fond_liste']}; color: {t['texte']}; border: none;
                         selection-background-color: {SELECTION}; selection-color: black; }}
            QTreeView::item {{ height: 17px; margin-bottom: 2px; background-color: {t['fond_ligne']}; }}
            QTreeView::item:selected:active {{ background-color: {SELECTION}; color: black; }}
            QTreeView::item:selected:!active {{ background-color: {t['sel_inactive']}; color: {t['texte']}; }}
            QHeaderView::section {{ background-color: {t['entete_fond']}; color: {t['entete_texte']};
                                    border: none; border-right: 1px solid #999; padding: 2px 4px;
                                    font-family: Verdana; font-size: 11px; }}
        """)
        self.vignettes.setStyleSheet(f"""
            QListView {{ background-color: {t['fond_liste']}; color: {t['texte']}; border: none; }}
            QListView::item {{ background-color: {t['fond_ligne']}; margin: 2px; }}
            QListView::item:selected:active {{ background-color: {SELECTION}; color: black; }}
            QListView::item:selected:!active {{ background-color: {t['sel_inactive']}; color: {t['texte']}; }}
        """)
        self.saisie.setStyleSheet(f"background-color: {t['saisie_fond']}; color: {t['saisie_texte']};"
                                  " font-family: Verdana; font-size: 11px; border: 1px solid #888; padding: 1px;")
        for b in (self.btn_haut, self.btn_bas):
            b.setStyleSheet(STYLE_BOUTON.replace("padding: 3px 9px", "padding: 0px 5px"))
        self._style_lecteurs()
        self.statut.setStyleSheet(f"background-color: {t['statut_fond']}; color: {t['statut_texte']};"
                                  " font-family: Verdana; font-size: 10px; padding: 2px 4px;")
        self.setStyleSheet(f"Panneau {{ background-color: {t['fond_appli']}; }}")

    def _style_lecteurs(self):
        style = STYLE_BOUTON.replace("padding: 3px 9px", "padding: 0px 4px")
        for i in range(self.zone_lecteurs.count()):
            w = self.zone_lecteurs.itemAt(i).widget()
            if w:
                w.setStyleSheet(style)

    def maj_lecteurs(self, lecteurs):
        while self.zone_lecteurs.count():
            w = self.zone_lecteurs.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        for lettre in lecteurs:
            b = QToolButton()
            b.setText(lettre)
            b.setIcon(icone_lecteur(lettre))
            b.setIconSize(QSize(14, 14))
            b.setToolButtonStyle(Qt.ToolButtonTextOnly if self._lecteurs_compacts else Qt.ToolButtonTextBesideIcon)
            b.setToolTip(f"Aller sur le disque {lettre}:\\ dans cette fenêtre")
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, l=lettre: self._aller_lecteur(l))
            self.zone_lecteurs.addWidget(b)
        self._style_lecteurs()

    _lecteurs_compacts = False

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        # Panneau étroit (portable, 4 par ligne) : boutons de disques réduits à
        # la lettre, pour laisser de la place à la barre du chemin.
        compacts = self.width() < 420
        if compacts != self._lecteurs_compacts:
            self._lecteurs_compacts = compacts
            style = Qt.ToolButtonTextOnly if compacts else Qt.ToolButtonTextBesideIcon
            for i in range(self.zone_lecteurs.count()):
                w = self.zone_lecteurs.itemAt(i).widget()
                if w:
                    w.setToolButtonStyle(style)

    def _aller_lecteur(self, lettre):
        if not self.naviguer(f"{lettre}:\\"):
            message(self, "Disque", f"Le disque {lettre}: n'est pas prêt.")
        self.activer()

    def definir_actif(self, actif):
        if self.actif != actif:
            self.actif = actif
            self.titre.maj_boutons()
            self.titre.update()
            self.bande.update()

    def selectionner(self, nom):
        ligne = self.modele.ligne_de(nom)
        if ligne >= 0:
            self.vue.selectionModel().setCurrentIndex(
                self.modele.index(ligne, 0), QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
            self.vue_visible.scrollTo(self.modele.index(ligne, 0))

    def selectionner_noms(self, noms):
        """Sélectionne plusieurs éléments ; le premier (dans l'ordre affiché)
        devient l'élément courant."""
        lignes = sorted(l for l in (self.modele.ligne_de(n) for n in noms) if l >= 0)
        if not lignes:
            return
        sm = self.vue.selectionModel()
        selection = QItemSelection()
        for l in lignes:
            selection.select(self.modele.index(l, 0), self.modele.index(l, len(COLONNES) - 1))
        sm.select(selection, QItemSelectionModel.ClearAndSelect)
        sm.setCurrentIndex(self.modele.index(lignes[0], 0), QItemSelectionModel.NoUpdate)
        self.vue_visible.scrollTo(self.modele.index(lignes[0], 0))

    def images(self):
        return [e for e in self.modele.entrees if not e.dossier and e.ext in EXT_IMAGES]

    @property
    def vue_visible(self):
        return self.vignettes if self.mode_vignettes else self.vue

    def activer(self):
        self.vue_visible.setFocus()

    def basculer_vignettes(self):
        self.mode_vignettes = not self.mode_vignettes
        self.vue.setVisible(not self.mode_vignettes)
        self.vignettes.setVisible(self.mode_vignettes)
        self.modele.layoutChanged.emit()   # icônes <-> vignettes
        self.vue_visible.scrollTo(self.vue.currentIndex())
        if self.actif:
            self.activer()

    # --- navigation --------------------------------------------------------
    def naviguer(self, chemin, selectionner=None):
        if chemin != POSTE:
            chemin = normaliser(chemin)
            if not os.path.isdir(chemin):
                return False
        if self.surveillance.directories():
            self.surveillance.removePaths(self.surveillance.directories())
        if self.mode_vignettes and chemin != self.chemin:
            self.principale.vignettes.vider_file()
        self.chemin = chemin
        if chemin != POSTE:
            self.surveillance.addPath(chemin)
        self.saisie.setText(chemin)
        self.relire(conserver=False, selectionner=selectionner)
        self.titre.update()
        self.bande.update()
        self.principale.fenetre_a_change(self)
        return True

    def _saisie_validee(self):
        texte = self.saisie.text().strip().strip('"')
        if os.path.isdir(texte):
            self.naviguer(texte)
            self.activer()
        elif os.path.isfile(texte):
            self.naviguer(os.path.dirname(texte), selectionner=os.path.basename(texte))
            self.activer()
        else:
            message(self, "Chemin", f"Ce dossier n'existe pas :\n{texte}")
            self.saisie.setText(self.chemin)

    def aller_parent(self):
        parent = parent_de(self.chemin)
        if parent == POSTE:
            self.naviguer(POSTE, selectionner=nom_lecteur_poste(self.chemin[0].upper()))
        elif parent:
            self.naviguer(parent, selectionner=os.path.basename(self.chemin.rstrip("\\")))

    def ouvrir_courant(self):
        index = self.vue.currentIndex()
        if not index.isValid():
            return
        e = self.modele.entrees[index.row()]
        if e.parent:
            self.aller_parent()
        elif e.dossier:
            if not self.naviguer(e.chemin):
                message(self, "Ouvrir", f"Impossible d'ouvrir :\n{e.chemin}")
        elif e.ext in EXT_ARCHIVES:
            # Archive : extraite directement dans son propre dossier (7-Zip).
            self.principale.deziper(e.chemin)
        else:
            try:
                os.startfile(e.chemin)
            except OSError as err:
                message(self, "Ouvrir", f"Impossible d'ouvrir « {e.nom} » :\n{err}")

    def relire(self, conserver=True, selectionner=None):
        # Ne jamais relire pendant un renommage (F2) : l'éditeur disparaîtrait.
        if QAbstractItemView.EditingState in (self.vue.state(), self.vignettes.state()):
            self.minuterie.start()
            return
        if self.chemin != POSTE and not os.path.isdir(self.chemin):
            # Dossier supprimé ou clé USB retirée : remonter jusqu'à un dossier existant.
            p = self.chemin
            while p and not os.path.isdir(p):
                p = parent_de(p)
            self.naviguer(p or "C:\\")
            return

        noms_sel, courant, defil = set(), None, 0
        voisins = []      # éléments après puis avant le courant : repli s'il disparaît
        if conserver:
            noms_sel = {self.modele.entrees[r].nom for r in self.lignes_selectionnees()}
            ci = self.vue.currentIndex()
            if ci.isValid():
                courant = self.modele.entrees[ci.row()].nom
                anciens = self.modele.entrees
                voisins = ([e.nom for e in anciens[ci.row() + 1:]]
                           + [e.nom for e in reversed(anciens[:ci.row()])])
            defil = self.vue_visible.verticalScrollBar().value()

        entrees = []
        parent = parent_de(self.chemin)
        if parent:
            entrees.append(Entree("..", parent, True, parent=True))
        if self.chemin == POSTE:
            for lettre in self.principale.lecteurs:
                entrees.append(Entree(nom_lecteur_poste(lettre), f"{lettre}:\\", True, lecteur=True))
        else:
            try:
                with os.scandir(self.chemin) as it:
                    for d in it:
                        try:
                            st = d.stat()
                            dossier = d.is_dir()
                            entrees.append(Entree(d.name, d.path, dossier, 0 if dossier else st.st_size,
                                                  st.st_mtime, getattr(st, "st_file_attributes", 0)))
                        except OSError:
                            entrees.append(Entree(d.name, d.path, False))
            except OSError as err:
                message(self, "Lecture du dossier", f"{self.chemin}\n{err}")
        self.modele.remplacer(entrees)

        sm = self.vue.selectionModel()
        if selectionner:
            noms_sel, courant = {selectionner}, selectionner
        selection = QItemSelection()
        for nom in noms_sel:
            ligne = self.modele.ligne_de(nom)
            if ligne >= 0:
                selection.select(self.modele.index(ligne, 0), self.modele.index(ligne, len(COLONNES) - 1))
        ligne_courante = self.modele.ligne_de(courant) if courant else -1
        remplace = False
        if ligne_courante < 0 and voisins:
            # L'élément courant a disparu (supprimé, déplacé, renommé ailleurs) :
            # on passe au SUIVANT encore présent, sinon au précédent.
            for nom in voisins:
                ligne_courante = self.modele.ligne_de(nom)
                if ligne_courante >= 0:
                    remplace = True
                    break
        if ligne_courante < 0:
            ligne_courante = 1 if (len(self.modele.entrees) > 1 and self.modele.entrees[0].parent) else 0
        if self.modele.entrees:
            idx = self.modele.index(min(ligne_courante, len(self.modele.entrees) - 1), 0)
            if selection.isEmpty() and (not conserver or remplace):
                sm.setCurrentIndex(idx, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
            else:
                sm.select(selection, QItemSelectionModel.ClearAndSelect)
                sm.setCurrentIndex(idx, QItemSelectionModel.NoUpdate)
        if conserver:
            self.vue_visible.verticalScrollBar().setValue(defil)
            if remplace:
                self.vue_visible.scrollTo(self.vue.currentIndex())
        else:
            self.vue_visible.scrollTo(self.vue.currentIndex())
        self.maj_statut()

    # --- statut ------------------------------------------------------------
    def maj_statut(self, *args):
        fichiers = [e for e in self.modele.entrees if not e.parent]
        sel = self.entrees_selectionnees()
        tailles = self.principale.tailles
        total = sum(tailles.get(e.chemin.lower(), (0,))[0] if e.dossier else e.taille for e in fichiers)
        taille_sel = sum(tailles.get(e.chemin.lower(), (0,))[0] if e.dossier else e.taille for e in sel)
        self.statut.setText(f"{len(sel)} / {len(fichiers)}    {taille_lisible(taille_sel)} / "
                            f"{taille_lisible(total)}    {'' if self.chemin == POSTE else infos_disque(self.chemin)}")

    # --- sélection ---------------------------------------------------------
    def lignes_selectionnees(self):
        # Pas selectedRows() : en vignettes, seule la colonne Nom est sélectionnée.
        return sorted({i.row() for i in self.vue.selectionModel().selectedIndexes()})

    def entrees_selectionnees(self):
        return [self.modele.entrees[r] for r in self.lignes_selectionnees()
                if not self.modele.entrees[r].parent and not self.modele.entrees[r].lecteur]

    def chemins_selectionnes(self):
        return [e.chemin for e in self.entrees_selectionnees()]

    # --- actions -----------------------------------------------------------
    def nouveau_dossier(self):
        if self.chemin == POSTE:
            return
        nom, n = "Nouveau dossier", 2
        while os.path.exists(os.path.join(self.chemin, nom)):
            nom, n = f"Nouveau dossier ({n})", n + 1
        try:
            os.mkdir(os.path.join(self.chemin, nom))
        except OSError as err:
            message(self, "Nouveau dossier", f"Impossible de créer le dossier :\n{err}")
            return
        self.relire(conserver=False, selectionner=nom)
        ligne = self.modele.ligne_de(nom)
        if ligne >= 0:
            self.activer()
            self.vue_visible.edit(self.modele.index(ligne, 0))

    def renommer(self):
        index = self.vue.currentIndex()
        if index.isValid():
            self.vue_visible.edit(self.modele.index(index.row(), 0))

    def supprimer(self, definitif=False):
        chemins = self.chemins_selectionnes()
        if chemins:
            drapeaux = FOF_WANTNUKEWARNING if definitif else FOF_ALLOWUNDO | FOF_WANTNUKEWARNING
            self.principale.lancer_operation(FO_DELETE, chemins, None, drapeaux)

    def detruire(self):
        """Fichiers sensibles (08/12/2026, demandé) : pas de Corbeille, le
        contenu est écrasé par des octets aléatoires et le nom effacé avant la
        suppression (effacer_definitivement). Une seule confirmation."""
        chemins = self.chemins_selectionnes()
        if not chemins:
            return
        ouverts = [os.path.basename(f) for c in chemins for f in fichiers_de(c) if fichier_verrouille(f)]
        if ouverts:
            message(self, "Détruire", "Ceci est encore ouvert (dans Word ?) :\n\n"
                    + "\n".join(ouverts[:10]) + "\n\nFermez-le d'abord, puis recommencez.")
            return
        noms = [os.path.basename(c.rstrip("\\")) for c in chemins]
        liste = "\n".join("   " + n for n in noms[:15]) + ("\n   …" if len(noms) > 15 else "")
        nb = len(chemins)
        if QMessageBox.question(
                self.window(), "Détruire",
                f"Détruire immédiatement {'cet élément' if nb == 1 else f'ces {nb} éléments'} ?\n\n{liste}\n\n"
                "Pas de Corbeille : le contenu est écrasé puis effacé.\n"
                "Aucune récupération possible.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        restes = []
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for c in chemins:
                try:
                    effacer_definitivement(c)
                    self.principale.archives_origine.pop(c.lower(), None)
                except OSError as err:
                    restes.append(f"{os.path.basename(c.rstrip(chr(92)))} : {err}")
        finally:
            QApplication.restoreOverrideCursor()
        self.relire()
        if restes:
            message(self, "Détruire", "Ceci n'a pas pu être détruit :\n\n" + "\n".join(restes))

    def menu_contextuel(self, pos):
        self.activer()
        p = self.principale
        menu = QMenu(self)
        a_sel = bool(self.chemins_selectionnes())
        menu.addAction("Ouvrir\tEntrée", self.ouvrir_courant)
        sel = self.chemins_selectionnes()
        menu.addAction("Ouvrir avec…", self.ouvrir_avec).setEnabled(len(sel) == 1 and os.path.isfile(sel[0]))
        menu.addSeparator()
        menu.addAction("Couper\tCtrl+X", lambda: p.presse_papiers_mettre(self.chemins_selectionnes(), True)).setEnabled(a_sel)
        menu.addAction("Copier\tCtrl+C", lambda: p.presse_papiers_mettre(self.chemins_selectionnes(), False)).setEnabled(a_sel)
        menu.addAction("Coller\tCtrl+V", lambda: p.coller(self))
        menu.addSeparator()
        menu.addAction("Renommer\tF2", self.renommer).setEnabled(a_sel)
        menu.addAction("Supprimer\tSuppr", self.supprimer).setEnabled(a_sel)
        menu.addAction("Détruire immédiatement…\tCtrl+Maj+Suppr", self.detruire).setEnabled(a_sel)
        menu.addSeparator()
        menu.addMenu(self._sous_menu_7zip(menu))
        menu.addAction("Chiffrer avec mot de passe (7-Zip)…",
                       lambda: p.chiffrer(self.chemins_selectionnes(), self)).setEnabled(a_sel)
        menu.addAction("Rechiffrer et effacer l'original…",
                       lambda: p.rechiffrer(self.chemins_selectionnes(), self)).setEnabled(a_sel)
        menu.addSeparator()
        menu.addAction("Nouveau dossier\tF7", self.nouveau_dossier)
        menu.addAction("Envoyer vers le Bureau (créer un raccourci)", self.raccourci_bureau).setEnabled(a_sel)
        menu.addAction("Afficher dans l'Explorateur Windows", self.afficher_dans_explorateur)
        menu.addSeparator()
        # Propriétés (03/12/2026, demandé) : celles de Windows, et une fenêtre
        # détaillée qui en montre davantage (proprietes.py).
        cible = self._cibles_proprietes()
        menu.addAction("Propriétés	Alt+Entrée", self.proprietes).setEnabled(bool(cible))
        menu.addAction("Propriétés détaillées…", self.proprietes_detaillees).setEnabled(len(cible) == 1)
        menu.addSeparator()
        menu.addAction("Mode d'emploi\tF1", p.mode_emploi)
        menu.addAction("À propos…", p.a_propos)
        menu.exec(self.vue_visible.viewport().mapToGlobal(pos))

    def _sous_menu_7zip(self, parent):
        """Sous-menu « 7-Zip », comme celui de l'Explorateur Windows."""
        p = self.principale
        sel = self.chemins_selectionnes()
        archives = [c for c in sel if os.path.isfile(c) and os.path.splitext(c)[1].lower()[1:] in EXT_ARCHIVES]
        sm = QMenu("7-Zip", parent)
        une = archives[0] if len(archives) == 1 else None
        nom_une = os.path.splitext(os.path.basename(une))[0] if une else ""
        sm.addAction("Ouvrir l'archive", lambda: p.ouvrir_7zip(une)).setEnabled(bool(une))
        sm.addAction("Extraire ici", lambda: [p.deziper(a) for a in archives]).setEnabled(bool(archives))
        sm.addAction(f"Extraire vers « {nom_une}\\ »" if une else "Extraire chacune dans son dossier",
                     lambda: [p.deziper(a, sous_dossier=True) for a in archives]).setEnabled(bool(archives))
        sm.addAction("Tester l'archive", lambda: p.tester_archives(archives)).setEnabled(bool(archives))
        sm.addSeparator()
        sm.addAction("Ajouter à l'archive…", lambda: p.ajouter_archive(sel)).setEnabled(bool(sel))
        nom_7z, nom_zip = (p.nom_archive(sel, ext) for ext in (".7z", ".zip")) if sel else ("", "")
        sm.addAction(f"Ajouter à « {nom_7z} »", lambda: p.ajouter_archive(sel, nom_7z)).setEnabled(bool(sel))
        sm.addAction(f"Ajouter à « {nom_zip} »", lambda: p.ajouter_archive(sel, nom_zip)).setEnabled(bool(sel))
        return sm

    def raccourci_bureau(self):
        sel = self.chemins_selectionnes()
        if not sel:
            return
        bureau = dossier_bureau()
        try:
            avant = {n.lower() for n in os.listdir(bureau)}
        except OSError:
            avant = set()
        try:
            creer_raccourcis(sel, bureau)
        except OSError as err:
            message(self, "Envoyer vers le Bureau", f"Le raccourci n'a pas pu être créé :\n{err}")
            return
        # Une fenêtre qui affiche le Bureau montre aussitôt le nouveau raccourci.
        self.principale._selectionner_nouveaux(bureau, avant)

    def ouvrir_avec(self):
        """Boîte « Ouvrir avec » de Windows (choix du programme)."""
        sel = self.chemins_selectionnes()
        if len(sel) != 1 or not os.path.isfile(sel[0]):
            return

        class OPENASINFO(ctypes.Structure):
            _fields_ = [("pcszFile", wintypes.LPCWSTR),
                        ("pcszClass", wintypes.LPCWSTR),
                        ("oaifInFlags", ctypes.c_uint)]

        # OAIF_ALLOW_REGISTRATION | OAIF_REGISTER_EXT | OAIF_EXEC
        info = OPENASINFO(os.path.normpath(sel[0]), None, 0x01 | 0x02 | 0x04)
        try:
            ctypes.windll.shell32.SHOpenWithDialog(int(self.window().winId()), ctypes.byref(info))
        except (OSError, AttributeError):
            subprocess.Popen(["rundll32.exe", "shell32.dll,OpenAs_RunDLL", os.path.normpath(sel[0])])

    def _cibles_proprietes(self):
        """Sélection, ou à défaut le dossier affiché (rien pour « Ce PC »)."""
        sel = self.chemins_selectionnes()
        if sel:
            return sel
        return [] if self.chemin == POSTE else [self.chemin]

    def proprietes(self):
        """Fenêtre Propriétés de Windows (un ou plusieurs éléments)."""
        cible = self._cibles_proprietes()
        if cible:
            proprietes.proprietes_windows(cible, int(self.window().winId()))

    def proprietes_detaillees(self):
        cible = self._cibles_proprietes()
        if len(cible) == 1:
            p = self.principale
            proprietes.FenetreProprietes(p, cible[0], p._styles_sauvegarde()).show()

    def afficher_dans_explorateur(self):
        sel = self.chemins_selectionnes()
        import subprocess
        if sel:
            subprocess.Popen(f'explorer /select,"{sel[0]}"')
        else:
            subprocess.Popen('explorer shell:MyComputerFolder' if self.chemin == POSTE
                             else f'explorer "{self.chemin}"')

    def etat(self):
        en_tete = self.vue.header()
        return {"chemin": self.chemin,
                "tri": [self.modele.colonne_tri, 1 if self.modele.ordre_tri == Qt.DescendingOrder else 0],
                "colonnes": [en_tete.sectionSize(c) for c in range(len(COLONNES))],
                "nom_regle": self.vue.nom_regle,
                "vignettes": self.mode_vignettes,
                "reduit": self.reduit}


# ---------------------------------------------------------------------------
# Bandeau de gauche : DOSSIERS / FAVORIS (copié sur PHOTOS, sans LISTES)
# ---------------------------------------------------------------------------

FICHIER_FAVORIS = os.path.join(dossier_donnees(), "favoris.txt")  # séparé de PHOTOS

STYLE_ONGLET_ACTIF = (f"background-color: {ROUGE}; color: white; border: none; padding: 7px;"
                      " font-family: Verdana; font-size: 12px; font-weight: bold;")
STYLE_ONGLET_INACTIF = ("background-color: #3a3a3a; color: #aaaaaa; border: none; padding: 7px;"
                        " font-family: Verdana; font-size: 12px; font-weight: bold;")
STYLE_BOUTON_GRIS = ("background-color: #3a3a3a; color: white; border: none; padding: 5px 1px;"
                     " font-family: Verdana; font-size: 11px; font-weight: bold;")


class ListeFavoris(QListWidget):
    """Clic : ouvre le favori dans la fenêtre active. Double-clic : renommer.
    Déposer des DOSSIERS : ils deviennent des favoris. Déposer des FICHIERS
    sur un favori : ils y sont COPIÉS (règle d'EXPLORATEUR : glisser = copier)."""

    def __init__(self, lateral):
        super().__init__()
        self.lateral = lateral
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.NoFocus)
        self._survole = None

    def mousePressEvent(self, ev):
        super().mousePressEvent(ev)
        if ev.button() == Qt.LeftButton:
            item = self.itemAt(ev.position().toPoint())
            if item:
                self.lateral.ouvrir_favori(self.row(item))

    def _colorer(self, item, survole):
        # Pendant un glisser, le favori survolé passe en rouge (= sélectionné).
        if survole and item is not None:
            self.setCurrentItem(item)
        elif not survole:
            self.clearSelection()

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls():
            ev.setDropAction(Qt.CopyAction)
            ev.accept()
        else:
            ev.ignore()

    def dragMoveEvent(self, ev):
        ev.setDropAction(Qt.CopyAction)
        ev.accept()
        item = self.itemAt(ev.position().toPoint())
        if item is not self._survole:
            self._colorer(self._survole, False)
            self._survole = item
            self._colorer(item, True)

    def dragLeaveEvent(self, ev):
        self._colorer(self._survole, False)
        self._survole = None

    def dropEvent(self, ev):
        self._colorer(self._survole, False)
        self._survole = None
        chemins = [normaliser(u.toLocalFile()) for u in ev.mimeData().urls() if u.isLocalFile()]
        if not chemins:
            ev.ignore()
            return
        ev.setDropAction(Qt.CopyAction)
        ev.accept()
        if all(os.path.isdir(c) for c in chemins):
            for c in chemins:
                self.lateral.ajouter_chemin(c)
            return
        item = self.itemAt(ev.position().toPoint())
        if item is not None:
            _, cible = self.lateral.favoris[self.row(item)]
            self.lateral.principale.copier_vers(chemins, cible)


class PanneauLateral(QFrame):
    def __init__(self, principale):
        super().__init__()
        self.principale = principale
        self.favoris = []
        self.setStyleSheet("background-color: #1a1a1a;")
        self.setMinimumWidth(150)
        self.setMaximumWidth(500)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(5, 5, 5, 5)
        lay.setSpacing(0)

        ligne = QHBoxLayout()
        ligne.setContentsMargins(0, 0, 0, 5)
        ligne.setSpacing(2)
        self.btn_dossiers = QPushButton(" DOSSIERS ")
        self.btn_dossiers.clicked.connect(self.vue_dossiers)
        self.btn_favoris = QPushButton(" FAVORIS ")
        self.btn_favoris.clicked.connect(self.vue_favoris)
        for b in (self.btn_dossiers, self.btn_favoris):
            b.setFocusPolicy(Qt.NoFocus)
            ligne.addWidget(b)
        lay.addLayout(ligne)

        # --- FAVORIS ---
        self.panel_favoris = QFrame()
        lf = QVBoxLayout(self.panel_favoris)
        lf.setContentsMargins(0, 0, 0, 0)
        lf.setSpacing(0)
        self.liste = ListeFavoris(self)
        self.liste.setStyleSheet(f"""
            QListWidget {{ background-color: #1a1a1a; color: white; border: none;
                           font-family: Verdana; font-size: 8pt; font-weight: bold; }}
            QListWidget::item {{ margin-bottom: 2px; padding: 2px 0; background-color: #2a2a2a; }}
            QListWidget::item:hover {{ background-color: {ROUGE}; color: white; }}
            QListWidget::item:selected {{ background-color: {ROUGE}; color: white; }}
        """)
        self.liste.itemDoubleClicked.connect(lambda it: self.renommer_favori(self.liste.row(it)))
        lf.addWidget(self.liste, 1)

        self.infos = QLabel("")
        self.infos.setStyleSheet(f"color: white; font-family: Verdana; font-size: 12px; font-weight: bold;"
                                 f" background-color: {ROUGE}; padding: 8px 5px;")
        self.infos.setWordWrap(True)
        self.infos.setAlignment(Qt.AlignCenter)
        lf.addWidget(self.infos)

        ligne_btn = QHBoxLayout()
        ligne_btn.setContentsMargins(0, 5, 0, 0)
        btn_ajouter = QPushButton(" Ajouter ")
        btn_ajouter.setToolTip("Ajouter un dossier aux favoris\n(astuce : on peut aussi y glisser un dossier)")
        btn_ajouter.clicked.connect(self.ajouter_favori)
        btn_renommer = QPushButton(" Renommer ")
        btn_renommer.setToolTip("Renommer le favori sélectionné (le dossier lui-même garde son nom)")
        btn_renommer.clicked.connect(lambda: self.renommer_favori(self.liste.currentRow()))
        btn_retirer = QPushButton(" Retirer ")
        btn_retirer.setToolTip("Retirer le favori sélectionné (le dossier n'est pas touché)")
        btn_retirer.clicked.connect(self.retirer_favori)
        for b in (btn_ajouter, btn_renommer, btn_retirer):
            b.setStyleSheet(STYLE_BOUTON_GRIS)
            b.setFocusPolicy(Qt.NoFocus)
            ligne_btn.addWidget(b)
        lf.addLayout(ligne_btn)
        lay.addWidget(self.panel_favoris, 1)

        # --- DOSSIERS : arborescence des disques ---
        from PySide6.QtWidgets import QFileSystemModel
        from PySide6.QtCore import QDir
        self.panel_dossiers = QFrame()
        ld = QVBoxLayout(self.panel_dossiers)
        ld.setContentsMargins(0, 0, 0, 0)
        self.modele_arbre = QFileSystemModel()
        self._icones_arbre = IconesArbre()   # gardé : le modèle ne le possède pas
        self.modele_arbre.setIconProvider(self._icones_arbre)
        self.modele_arbre.setRootPath("")
        self.modele_arbre.setFilter(QDir.AllDirs | QDir.NoDotAndDotDot | QDir.Hidden)
        self.arbre = QTreeView()
        self.arbre.setModel(self.modele_arbre)
        self.arbre.setRootIndex(self.modele_arbre.index(""))
        for col in (1, 2, 3):
            self.arbre.hideColumn(col)
        self.arbre.setHeaderHidden(True)
        self.arbre.setIconSize(QSize(20, 20))
        self.arbre.setIndentation(20)
        self.arbre.setFocusPolicy(Qt.NoFocus)
        self.arbre.setStyleSheet(f"""
            QTreeView {{ background-color: #1a1a1a; color: white; border: none;
                         font-family: Verdana; font-size: 12px; font-weight: bold; }}
            QTreeView::item {{ height: 22px; padding-left: 4px; margin-bottom: 2px;
                               background-color: #2a2a2a; }}
            QTreeView::item:hover {{ background-color: {ROUGE}; }}
            QTreeView::item:selected {{ background-color: {ROUGE}; }}
        """)
        self.arbre.clicked.connect(self._clic_arbre)
        ld.addWidget(self.arbre)
        lay.addWidget(self.panel_dossiers, 1)

        # Si une autre instance d'EXPLORATEUR modifie les favoris, on suit.
        self.surveillance = QFileSystemWatcher()
        self.surveillance.fileChanged.connect(lambda _: QTimer.singleShot(300, self.charger_favoris))
        self.charger_favoris()
        self.vue_favoris()

    # --- onglets -----------------------------------------------------------
    def vue_favoris(self):
        self.panel_dossiers.hide()
        self.panel_favoris.show()
        self.btn_favoris.setStyleSheet(STYLE_ONGLET_ACTIF)
        self.btn_dossiers.setStyleSheet(STYLE_ONGLET_INACTIF)

    def vue_dossiers(self):
        self.panel_favoris.hide()
        self.panel_dossiers.show()
        self.btn_dossiers.setStyleSheet(STYLE_ONGLET_ACTIF)
        self.btn_favoris.setStyleSheet(STYLE_ONGLET_INACTIF)
        self.suivre_dossier()

    def suivre_dossier(self):
        """Montre dans l'arbre le dossier de la fenêtre active."""
        p = self.principale.actif
        if p is None or not self.panel_dossiers.isVisible():
            return
        index = self.modele_arbre.index(p.chemin)
        if index.isValid():
            self.arbre.setCurrentIndex(index)
            self.arbre.scrollTo(index)
            self.arbre.expand(index)

    def _clic_arbre(self, index):
        chemin = self.modele_arbre.filePath(index)
        p = self.principale.actif
        if p and os.path.isdir(chemin):
            p.naviguer(chemin)
            p.activer()

    # --- favoris -----------------------------------------------------------
    def charger_favoris(self):
        self.favoris = []
        try:
            with open(FICHIER_FAVORIS, encoding="utf-8") as f:
                for ligne in f:
                    ligne = ligne.strip()
                    if not ligne:
                        continue
                    nom, _, chemin = ligne.partition("|") if "|" in ligne else (None, "", ligne)
                    chemin = normaliser(chemin)
                    self.favoris.append((nom or os.path.basename(chemin.rstrip("\\")) or chemin, chemin))
        except OSError:
            pass
        self.mettre_a_jour()
        if os.path.exists(FICHIER_FAVORIS) and FICHIER_FAVORIS not in self.surveillance.files():
            self.surveillance.addPath(FICHIER_FAVORIS)

    def sauvegarder_favoris(self):
        try:
            with open(FICHIER_FAVORIS, "w", encoding="utf-8") as f:
                for nom, chemin in self.favoris:
                    f.write(f"{nom}|{chemin}\n")
        except OSError as err:
            message(self, "Favoris", f"Enregistrement impossible :\n{err}")
        if FICHIER_FAVORIS not in self.surveillance.files():
            self.surveillance.addPath(FICHIER_FAVORIS)

    def mettre_a_jour(self):
        self.favoris.sort(key=lambda x: cle_naturelle(x[0]))
        self.liste.clear()
        for nom, chemin in self.favoris:
            item = QListWidgetItem(f" {nom} ")
            item.setToolTip(chemin)
            # Favori sur une clé USB absente (ou dossier supprimé) : grisé,
            # mais conservé — il redevient normal quand la clé revient.
            item.setForeground(QBrush(QColor("white" if os.path.isdir(chemin) else "#777777")))
            self.liste.addItem(item)

    def ouvrir_favori(self, ligne):
        if not 0 <= ligne < len(self.favoris):
            return
        _, chemin = self.favoris[ligne]
        p = self.principale.actif
        if p is None:
            return
        if not p.naviguer(chemin):
            message(self, "Favoris", f"Ce dossier n'est pas accessible :\n{chemin}")
        p.activer()

    def ajouter_chemin(self, chemin):
        chemin = normaliser(chemin)
        if any(c.lower() == chemin.lower() for _, c in self.favoris):
            return
        self.favoris.append((os.path.basename(chemin.rstrip("\\")) or chemin, chemin))
        self.sauvegarder_favoris()
        self.mettre_a_jour()

    def ajouter_favori(self):
        from PySide6.QtWidgets import QFileDialog
        depart = self.principale.actif.chemin if self.principale.actif else "C:\\"
        dossier = QFileDialog.getExistingDirectory(self.window(), "Ajouter un favori", depart)
        if dossier:
            self.ajouter_chemin(dossier)

    def retirer_favori(self):
        ligne = self.liste.currentRow()
        if 0 <= ligne < len(self.favoris):
            del self.favoris[ligne]
            self.sauvegarder_favoris()
            self.mettre_a_jour()

    def renommer_favori(self, ligne):
        if not 0 <= ligne < len(self.favoris):
            return
        nom, chemin = self.favoris[ligne]
        nouveau, ok = demander_texte(self, "Renommer le favori", "Nouveau nom :", nom)
        if ok and nouveau.strip():
            self.favoris[ligne] = (nouveau.strip(), chemin)
            self.sauvegarder_favoris()
            self.mettre_a_jour()

    # --- infos de l'élément courant de la fenêtre active ----------------------
    def maj_infos(self, panneau):
        index = panneau.vue.currentIndex()
        if not index.isValid():
            self.infos.setText("")
            return
        e = panneau.modele.entrees[index.row()]
        if e.parent:
            self.infos.setText("")
        elif e.dossier:
            date = time.strftime('%d/%m/%Y %H:%M', time.localtime(e.mtime))
            t = self.principale.tailles.get(e.chemin.lower())
            if t is None:
                taille = "taille : calcul…"
                if e.chemin.lower() not in self.principale.en_calcul:
                    self.principale.demander_taille(e.chemin)
            else:
                taille = f"{taille_lisible(t[0])} · {t[1]} fichier{'s' if t[1] > 1 else ''}"
            self.infos.setText(f"{e.nom}\n{taille}\n{date}")
        else:
            self.infos.setText(f"{e.nom}\n{taille_lisible(e.taille)} · "
                               f"{time.strftime('%d/%m/%Y %H:%M', time.localtime(e.mtime))}")


def creer_cadre_presse_papiers(principale):
    """Cadre COPIER / COUPER / COLLER de la barre du bas (25/10/2026,
    demandé) : encadré blanc et boutons rouges plats comme les macros de
    courrier (repris dans courrier, photos et navigateur). Chaque bouton
    rejoue Ctrl+C / Ctrl+X / Ctrl+V au clavier : l'effet est exactement
    celui du raccourci là où se trouvait l'utilisateur (fichiers
    sélectionnés, barre d'adresse...). Les boutons ne prennent pas le
    focus ; si le clic l'a quand même déplacé côté Windows, on le rend à
    la fenêtre qui l'avait à l'appui du bouton."""
    user32 = ctypes.WinDLL("user32")  # instance à part : argtypes sans effet ailleurs
    user32.GetFocus.restype = ctypes.c_void_p
    user32.SetFocus.argtypes = [ctypes.c_void_p]
    cadre = QFrame()
    cadre.setObjectName("cadrePressePapiers")
    cadre.setStyleSheet(
        f"QFrame#cadrePressePapiers {{ border: 1px solid white; background-color: {ROUGE}; }}")
    cadre.setFixedHeight(22)
    layout = QHBoxLayout(cadre)
    layout.setContentsMargins(3, 2, 3, 2)
    layout.setSpacing(4)
    # Bordures nommées une à une : sinon celles de STYLE_BOUTON (relief de
    # la barre du bas) s'ajouteraient à ces boutons plats.
    style_bouton = (
        f"QPushButton, QPushButton:pressed {{ background-color: {ROUGE}; color: white; border: none;"
        " border-bottom: none; border-right: none;"
        " font-family: Verdana; font-size: 11px; font-weight: bold; padding: 1px 6px; }"
        f"QPushButton:hover {{ background-color: {OR}; color: black; }}")
    focus_avant = [None]

    def _memoriser_focus():
        focus_avant[0] = user32.GetFocus()

    def _rejouer(vk):
        if focus_avant[0] and user32.GetFocus() != focus_avant[0]:
            user32.SetFocus(focus_avant[0])
        for touche, drapeau in ((0x11, 0), (vk, 0), (vk, 2), (0x11, 2)):  # 0x11 = Ctrl, 2 = relâchée
            user32.keybd_event(touche, 0, drapeau, 0)

    for libelle, vk, bulle in (("COPIER", 0x43, "Copier (Ctrl+C)"),
                               ("COUPER", 0x58, "Couper (Ctrl+X)"),
                               ("COLLER", 0x56, "Coller (Ctrl+V)"),
                               ("TOUT", 0x41, "Tout sélectionner (Ctrl+A)")):
        btn = QPushButton(libelle)
        btn.setStyleSheet(style_bouton)
        btn.setFixedHeight(16)
        btn.setToolTip(bulle)
        btn.setFocusPolicy(Qt.NoFocus)
        btn.pressed.connect(_memoriser_focus)
        btn.clicked.connect(lambda _=False, vk=vk: _rejouer(vk))
        layout.addWidget(btn)
    # RENOMMER / SUPPRIMER (25/11/2026, demandé, comme dans TEXTE) : agissent
    # sur la sélection de la fenêtre active, comme F2 et Suppr.
    for libelle, bulle, action in (("RENOMMER", "Renommer l'élément sélectionné de la fenêtre active (F2)",
                                    lambda: principale.actif and principale.actif.renommer()),
                                   ("SUPPRIMER", "Mettre à la corbeille la sélection de la fenêtre active (Suppr)",
                                    lambda: principale.actif and principale.actif.supprimer())):
        btn = QPushButton(libelle)
        btn.setStyleSheet(style_bouton)
        btn.setFixedHeight(16)
        btn.setToolTip(bulle)
        btn.setFocusPolicy(Qt.NoFocus)
        btn.clicked.connect(lambda _=False, a=action: a())
        layout.addWidget(btn)
    return cadre


# ---------------------------------------------------------------------------
# Onglets des espaces ouverts
# ---------------------------------------------------------------------------

DELAI_SURVOL_ONGLETS_MS = 150


class BarreEspaces(QTabBar):
    """Onglets des espaces ouverts (02/01/2027, demandé), repris tels quels de
    TEXTE (BarreDocuments), lui-même de TABLEUR et du NAVIGATEUR : onglets
    « élastiques » de 140 à 250 px sur une ou plusieurs lignes, grande croix
    « × », clic du milieu pour fermer, affichage au simple survol (150 ms,
    réglable au clic droit), glisser = fantôme + trou pour changer l'ordre."""

    LARGEUR_MIN_BARRE = 220
    LARGEUR_MIN_ONGLET = 140
    LARGEUR_MAX_ONGLET = 250

    def __init__(self, fen):
        super().__init__()
        self.fen = fen
        self._rects = {}
        self._nb_lignes = 1
        self._hauteur_ligne = 0
        self._en_cours = False
        self._index_survole = -1
        self._attente_survol = -1
        self._presse = None             # (index, position) du clic gauche
        self._glisse = None             # glisser en cours : index, pos, fantome, decalage, souris
        self._rects_apercu = {}
        self._rect_trou = None
        self.setMouseTracking(True)
        self.setExpanding(False)
        self.setUsesScrollButtons(False)
        self.setDrawBase(False)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._minuteur_survol = QTimer(self)
        self._minuteur_survol.setSingleShot(True)
        self._minuteur_survol.timeout.connect(self._selectionner_survol)

    # -- Disposition sur plusieurs lignes ---------------------------------

    def rafraichir_disposition(self):
        self._recalculer()
        self.updateGeometry()
        self.update()

    def _recalculer(self):
        if self._en_cours:
            return
        self._en_cours = True
        try:
            nb = self.count()
            if nb == 0:
                self._rects, self._nb_lignes = {}, 1
                self._hauteur_ligne = self.fontMetrics().height() + 16
                return
            hauteur = max(self.tabSizeHint(i).height() for i in range(nb))
            rects, y = self._disposer(list(range(nb)), hauteur)
            self._rects, self._hauteur_ligne = rects, hauteur
            self._nb_lignes = max(1, y // hauteur)
            if self._glisse is not None:
                self._calculer_apercu()
            self._placer_croix()
        finally:
            self._en_cours = False

    def _disposer(self, cles, hauteur):
        """Retour à la ligne comme le NAVIGATEUR : sur chaque ligne, les
        onglets se contractent ensemble entre LARGEUR_MIN_ONGLET et
        LARGEUR_MAX_ONGLET. Renvoie ({clé: QRect}, hauteur totale)."""
        dispo = max(self.width(), self.LARGEUR_MIN_BARRE)
        par_ligne = max(1, dispo // self.LARGEUR_MIN_ONGLET)
        rects, y, i = {}, 0, 0
        while i < len(cles):
            ligne = cles[i:i + par_ligne]
            largeur = int(round(max(self.LARGEUR_MIN_ONGLET, min(self.LARGEUR_MAX_ONGLET, dispo / len(ligne)))))
            for k, cle in enumerate(ligne):
                rects[cle] = QRect(k * largeur, y, largeur, hauteur)
            y += hauteur
            i += len(ligne)
        return rects, y

    def _rects_affiches(self):
        return self._rects_apercu if self._glisse is not None else self._rects

    def _placer_croix(self):
        rects = self._rects_affiches()
        for i in range(self.count()):
            bouton = self.tabButton(i, QTabBar.RightSide)
            if bouton is None:
                continue
            rect = rects.get(i)
            if rect is None:            # onglet glissé : c'est son fantôme qu'on voit
                bouton.move(-1000, -1000)
                continue
            taille = bouton.size()
            bouton.move(rect.right() - taille.width() - 4, rect.top() + (rect.height() - taille.height()) // 2)

    def tabAt(self, pos):
        for i, rect in self._rects.items():
            if rect.contains(pos):
                return i
        return -1

    def sizeHint(self):
        self._recalculer()
        return QSize(self.LARGEUR_MIN_BARRE, max(self._nb_lignes, 1) * (self._hauteur_ligne or 1))

    def minimumSizeHint(self):
        return QSize(self.LARGEUR_MIN_BARRE, max(self._nb_lignes, 1) * (self._hauteur_ligne or 1))

    def tabInserted(self, index):
        super().tabInserted(index)
        self.rafraichir_disposition()

    def tabRemoved(self, index):
        super().tabRemoved(index)
        self.rafraichir_disposition()

    def tabLayoutChange(self):
        super().tabLayoutChange()
        self.rafraichir_disposition()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.rafraichir_disposition()

    # -- Glisser d'un onglet : aperçu « fantôme + trou » -----------------

    def _calculer_apercu(self):
        """Les autres onglets, avec un trou à la place d'arrivée."""
        idx = self._glisse["index"]
        autres = [i for i in range(self.count()) if i != idx]
        pos = max(0, min(self._glisse["pos"], len(autres)))
        self._glisse["pos"] = pos
        cles = list(autres)
        cles.insert(pos, "trou")
        rects, _ = self._disposer(cles, self._hauteur_ligne or 1)
        self._rect_trou = rects.pop("trou", None)
        self._rects_apercu = rects

    def _commencer_glisser(self, pos):
        idx, depart = self._presse
        rect = self._rects.get(idx)
        if rect is None:
            return
        self._minuteur_survol.stop()
        self._attente_survol = -1
        self._glisse = {"index": idx, "pos": idx, "fantome": self.grab(rect),
                        "decalage": depart - rect.topLeft(), "souris": pos}
        self._calculer_apercu()
        self._placer_croix()
        self.update()

    def _suivre_glisser(self, pos):
        self._glisse["souris"] = pos
        pos = QPoint(pos.x(), max(0, min(pos.y(), self.height() - 1)))
        # Souris sur le trou : rien ne change (pas d'allers-retours)
        if self._rect_trou is None or not self._rect_trou.contains(pos):
            autres = [i for i in range(self.count()) if i != self._glisse["index"]]
            vise = next(((i, r) for i, r in self._rects_apercu.items() if r.contains(pos)), None)
            if vise is None:
                nouvelle = len(autres)
            else:
                k = autres.index(vise[0])
                nouvelle = k + 1 if pos.x() > vise[1].center().x() else k
            if nouvelle != self._glisse["pos"]:
                self._glisse["pos"] = nouvelle
                self._calculer_apercu()
                self._placer_croix()
        self.update()

    def _terminer_glisser(self):
        self._glisse = None
        self._rects_apercu = {}
        self._rect_trou = None
        self._placer_croix()
        self.update()

    # -- Dessin -------------------------------------------------------------

    def paintEvent(self, ev):
        from PySide6.QtWidgets import QStylePainter, QStyleOptionTab
        self._placer_croix()
        p = QStylePainter(self)
        rects = self._rects_affiches()
        for i in range(self.count()):
            rect = rects.get(i)
            if rect is None:
                continue
            option = QStyleOptionTab()
            self.initStyleOption(option, i)
            option.rect = rect
            if i == self._index_survole and self._glisse is None:
                option.state |= QStyle.State_MouseOver
            else:
                option.state &= ~QStyle.State_MouseOver
            p.drawControl(QStyle.CE_TabBarTabShape, option)
            gauche = rect.left() + 8
            croix = self.tabButton(i, QTabBar.RightSide)
            droite = croix.geometry().left() - 2 if croix is not None else rect.right() - 8
            if droite > gauche:
                p.setPen(QColor("black") if i == self.currentIndex() else QColor("#cccccc"))
                texte = self.tabText(i)
                zone = QRect(gauche, rect.top(), max(0, droite - gauche), rect.height())
                p.drawText(zone, Qt.AlignVCenter | Qt.AlignLeft,
                           p.fontMetrics().elidedText(texte, Qt.ElideRight, zone.width()))
        if self._nb_lignes > 1 and self._hauteur_ligne:
            stylo = QPen(QColor(ROUGE))
            stylo.setWidth(4)
            p.setPen(stylo)
            for ligne in range(1, self._nb_lignes):
                p.drawLine(0, ligne * self._hauteur_ligne, self.width(), ligne * self._hauteur_ligne)
        if self._glisse is not None:
            # Le trou d'arrivée bordé de pointillés or, puis le fantôme sous la souris
            if self._rect_trou is not None:
                stylo = QPen(QColor(OR))
                stylo.setWidth(2)
                stylo.setStyle(Qt.DashLine)
                p.setPen(stylo)
                p.setBrush(Qt.NoBrush)
                p.drawRect(self._rect_trou.adjusted(2, 3, -3, -4))
            fantome = self._glisse["fantome"]
            taille = fantome.deviceIndependentSize()
            coin = self._glisse["souris"] - self._glisse["decalage"]
            x = int(max(-taille.width() / 2, min(coin.x(), self.width() - taille.width() / 2)))
            y = int(max(0, min(coin.y(), self.height() - taille.height())))
            p.setOpacity(0.8)
            p.drawPixmap(x, y, fantome)
            p.setOpacity(1.0)

    # -- Souris -------------------------------------------------------------

    def _selectionner_survol(self):
        index, self._attente_survol = self._attente_survol, -1
        if index != -1 and self.tabAt(self.mapFromGlobal(QCursor.pos())) == index and index != self.currentIndex():
            self.setCurrentIndex(index)

    def leaveEvent(self, ev):
        self._minuteur_survol.stop()
        self._attente_survol = -1
        if self._index_survole != -1:
            self._index_survole = -1
            self.update()
        super().leaveEvent(ev)

    def mouseMoveEvent(self, ev):
        pos = ev.position().toPoint()
        if self._presse is not None and ev.buttons() & Qt.LeftButton and self.count() > 1:
            if self._glisse is None and (pos - self._presse[1]).manhattanLength() > QApplication.startDragDistance():
                self._commencer_glisser(pos)
            if self._glisse is not None:
                self._suivre_glisser(pos)
                ev.accept()
                return
        index = self.tabAt(pos)
        if index != self._index_survole:
            self._index_survole = index
            self.update()
        if self.fen.survol_onglets and index != -1 and index != self.currentIndex() and self._presse is None:
            if index != self._attente_survol:
                self._attente_survol = index
                self._minuteur_survol.start(DELAI_SURVOL_ONGLETS_MS)
        else:
            self._minuteur_survol.stop()
            self._attente_survol = -1
        ev.accept()

    def mousePressEvent(self, ev):
        index = self.tabAt(ev.position().toPoint())
        if ev.button() == Qt.MiddleButton:
            if index != -1:
                self.fen.fermer_onglet(index)
            else:
                self.fen.nouvel_onglet()
            return
        if ev.button() == Qt.LeftButton and index != -1:
            self.setCurrentIndex(index)
            self._presse = (index, ev.position().toPoint())
        ev.accept()

    def mouseReleaseEvent(self, ev):
        g, self._presse = self._glisse, None
        if g is not None:
            self._terminer_glisser()
            # Relâché dans la barre (avec une marge de 25 px dessus et dessous) :
            # « pos » est la place parmi les autres onglets, donc l'indice final
            if self.rect().adjusted(0, -25, 0, 25).contains(ev.position().toPoint()) and g["pos"] != g["index"]:
                self.fen.deplacer_onglet(g["index"], g["pos"])
        ev.accept()

    def contextMenuEvent(self, ev):
        index = self.tabAt(ev.pos())
        menu = QMenu(self)
        action = menu.addAction("Afficher un onglet au simple survol de la souris")
        action.setCheckable(True)
        action.setChecked(self.fen.survol_onglets)
        action.toggled.connect(self.fen.regler_survol_onglets)
        menu.addSeparator()
        menu.addAction("Nouvel onglet", self.fen.nouvel_onglet)
        if index != -1:
            menu.addAction("Fermer cet onglet", lambda: self.fen.fermer_onglet(index))
            if self.count() > 1:
                menu.addAction("Fermer les autres onglets", lambda: self.fen.fermer_autres_onglets(index))
        menu.exec(ev.globalPos())


class EspaceOuvert:
    """Un onglet : un espace de travail ouvert, avec ses propres fenêtres.
    Les onglets rouverts au démarrage gardent leur état dans « attente » et ne
    lisent leurs dossiers qu'au premier affichage (démarrage rapide)."""

    def __init__(self, nom="", attente=None):
        self.nom = nom              # nom de l'espace enregistré, ou "" (sans nom)
        self.attente = attente
        self.panneaux = []
        self.actif = None
        self.agrandi = None         # fenêtre agrandie (seule affichée), sinon None
        self.page = QWidget()
        self.lay_grille = QVBoxLayout(self.page)
        self.lay_grille.setContentsMargins(0, 0, 0, 0)
        self.grille = QSplitter(Qt.Vertical)
        self.lay_grille.addWidget(self.grille)

    def etat(self):
        if self.attente is not None:
            return self.attente
        return {"fenetres": [p.etat() for p in self.panneaux],
                "active": self.panneaux.index(self.actif) if self.actif in self.panneaux else 0,
                "agrandi": self.panneaux.index(self.agrandi) if self.agrandi in self.panneaux else -1}

    def dossiers(self):
        if self.attente is not None:
            return [f.get("chemin", "") for f in self.attente.get("fenetres") or []]
        return [p.chemin for p in self.panneaux]

    def libelle(self):
        """Nom de l'espace ; sans nom : le dossier de la fenêtre active."""
        if self.nom:
            return self.nom
        dossiers = self.dossiers()
        if self.attente is not None:
            i = self.attente.get("active", 0)
        else:
            i = self.panneaux.index(self.actif) if self.actif in self.panneaux else 0
        chemin = dossiers[i] if 0 <= i < len(dossiers) else ""
        return os.path.basename(chemin.rstrip("\\")) or chemin or "SANS NOM"


def _de_l_onglet(attribut):
    """Attribut de Principale qui est toujours celui de l'onglet affiché."""
    return property(lambda self: getattr(self.onglet, attribut),
                    lambda self, valeur: setattr(self.onglet, attribut, valeur))


# ---------------------------------------------------------------------------
# Fenêtre principale
# ---------------------------------------------------------------------------

class Principale(QMainWindow):
    # Tout le reste du programme travaille sur l'onglet affiché sans s'en soucier.
    panneaux = _de_l_onglet("panneaux")
    actif = _de_l_onglet("actif")
    agrandi = _de_l_onglet("agrandi")
    grille = _de_l_onglet("grille")
    lay_grille = _de_l_onglet("lay_grille")
    espace_courant = _de_l_onglet("nom")

    def __init__(self):
        super().__init__()
        self.setWindowTitle("EXPLORATEUR ADRIEN")
        self.theme = "blanc"
        self.onglet = EspaceOuvert()     # onglet affiché
        self.onglets = [self.onglet]     # tous les espaces ouverts
        self.survol_onglets = True
        self.operations = []
        self.lecteurs = lecteurs_presents()
        self.tailles = {}            # chemin de dossier (minuscules) -> (taille, nb fichiers, nb dossiers)
        self.en_calcul = set()
        self.calculs = []
        self.dezips = []             # extractions 7-Zip en cours
        self.archives_origine = {}   # chemin extrait d'une archive protégée (minuscules) -> archive
        self._calcul_info = None
        self._taille_demandee = None
        self.minuterie_taille = QTimer(self)
        self.minuterie_taille.setSingleShot(True)
        self.minuterie_taille.setInterval(250)
        self.minuterie_taille.timeout.connect(self._lancer_calcul_info)
        self.vignettes = GestionVignettes(self)

        central = QWidget()
        self.setCentralWidget(central)
        self.lay_central = QVBoxLayout(central)
        self.lay_central.setContentsMargins(0, 0, 0, 0)
        self.lay_central.setSpacing(0)

        # --- barre d'outils du haut ---
        self.barre_haut = QFrame()
        lh = QHBoxLayout(self.barre_haut)
        lh.setContentsMargins(4, 4, 4, 4)
        lh.setSpacing(4)
        self.btn_nouvelle = QPushButton("+ FENÊTRE")
        self.btn_nouvelle.setToolTip("Nouvelle fenêtre (Ctrl+T)")
        self.btn_nouvelle.clicked.connect(self.nouvelle_fenetre)
        self.btn_dossier = QPushButton("NOUVEAU DOSSIER")
        self.btn_dossier.setToolTip("Nouveau dossier dans la fenêtre active (F7)")
        self.btn_dossier.clicked.connect(lambda: self.actif and self.actif.nouveau_dossier())
        self.btn_vignettes = QPushButton("VIGNETTES")
        self.btn_vignettes.setToolTip("Liste ↔ vignettes dans la fenêtre active (F4)")
        self.btn_vignettes.clicked.connect(self.basculer_vignettes)
        self.btn_plein_ecran = QPushButton("PLEIN ÉCRAN")
        self.btn_plein_ecran.setToolTip("Voir les images du dossier en plein écran (F3)\n"
                                        "Flèches / molette : défiler · Échap : revenir")
        self.btn_plein_ecran.clicked.connect(self.plein_ecran)
        self.btn_tailles = QPushButton("TAILLES")
        self.btn_tailles.setToolTip("Calculer la taille de TOUS les dossiers de la fenêtre active (F6)\n"
                                    "(la taille du dossier sélectionné s'affiche aussi dans l'encadré rouge à gauche)")
        self.btn_tailles.clicked.connect(self.calculer_tailles)
        self.btn_sauvegarde = QPushButton("SAUVEGARDE")
        self.btn_sauvegarde.setToolTip("Copier A → B : plus récent copié, absent de A supprimé de B\n"
                                       "(robocopy, avec simulation et confirmation)")
        self.btn_sauvegarde.clicked.connect(self.ouvrir_sauvegarde)
        self.fenetre_sauvegarde = None
        self.btn_recherche = QPushButton("RECHERCHE")
        self.btn_recherche.setToolTip("Rechercher dans tous les disques, façon Everything (Ctrl+F) :\n"
                                      "dans les NOMS, ou dans le CONTENU des documents (PDF, Word, mails…)")
        self.btn_recherche.clicked.connect(lambda: self.ouvrir_recherche())
        self.moteur = recherche.Moteur(os.path.join(dossier_donnees(), "INDEX"))
        self.contenu = contenu.Recherche(os.path.join(dossier_donnees(), "INDEX"))
        self.fenetre_recherche = None
        # Lecture du texte des documents de tout le PC (09/12/2026) : un
        # processus à part, en arrière-plan, lancé 20 s après l'ouverture puis
        # vérifié chaque minute (si l'EXPLORATEUR qui l'a lancé se ferme, un
        # autre encore ouvert prend le relais).
        self.minuterie_indexeur = QTimer(self)
        self.minuterie_indexeur.setInterval(60_000)
        self.minuterie_indexeur.timeout.connect(self._lancer_indexeur_contenu)
        QTimer.singleShot(20_000, self._lancer_indexeur_contenu)
        QTimer.singleShot(20_000, self.minuterie_indexeur.start)
        self.btn_ranger = QPushButton("RANGER")
        self.btn_ranger.setToolTip("Remet toutes les fenêtres à la même taille, sans changer leur ordre (Ctrl+R)")
        self.btn_ranger.clicked.connect(self.ranger)
        self.btn_theme = QPushButton()
        self.btn_theme.clicked.connect(self.basculer_theme)
        # Ordre choisi par l'utilisateur (05/10/2026).
        for b in (self.btn_theme, self.btn_nouvelle, self.btn_tailles, self.btn_ranger, self.btn_sauvegarde,
                  self.btn_recherche, self.btn_plein_ecran, self.btn_vignettes, self.btn_dossier):
            lh.addWidget(b)
        lh.addStretch(1)
        self.zone_lecteurs = QHBoxLayout()
        self.zone_lecteurs.setSpacing(3)
        lh.addLayout(self.zone_lecteurs)
        self.lay_central.addWidget(self.barre_haut)

        # --- onglets des espaces ouverts (comme TEXTE, TABLEUR, NAVIGATEUR) ---
        self.cadre_onglets = QFrame()
        self.cadre_onglets.setObjectName("cadreOnglets")
        vo = QVBoxLayout(self.cadre_onglets)
        vo.setContentsMargins(0, 0, 0, 4)
        vo.setSpacing(0)
        self.barre_onglets = BarreEspaces(self)
        self.barre_onglets.setFocusPolicy(Qt.NoFocus)
        police_onglets = QFont("Verdana", 9)
        police_onglets.setBold(True)
        self.barre_onglets.setFont(police_onglets)
        self.barre_onglets.currentChanged.connect(self._onglet_choisi)
        btn_plus = QPushButton("+")
        btn_plus.setObjectName("plusOnglet")
        btn_plus.setFixedSize(36, 28)
        btn_plus.setFocusPolicy(Qt.NoFocus)
        btn_plus.setToolTip("Nouvel onglet (ou clic du milieu dans le vide de la barre)")
        btn_plus.clicked.connect(lambda: self.nouvel_onglet())
        ligne_onglets = QHBoxLayout()
        ligne_onglets.setContentsMargins(0, 0, 0, 0)
        ligne_onglets.setSpacing(0)
        ligne_onglets.addWidget(self.barre_onglets, 1)
        ligne_onglets.addWidget(btn_plus, 0, Qt.AlignTop)
        for haut in (True, False):
            trait = QFrame()
            trait.setObjectName("traitOnglets")
            trait.setFixedHeight(4)
            vo.addWidget(trait)
            if haut:
                vo.addLayout(ligne_onglets)
        self.lay_central.addWidget(self.cadre_onglets)

        # --- bandeau DOSSIERS / FAVORIS à gauche + zone des fenêtres ---
        self.lateral = PanneauLateral(self)
        # Une page par onglet, une seule visible (pas de QStackedWidget : il
        # imposerait à tous la taille minimale de l'espace le plus chargé).
        conteneur = QWidget()
        self.zone_pages = conteneur
        self.lay_pages = QVBoxLayout(conteneur)
        self.lay_pages.setContentsMargins(0, 0, 0, 0)
        self.lay_pages.addWidget(self.onglet.page)
        self.separation = QSplitter(Qt.Horizontal)
        self.separation.setHandleWidth(4)
        self.separation.setChildrenCollapsible(False)
        self.separation.addWidget(self.lateral)
        self.separation.addWidget(conteneur)
        self.separation.setStretchFactor(1, 1)
        self.separation.setSizes([220, 2000])
        self.lay_central.addWidget(self.separation, 1)

        # --- barre du bas : espaces de travail ---
        self.barre_bas = QFrame()
        # Boutons d'espaces : ils passent à la ligne si l'écran est étroit
        # (portable) ; ENREGISTRER L'ESPACE reste à droite.
        # Écran trop étroit pour tout mettre sur une ligne : le cadre COPIER…
        # SUPPRIMER passe sur une ligne au-dessus, au centre (25/11/2026,
        # demandé, comme dans TEXTE) ; voir _placer_cadre_pp.
        vb = QVBoxLayout(self.barre_bas)
        vb.setContentsMargins(4, 4, 4, 4)
        vb.setSpacing(4)
        self.ligne_pp = QWidget()
        self.ligne_pp_lay = QHBoxLayout(self.ligne_pp)
        self.ligne_pp_lay.setContentsMargins(0, 0, 0, 0)
        self.ligne_pp_lay.addStretch(1)
        self.ligne_pp_lay.addStretch(1)
        self.ligne_pp.hide()
        vb.addWidget(self.ligne_pp)
        rangee = QWidget()
        vb.addWidget(rangee)
        lay_bas = QHBoxLayout(rangee)
        lay_bas.setContentsMargins(0, 0, 0, 0)
        lay_bas.setSpacing(4)
        self.rangee_bas = lay_bas
        zone_espaces = QWidget()
        self.zone_espaces = zone_espaces
        self.lay_espaces = DispositionFluide(zone_espaces)
        self.lay_espaces.setContentsMargins(0, 0, 0, 0)
        politique = zone_espaces.sizePolicy()
        politique.setHeightForWidth(True)
        politique.setHorizontalPolicy(QSizePolicy.Ignored)
        zone_espaces.setSizePolicy(politique)
        lay_bas.addWidget(zone_espaces, 1)
        # COPIER… SUPPRIMER au centre (25/10/2026, demandé) : les espaces à
        # gauche et ENREGISTRER / FERMER à droite sont dans deux zones dont
        # _placer_cadre_pp règle l'étirement pour centrer le cadre sur toute
        # la barre, ou l'en approcher au plus près sans rogner de bouton.
        self.cadre_pp = creer_cadre_presse_papiers(self)
        lay_bas.addWidget(self.cadre_pp, 0, Qt.AlignTop)
        zone_droite = QWidget()
        self.zone_droite_bas = zone_droite
        lay_droite = QHBoxLayout(zone_droite)
        lay_droite.setContentsMargins(0, 0, 0, 0)
        lay_droite.setSpacing(0)
        lay_droite.addStretch(1)
        lay_bas.addWidget(zone_droite, 1)
        self.btn_enregistrer_espace = QPushButton("ENREGISTRER L'ESPACE")
        self.btn_enregistrer_espace.setToolTip("Enregistrer les fenêtres actuelles comme espace de travail (Ctrl+S)")
        self.btn_enregistrer_espace.clicked.connect(self.enregistrer_espace)
        lay_droite.addWidget(self.btn_enregistrer_espace, 0, Qt.AlignTop)
        # FERMER tout à droite (25/10/2026, demandé, comme dans la fenêtre
        # PDF) : même effet que la croix de la fenêtre.
        btn_fermer_bas = QPushButton("FERMER")
        btn_fermer_bas.setToolTip("Fermer EXPLORATEUR")
        btn_fermer_bas.setFocusPolicy(Qt.NoFocus)
        btn_fermer_bas.clicked.connect(self.close)
        lay_droite.addSpacing(10)
        lay_droite.addWidget(btn_fermer_bas, 0, Qt.AlignTop)
        self.lay_central.addWidget(self.barre_bas)
        self.barre_bas.installEventFilter(self)

        # --- raccourcis globaux ---
        for touche, action in (("F1", self.mode_emploi),
                               ("F7", lambda: self.actif and self.actif.nouveau_dossier()),
                               ("F3", self.plein_ecran),
                               ("F4", self.basculer_vignettes),
                               ("F6", self.calculer_tailles),
                               ("F5", lambda: self.actif and self.actif.relire()),
                               ("Ctrl+T", self.nouvelle_fenetre),
                               ("Ctrl+W", lambda: self.actif and self.fermer_fenetre(self.actif)),
                               ("Ctrl+R", self.ranger),
                               ("Ctrl+Shift+Left", lambda: self.deplacer_actif(-1)),
                               ("Ctrl+Shift+Right", lambda: self.deplacer_actif(1)),
                               ("Ctrl+S", self.enregistrer_espace),
                               ("Ctrl+Tab", lambda: self.onglet_voisin(1)),
                               ("Ctrl+Shift+Tab", lambda: self.onglet_voisin(-1)),
                               ("Alt+Return", lambda: self.actif and self.actif.proprietes()),
                               ("Ctrl+F", lambda: self.ouvrir_recherche())):
            QShortcut(QKeySequence(touche), self, activated=action)

        QApplication.instance().focusChanged.connect(self._focus_change)

        # Disques : on regarde toutes les 1,5 s si une clé USB est arrivée/partie.
        self.minuterie_lecteurs = QTimer(self)
        self.minuterie_lecteurs.timeout.connect(self.maj_lecteurs)
        self.minuterie_lecteurs.start(1500)

        os.makedirs(DOSSIER_ESPACES, exist_ok=True)
        # Plusieurs EXPLORATEUR peuvent tourner en même temps : si l'un
        # enregistre/renomme/supprime un espace, la barre du bas des autres suit.
        self.surveillance_espaces = QFileSystemWatcher([DOSSIER_ESPACES])
        self.surveillance_espaces.directoryChanged.connect(
            lambda _: QTimer.singleShot(300, self.maj_espaces))
        self.charger_session()
        self.appliquer_theme()
        self.maj_lecteurs(forcer=True)
        self.maj_espaces()

    # --- thème -------------------------------------------------------------
    def appliquer_theme(self):
        t = THEMES[self.theme]
        self.setStyleSheet(f"QMainWindow, QWidget#central {{ background-color: {t['fond_appli']}; }}"
                           f"QSplitter::handle {{ background-color: {t['fond_appli']}; }}")
        for barre in (self.barre_haut, self.barre_bas):
            barre.setStyleSheet(f"QFrame {{ background-color: {t['fond_appli']}; }}" + STYLE_BOUTON)
        self.cadre_onglets.setStyleSheet(f"""
            QFrame#cadreOnglets {{ background-color: {t['fond_appli']}; }}
            QFrame#traitOnglets {{ background-color: {ROUGE}; }}
            QTabBar::tab {{ background-color: #3a3a3a; color: #cccccc; padding: 2px 14px;
                font-family: Verdana; font-size: 9px; font-weight: bold;
                border: none; border-right: 4px solid {ROUGE}; margin-right: 2px; }}
            QTabBar::tab:selected {{ background-color: {OR}; color: black; }}
            QTabBar::tab:hover:!selected {{ background-color: #4a4a4a; }}
            QPushButton#plusOnglet {{ background-color: #3a3a3a; color: white; border: none; padding: 0px;
                font-family: Verdana; font-size: 20px; font-weight: bold; }}
            QPushButton#plusOnglet:hover {{ background-color: {OR}; color: black; }}""")
        self.btn_theme.setText("THÈME")
        self.btn_theme.setToolTip("Basculer entre listes blanches et listes sombres")
        for p in self.tous_panneaux():
            p.appliquer_theme()
            p.vue.viewport().update()
        if self.fenetre_recherche is not None:
            self.fenetre_recherche.appliquer_style(self._styles_recherche())
        if self.fenetre_sauvegarde is not None:
            self.fenetre_sauvegarde.appliquer_style(self._styles_sauvegarde())
        self.maj_espaces()

    # --- recherche -----------------------------------------------------------
    def _styles_recherche(self):
        t = THEMES[self.theme]
        return {
            "taille_lisible": taille_lisible,
            "fenetre": f"FenetreRecherche, FenetreSauvegarde {{ background-color: {t['fond_appli']}; }}",
            "champ": (f"QLineEdit {{ background-color: {t['saisie_fond']}; color: {t['saisie_texte']};"
                      " font-family: Verdana; font-size: 12px; border: 1px solid #888; padding: 3px; }"),
            "liste": f"""
                QTreeView {{ background-color: {t['fond_liste']}; color: {t['texte']}; border: none; }}
                QTreeView::item {{ height: 17px; margin-bottom: 2px; background-color: {t['fond_ligne']}; }}
                QTreeView::item:selected:active {{ background-color: {SELECTION}; color: black; }}
                QTreeView::item:selected:!active {{ background-color: {t['sel_inactive']}; color: {t['texte']}; }}
                QHeaderView::section {{ background-color: {t['entete_fond']}; color: {t['entete_texte']};
                                        border: none; border-right: 1px solid #999; padding: 2px 4px;
                                        font-family: Verdana; font-size: 11px; }}""",
            "statut": (f"background-color: {t['statut_fond']}; color: {t['statut_texte']};"
                       " font-family: Verdana; font-size: 10px; padding: 2px 4px;"),
            "bouton": STYLE_BOUTON,
            "bouton_or": STYLE_BOUTON_OR,
            "apercu": (f"QPlainTextEdit {{ background-color: {t['fond_liste']}; color: {t['texte']};"
                       " border: none; border-left: 1px solid #888; font-family: Verdana; font-size: 12px; }"),
            "surligne": SELECTION,
            "surligne_courant": OR,
            "texte": t["texte"],
            "titre_fond": ROUGE,
            "titre_fond_actif": OR,
        }

    def _lancer_indexeur_contenu(self):
        contenu.lancer_indexeur(dossier_app(), os.path.join(dossier_donnees(), "INDEX"))

    def _styles_sauvegarde(self):
        t = THEMES[self.theme]
        st = self._styles_recherche()
        st["liste"] = f"""
            QTreeWidget {{ background-color: {t['fond_liste']}; color: {t['texte']}; border: none;
                           font-family: Verdana; font-size: 11px; }}
            QTreeWidget::item {{ height: 20px; margin-bottom: 2px; background-color: {t['fond_ligne']}; }}
            QTreeWidget::item:selected {{ background-color: {ROUGE}; color: white; }}
            QHeaderView::section {{ background-color: {t['entete_fond']}; color: {t['entete_texte']};
                                    border: none; border-right: 1px solid #999; padding: 2px 4px;
                                    font-family: Verdana; font-size: 11px; }}"""
        st["detail"] = f"background-color: {t['fond_liste']}; color: {t['texte']}; border: none;"
        st["resume"] = (f"background-color: {ROUGE}; color: white; font-family: Verdana; font-size: 12px;"
                        " font-weight: bold; padding: 6px;")
        st["dialogue"] = (f"QDialog {{ background-color: {t['fond_appli']}; }} QLabel {{ color: {t['texte']};"
                          " font-family: Verdana; }")
        return st

    def mode_emploi(self):
        """F1 : mode d'emploi (page HTML à côté du programme)."""
        for d in (dossier_app(), os.path.join(dossier_app(), "BUILD_DIFFUSION")):
            chemin = os.path.join(d, "MODE D'EMPLOI.html")
            if os.path.exists(chemin):
                os.startfile(chemin)
                return
        message(self, "Mode d'emploi", f"« MODE D'EMPLOI.html » est introuvable dans :\n{dossier_app()}")

    def a_propos(self):
        """Version du programme (31/12/2026)."""
        t = THEMES[self.theme]
        d = QDialog(self)
        d.setWindowTitle(f"À propos d'{NOM_APPLI}")
        d.setStyleSheet(f"QDialog {{ background-color: {t['fond_appli']}; }}"
                        f" QLabel {{ color: {t['texte']}; font-family: Verdana; font-size: 12px; }}"
                        + STYLE_BOUTON)
        lay = QVBoxLayout(d)
        lay.setContentsMargins(16, 16, 16, 10)
        lay.setSpacing(14)
        haut = QHBoxLayout()
        haut.setSpacing(16)
        image = QLabel()
        image.setPixmap(self.windowIcon().pixmap(64, 64))
        haut.addWidget(image, 0, Qt.AlignTop)
        texte = QLabel(f"<b>{NOM_APPLI}</b> — version {VERSION}<br><br>"
                       "Explorateur de fichiers à 1 – 12 fenêtres.<br><br>"
                       "Une idée d'évolution, un problème ? Écrivez-moi :<br>"
                       "<a href='mailto:adrienmel@gmail.com'>adrienmel@gmail.com</a><br><br>"
                       "Copyright Stéphane Grannec-Besson<br>"
                       "Licence PolyForm Noncommercial 1.0.0 (usage commercial interdit)<br><br>"
                       "Archives : 7-Zip, Copyright Igor Pavlov (GNU LGPL), www.7-zip.org")
        texte.setTextFormat(Qt.RichText)
        texte.setOpenExternalLinks(True)
        haut.addWidget(texte, 1)
        lay.addLayout(haut)
        bas = QHBoxLayout()
        btn_aide = QPushButton("MODE D'EMPLOI")
        btn_aide.clicked.connect(self.mode_emploi)
        bas.addWidget(btn_aide)
        bas.addStretch(1)
        btn_fermer = QPushButton("FERMER")
        btn_fermer.setDefault(True)
        btn_fermer.clicked.connect(d.accept)
        bas.addWidget(btn_fermer)
        lay.addLayout(bas)
        d.exec()

    def ouvrir_sauvegarde(self):
        if self.fenetre_sauvegarde is None:
            self.fenetre_sauvegarde = sauvegarde.FenetreSauvegarde(self, dossier_donnees(), self._styles_sauvegarde())
        self.fenetre_sauvegarde.show()
        self.fenetre_sauvegarde.raise_()
        self.fenetre_sauvegarde.activateWindow()

    def ouvrir_recherche(self, texte=None):
        if self.fenetre_recherche is None:
            self.fenetre_recherche = recherche.FenetreRecherche(self, self.moteur, self._styles_recherche(),
                                                                self.contenu)
        self.fenetre_recherche.ouvrir(texte)

    def montrer_chemin(self, chemin, est_dossier, nouvelle_fenetre=False):
        """Résultat de recherche choisi : le dossier s'ouvre dans la fenêtre
        active (ou une nouvelle) ; pour un fichier, son dossier, fichier sélectionné."""
        if nouvelle_fenetre or self.actif is None:
            self.nouvelle_fenetre()
        p = self.actif
        if p is None:
            return
        if est_dossier:
            ok = p.naviguer(chemin)
        else:
            ok = p.naviguer(os.path.dirname(chemin), selectionner=os.path.basename(chemin))
        if not ok:
            message(self, "Recherche", f"Cet élément n'existe plus :\n{chemin}")
            return
        if self.agrandi is not None and self.agrandi is not p:
            self.agrandi = None
            self.disposer()
        self.activateWindow()
        self.raise_()
        p.activer()

    def basculer_theme(self):
        self.theme = "sombre" if self.theme == "blanc" else "blanc"
        self.appliquer_theme()

    # --- fenêtres ----------------------------------------------------------
    def _focus_change(self, ancien, nouveau):
        w = nouveau
        while w is not None and not isinstance(w, Panneau):
            w = w.parentWidget()
        if w is not None and w in self.panneaux:
            self.definir_actif(w)

    def definir_actif(self, panneau):
        self.actif = panneau
        for p in self.panneaux:
            p.definir_actif(p is panneau)
        self.fenetre_a_change(panneau)

    def maj_titre(self):
        """Titre = nom de l'espace EN TÊTE (c'est le début du bouton de la barre
        des tâches), puis le chemin complet de la fenêtre active."""
        nom = self.espace_courant or "EXPLORATEUR"
        chemin = self.actif.chemin if self.actif is not None and self.actif in self.panneaux else ""
        self.setWindowTitle(f"{nom}   —   {chemin}" if chemin else nom)
        self._maj_onglets()

    def fenetre_a_change(self, panneau):
        if panneau is self.actif:
            self.maj_titre()
            if hasattr(self, "lateral"):
                self.lateral.suivre_dossier()
                self.lateral.maj_infos(panneau)

    def basculer_vignettes(self):
        if self.actif:
            self.actif.basculer_vignettes()

    # --- taille des dossiers (à la demande) -----------------------------------
    def calculer_tailles(self):
        p = self.actif
        if p is None:
            return
        dossiers = [e.chemin for e in p.modele.entrees if e.dossier and not e.parent and not e.lecteur]
        if dossiers:
            self._lancer_calcul(dossiers)

    def demander_taille(self, chemin):
        """Taille du dossier sélectionné, pour l'encadré du bandeau : on attend
        que le curseur se pose (250 ms) pour ne pas calculer chaque dossier
        survolé au clavier."""
        self._taille_demandee = chemin
        self.minuterie_taille.start()

    def _lancer_calcul_info(self):
        if self._calcul_info is not None:
            self._calcul_info.annule = True
        if self._taille_demandee:
            self._calcul_info = self._lancer_calcul([self._taille_demandee])

    def _lancer_calcul(self, chemins):
        th = CalculTaille(chemins)
        th.resultat.connect(self._taille_calculee)
        th.finished.connect(lambda t=th: self._calcul_fini(t))
        for c in chemins:
            self.en_calcul.add(c.lower())
            self._rafraichir_dossier(c)
        self.calculs.append(th)
        th.start()
        return th

    def _taille_calculee(self, chemin, taille, nb_fichiers, nb_dossiers):
        self.tailles[chemin.lower()] = (taille, nb_fichiers, nb_dossiers)
        self.en_calcul.discard(chemin.lower())
        self._rafraichir_dossier(chemin)

    def _calcul_fini(self, th):
        for c in th.chemins:
            if c.lower() in self.en_calcul and c.lower() not in self.tailles:
                self.en_calcul.discard(c.lower())
                self._rafraichir_dossier(c)
        if th in self.calculs:
            self.calculs.remove(th)
        if th is self._calcul_info:
            self._calcul_info = None
        th.deleteLater()

    def _rafraichir_dossier(self, chemin):
        parent = normaliser(os.path.dirname(chemin.rstrip("\\"))).lower()
        for p in self.tous_panneaux():
            if p.chemin.lower() == parent:
                ligne = p.modele.ligne_de(os.path.basename(chemin.rstrip("\\")))
                if ligne >= 0:
                    i = p.modele.index(ligne, 2)
                    p.modele.dataChanged.emit(i, i)
                    p.maj_statut()
        a = self.actif
        if a is not None:
            i = a.vue.currentIndex()
            if i.isValid() and a.modele.entrees[i.row()].chemin.lower() == chemin.lower():
                self.lateral.maj_infos(a)

    def plein_ecran(self):
        p = self.actif
        if p is None:
            return
        images = p.images()
        if not images:
            message(self, "Plein écran", "Aucune image dans ce dossier.", QMessageBox.Information)
            return
        index = p.vue.currentIndex()
        courant = p.modele.entrees[index.row()] if index.isValid() else None
        depart = images.index(courant) if courant in images else 0
        self._visionneuse = VisionneusePleinEcran(p, [e.chemin for e in images], depart)

    def ajouter_fenetre(self, etat, position=None):
        p = Panneau(self, etat)
        if position is None:
            self.panneaux.append(p)
        else:
            self.panneaux.insert(position, p)
        return p

    def nouvelle_fenetre(self):
        if len(self.panneaux) >= MAX_FENETRES:
            message(self, "Fenêtres", f"{MAX_FENETRES} fenêtres au maximum.", QMessageBox.Information)
            return
        chemin = self.actif.chemin if self.actif else "C:\\"
        pos = self.panneaux.index(self.actif) + 1 if self.actif else None
        self.agrandi = None
        p = self.ajouter_fenetre({"chemin": chemin}, position=pos)
        self.disposer()
        p.activer()

    def fermer_fenetre(self, panneau):
        if len(self.panneaux) <= 1:
            return
        if self.agrandi is panneau:
            self.agrandi = None
        self.panneaux.remove(panneau)
        panneau.setParent(None)
        panneau.deleteLater()
        self.disposer()
        self.visibles()[0].activer()

    def fenetre_suivante(self, sens):
        visibles = self.visibles()
        if self.actif in visibles:
            visibles[(visibles.index(self.actif) + sens) % len(visibles)].activer()

    def visibles(self):
        if self.agrandi in self.panneaux:
            return [self.agrandi]
        return [p for p in self.panneaux if not p.reduit]

    def reduire(self, panneau):
        if self.agrandi is panneau:
            self.agrandi = None
        if len([p for p in self.panneaux if not p.reduit and p is not panneau]) == 0:
            message(self, "Réduire", "Il faut garder au moins une fenêtre affichée.", QMessageBox.Information)
            return
        panneau.reduit = True
        self.disposer()
        self.visibles()[0].activer()

    def restaurer(self, panneau):
        panneau.reduit = False
        self.agrandi = None
        self.disposer()
        panneau.activer()

    def basculer_agrandi(self, panneau):
        self.agrandi = None if self.agrandi is panneau else panneau
        self.disposer()
        panneau.activer()

    def deplacer_actif(self, sens):
        if self.actif not in self.panneaux:
            return
        i = self.panneaux.index(self.actif)
        j = i + sens
        if 0 <= j < len(self.panneaux):
            self.panneaux[i], self.panneaux[j] = self.panneaux[j], self.panneaux[i]
            self.disposer()
            self.actif.activer()

    def echanger(self, ident_source, cible):
        source = next((p for p in self.panneaux if id(p) == ident_source), None)
        if source is None or source is cible:
            return
        i, j = self.panneaux.index(source), self.panneaux.index(cible)
        self.panneaux[i], self.panneaux[j] = self.panneaux[j], self.panneaux[i]
        self.disposer()
        source.activer()

    @staticmethod
    def repartition(n):
        """Nombre de fenêtres par ligne, dans l'ordre : 1-3 → 1 ligne,
        4-8 → 2 lignes, 9-12 → 3 lignes ; les lignes du haut prennent
        le surplus (ex. 7 → 4 + 3, 10 → 4 + 3 + 3)."""
        lignes = 1 if n <= 3 else 2 if n <= 8 else 3
        base, reste = divmod(n, lignes)
        return [base + 1 if i < reste else base for i in range(lignes)]

    def disposer(self):
        """Range les fenêtres dans l'ordre de self.panneaux : gauche → droite,
        puis haut → bas. Tout l'espace est rempli, aucune fenêtre ne bouge
        de place dans l'ordre."""
        visibles = self.visibles()
        if not visibles:
            self.panneaux[0].reduit = False
            visibles = self.visibles()
        # Les fenêtres réduites (ou cachées par une fenêtre agrandie) sortent
        # de la grille AVANT qu'on détruise l'ancienne, sinon elles partiraient avec.
        for p in self.panneaux:
            if p not in visibles:
                p.hide()
                p.setParent(None)
        ancienne = self.grille
        nouvelle = QSplitter(Qt.Vertical)
        nouvelle.setHandleWidth(4)
        nouvelle.setChildrenCollapsible(False)
        k = 0
        for nb in self.repartition(len(visibles)):
            ligne = QSplitter(Qt.Horizontal)
            ligne.setHandleWidth(4)
            ligne.setChildrenCollapsible(False)
            for p in visibles[k:k + nb]:
                ligne.addWidget(p)
                p.show()
            k += nb
            nouvelle.addWidget(ligne)
        self.lay_grille.replaceWidget(ancienne, nouvelle)
        self.grille = nouvelle
        ancienne.deleteLater()
        self.ranger()
        for p in self.panneaux:
            p.titre.maj_boutons()
        self.maj_espaces()

    def ranger(self):
        """Toutes les fenêtres à la même taille (le « tile » d'ACB, mais sans
        jamais changer l'ordre)."""
        self.grille.setSizes([1000] * self.grille.count())
        for i in range(self.grille.count()):
            ligne = self.grille.widget(i)
            ligne.setSizes([1000] * ligne.count())

    # --- disques -----------------------------------------------------------
    def maj_lecteurs(self, forcer=False):
        presents = lecteurs_presents()
        if presents == self.lecteurs and not forcer:
            return
        # Une clé retirée puis remise peut changer d'icône : on oublie le cache.
        for lettre in set(self.lecteurs) ^ set(presents):
            _icones_lecteurs.pop(lettre, None)
        self.lecteurs = presents
        while self.zone_lecteurs.count():
            w = self.zone_lecteurs.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        for lettre in presents:
            b = QPushButton(lettre)
            b.setIcon(icone_lecteur(lettre))
            b.setIconSize(QSize(16, 16))
            nom = nom_volume(lettre)
            b.setToolTip(f"{lettre}:\\  {nom}" if nom else f"{lettre}:\\")
            b.clicked.connect(lambda _=False, l=lettre: self.aller_lecteur(l))
            self.zone_lecteurs.addWidget(b)
        for p in self.tous_panneaux():
            p.maj_lecteurs(presents)
        self.lateral.arbre.viewport().update()

    def aller_lecteur(self, lettre):
        if not self.actif:
            return
        if not self.actif.naviguer(f"{lettre}:\\"):
            message(self, "Disque", f"Le disque {lettre}: n'est pas prêt.")
        self.actif.activer()

    # --- presse-papiers et opérations ---------------------------------------
    def presse_papiers_mettre(self, chemins, couper):
        if not chemins:
            return
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(c) for c in chemins])
        md.setData(FORMAT_EFFET, QByteArray(struct.pack("<I", 2 if couper else 5)))
        QApplication.clipboard().setMimeData(md)

    def coller(self, panneau):
        md = QApplication.clipboard().mimeData()
        if md is None or not md.hasUrls():
            return
        chemins = [normaliser(u.toLocalFile()) for u in md.urls() if u.isLocalFile()]
        if not chemins:
            return
        effet = bytes(md.data(FORMAT_EFFET).data())
        couper = len(effet) >= 4 and struct.unpack("<I", effet[:4])[0] & 2 and not \
            struct.unpack("<I", effet[:4])[0] & 1
        if couper:
            self.lancer_operation(FO_MOVE, chemins, panneau.chemin, FOF_ALLOWUNDO | FOF_NOCONFIRMMKDIR)
            QApplication.clipboard().clear()
        else:
            self.copier_vers(chemins, panneau.chemin)

    def copier_vers(self, chemins, cible):
        if cible == POSTE:
            return
        cible = normaliser(cible)
        for c in chemins:
            # Pas de copie d'un dossier dans lui-même ou dans un de ses sous-dossiers.
            if os.path.isdir(c) and (cible.lower() + "\\").startswith(c.lower().rstrip("\\") + "\\"):
                message(self, "Copier", f"Impossible de copier un dossier dans lui-même :\n{c}")
                return
        meme_dossier = all(normaliser(os.path.dirname(c)).lower() == cible.lower() for c in chemins)
        drapeaux = FOF_ALLOWUNDO | FOF_NOCONFIRMMKDIR | (FOF_RENAMEONCOLLISION if meme_dossier else 0)
        self.lancer_operation(FO_COPY, chemins, cible, drapeaux)

    def lancer_operation(self, op, sources, destination, drapeaux):
        if destination == POSTE:
            return
        th = OperationShell(op, sources, destination, drapeaux, int(self.winId()))
        # Ce que contient la destination AVANT : à la fin, ce qui est nouveau
        # (y compris « x - Copie ») sera sélectionné dans la fenêtre qui l'affiche.
        th.avant = set()
        if op in (FO_COPY, FO_MOVE) and destination:
            try:
                th.avant = {n.lower() for n in os.listdir(destination)}
            except OSError:
                pass
        th.terminee.connect(self._operation_terminee)
        self.operations.append(th)
        th.start()

    def _operation_terminee(self, th):
        if th in self.operations:
            self.operations.remove(th)
        th.wait()
        th.deleteLater()
        for p in self.tous_panneaux():
            p.minuterie.start()
        # Fin de copie / déplacement : le même son qu'ACB, le « Bip par défaut »
        # de Windows (ACB appelle MessageBeep(0)). Rien si l'opération a été annulée.
        if th.op in (FO_COPY, FO_MOVE) and th.reussie:
            ctypes.windll.user32.MessageBeep(0)
        if th.op in (FO_COPY, FO_MOVE) and th.destination:
            self._selectionner_arrivees(th)

    def _selectionner_arrivees(self, th):
        """Fichiers/dossiers copiés ou déplacés : sélectionnés dans la fenêtre
        qui affiche la destination (celle-ci devient la fenêtre active)."""
        voulus = {os.path.basename(s.rstrip("\\")).lower() for s in th.sources}
        self._selectionner_nouveaux(th.destination, th.avant, voulus)

    def _selectionner_nouveaux(self, destination, avant, voulus=()):
        """Sélectionne dans la fenêtre qui affiche « destination » ce qui y est
        apparu depuis « avant » (à défaut : les noms « voulus », cas des
        fichiers remplacés). Cette fenêtre devient la fenêtre active."""
        dest = normaliser(destination).lower()
        fenetres = [p for p in self.visibles() if p.chemin.lower() == dest]
        if not fenetres:
            return
        try:
            apres = os.listdir(destination)
        except OSError:
            return
        nouveaux = [n for n in apres if n.lower() not in avant]
        if not nouveaux:
            nouveaux = [n for n in apres if n.lower() in voulus]
        if not nouveaux:
            return
        cible = self.actif if self.actif in fenetres else fenetres[0]
        cible.relire()
        cible.selectionner_noms(nouveaux)
        cible.activer()

    # --- 7-Zip : dézip et chiffrement --------------------------------------------
    # Mot de passe factice donné quand on n'en a pas : 7-Zip ne s'arrête jamais
    # pour en demander un au clavier (il attendrait indéfiniment, sans fenêtre).
    MDP_FACTICE = "-pEXPLORATEUR_SANS_MOT_DE_PASSE"

    def _exe_7zip(self):
        exe = contenu._exe_7zip()        # installé, ou fourni avec la version diffusée
        if exe is None:
            message(self, "7-Zip introuvable", "7-Zip n'a pas été trouvé.\n"
                    "Vérifiez qu'il est installé dans :\nC:\\Program Files\\7-Zip\\")
        return exe

    def _lancer_7zip(self, exe, arguments, fini, dossier=None):
        """Lance 7-Zip sans bloquer la fenêtre ; fini(code) est appelé à la fin
        (7-Zip : 0 = OK, 1 = avertissement, 2 et plus = erreur)."""
        proc = QProcess(self)
        proc.setProgram(exe)
        proc.setArguments(arguments)
        if dossier:
            proc.setWorkingDirectory(dossier)
        self.dezips.append(proc)

        def termine(code, _statut, proc=proc):
            if proc in self.dezips:
                self.dezips.remove(proc)
            proc.deleteLater()
            fini(code)

        proc.finished.connect(termine)
        proc.start()
        proc.closeWriteChannel()

    def _archive_chiffree(self, exe, archive):
        try:
            r = subprocess.run([exe, "l", "-slt", "-sccUTF-8", self.MDP_FACTICE, archive],
                               capture_output=True, encoding="utf-8", errors="replace", timeout=30,
                               stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            return False
        sortie = (r.stdout or "") + (r.stderr or "")
        return "Encrypted = +" in sortie or "Wrong password" in sortie

    def deziper(self, archive, sous_dossier=False):
        """Double-clic / Entrée sur un .zip, .rar ou .7z : extraction directe
        dans le dossier de l'archive (fichiers existants remplacés, comme PHOTOS),
        puis sélection de ce qui a été extrait. Archive protégée : le mot de
        passe est demandé puis vérifié AVANT d'extraire (un mauvais mot de passe
        remplacerait les fichiers existants par des fichiers abîmés).
        sous_dossier : extraction dans un dossier au nom de l'archive
        (« Extraire vers » du menu 7-Zip)."""
        exe = self._exe_7zip()
        if exe is None:
            return
        nom = os.path.basename(archive)
        dossier = os.path.dirname(archive)
        nom_dossier = os.path.splitext(nom)[0] or nom
        destination = os.path.join(dossier, nom_dossier) if sous_dossier else dossier
        option_mdp = self.MDP_FACTICE
        if self._archive_chiffree(exe, archive):
            mdp, ok = demander_texte(self, "Archive protégée", f"Mot de passe de « {nom} » :", masque=True)
            if not ok or not mdp:
                return
            option_mdp = "-p" + mdp
        try:
            avant = {n.lower() for n in os.listdir(destination)}
        except OSError:
            avant = set()
        try:
            avant_dossier = {n.lower() for n in os.listdir(dossier)}
        except OSError:
            avant_dossier = set()

        def extrait(code):
            if code >= 2:
                message(self, "Dézip", f"7-Zip n'a pas pu extraire « {nom} » "
                        f"(code {code}).\nArchive abîmée ou mot de passe incorrect ?")
                return
            if option_mdp != self.MDP_FACTICE:
                # Pour « Rechiffrer et effacer » : retrouver l'archive d'où ça vient.
                try:
                    for n in os.listdir(destination):
                        if n.lower() not in avant:
                            self.archives_origine[os.path.join(destination, n).lower()] = archive
                except OSError:
                    pass
            if sous_dossier:
                self._selectionner_nouveaux(dossier, avant_dossier, {nom_dossier.lower()})
            else:
                self._selectionner_nouveaux(destination, avant)

        def extraire():
            self._lancer_7zip(exe, ["x", archive, f"-o{destination}", "-y", option_mdp], extrait)

        def teste(code):
            if code >= 2:
                message(self, "Archive protégée", f"Mot de passe incorrect pour « {nom} ».")
                return
            extraire()

        if option_mdp == self.MDP_FACTICE:
            extraire()
        else:
            self._lancer_7zip(exe, ["t", archive, option_mdp], teste)

    def nom_archive(self, chemins, ext):
        """Nom libre pour une archive de la sélection : « rapport.7z » pour un
        fichier, le nom du dossier courant pour plusieurs, « (2) »… si pris."""
        dossier = os.path.dirname(chemins[0])
        if len(chemins) == 1:
            base = os.path.basename(chemins[0])
            if os.path.isfile(chemins[0]):
                base = os.path.splitext(base)[0] or base
        else:
            base = os.path.basename(dossier.rstrip("\\")) or "archive"
        nom, n = base + ext, 2
        while os.path.exists(os.path.join(dossier, nom)):
            nom, n = f"{base} ({n}){ext}", n + 1
        return nom

    def _exe_7zip_voisin(self, nom_exe):
        """7zG.exe (fenêtres de 7-Zip) ou 7zFM.exe (gestionnaire), à côté de 7z.exe."""
        exe = self._exe_7zip()
        if exe is None:
            return None
        voisin = os.path.join(os.path.dirname(exe), nom_exe)
        if not os.path.exists(voisin):
            message(self, "7-Zip", f"{nom_exe} est introuvable dans :\n{os.path.dirname(exe)}")
            return None
        return voisin

    def ajouter_archive(self, chemins, nom=None):
        """Menu 7-Zip : « Ajouter à « x.7z » / « x.zip » » crée l'archive
        directement (sans mot de passe) ; sans nom, ouvre la fenêtre
        « Ajouter à l'archive » de 7-Zip (format, mot de passe, découpage…)."""
        if not chemins:
            return
        dossier = os.path.dirname(chemins[0])
        noms = [os.path.basename(c) for c in chemins]
        if nom is None:
            exe = self._exe_7zip_voisin("7zG.exe")
            arguments = ["a", "-ad", "--", self.nom_archive(chemins, ".7z")] + noms
        else:
            exe = self._exe_7zip()
            format_7z = "-tzip" if nom.lower().endswith(".zip") else "-t7z"
            arguments = ["a", format_7z, "--", nom] + noms
        if exe is None:
            return
        try:
            avant = {n.lower() for n in os.listdir(dossier)}
        except OSError:
            avant = set()

        def fini(code):
            if code >= 2 and nom is not None:
                message(self, "7-Zip", f"7-Zip n'a pas pu créer « {nom} » (code {code}).")
                return
            self._selectionner_nouveaux(dossier, avant, {nom.lower()} if nom else ())

        self._lancer_7zip(exe, arguments, fini, dossier)

    def tester_archives(self, archives):
        """Menu 7-Zip : vérification par la fenêtre de 7-Zip, qui demande
        elle-même le mot de passe et affiche le résultat."""
        exe = self._exe_7zip_voisin("7zG.exe")
        if exe is None:
            return
        for archive in archives:
            self._lancer_7zip(exe, ["t", archive], lambda code: None, os.path.dirname(archive))

    def ouvrir_7zip(self, archive):
        """Menu 7-Zip : ouvre l'archive dans le gestionnaire de 7-Zip."""
        exe = self._exe_7zip_voisin("7zFM.exe")
        if exe is not None and archive:
            QProcess.startDetached(exe, [archive], os.path.dirname(archive))

    def chiffrer(self, chemins, panneau):
        """Menu contextuel : range la sélection dans une archive .7z chiffrée
        (AES-256 ; -mhe=on cache aussi les noms des fichiers). Les originaux
        restent en place."""
        if not chemins:
            return
        exe = self._exe_7zip()
        if exe is None:
            return
        dossier = os.path.dirname(chemins[0])
        nom = self.nom_archive(chemins, ".7z")

        while True:
            mdp, ok = demander_texte(self, "Chiffrer", f"Mot de passe pour « {nom} »\n"
                                     "(8 caractères minimum ; une phrase est idéale) :", masque=True)
            if not ok:
                return
            if len(mdp) < 8:
                message(self, "Chiffrer", "Mot de passe trop court : 8 caractères minimum.")
                continue
            if '"' in mdp:
                message(self, "Chiffrer", "Le mot de passe ne doit pas contenir de guillemets (\").")
                continue
            confirmation, ok = demander_texte(self, "Chiffrer", "Retapez le mot de passe :", masque=True)
            if not ok:
                return
            if confirmation == mdp:
                break
            message(self, "Chiffrer", "Les deux mots de passe sont différents. Recommencez.")

        def fini(code):
            if code >= 2:
                message(self, "Chiffrer", f"7-Zip n'a pas pu créer « {nom} » (code {code}).")
                return
            if panneau in self.tous_panneaux():
                panneau.relire(selectionner=nom)
            message(self, "Chiffrer",
                    f"« {nom} » est créé et protégé par le mot de passe.\n\n"
                    "Les fichiers d'origine sont toujours là, NON protégés : "
                    "supprimez-les si vous ne gardez que la version chiffrée.\n\n"
                    "Sans le mot de passe, l'archive ne pourra jamais être ouverte.",
                    QMessageBox.Information)

        self._lancer_7zip(exe, ["a", "-t7z", "-mhe=on", "-mx=9", "-p" + mdp, "--", nom]
                          + [os.path.basename(c) for c in chemins], fini, dossier)

    def _contenu_archive(self, exe, archive, option_mdp, casse=False):
        """Noms (minuscules, ou tels quels si casse=True) de ce que contient
        l'archive, ou None si illisible."""
        try:
            r = subprocess.run([exe, "l", "-slt", "-sccUTF-8", option_mdp, archive],
                               capture_output=True, encoding="utf-8", errors="replace", timeout=60,
                               stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if r.returncode >= 2:
            return None
        chemins = [l[7:].strip() for l in r.stdout.splitlines() if l.startswith("Path = ")]
        # La première ligne « Path = » est celle de l'archive elle-même.
        soi = os.path.normcase(os.path.normpath(archive))
        chemins = [c for c in chemins if os.path.normcase(os.path.normpath(c)) != soi]
        return set(chemins) if casse else {c.lower() for c in chemins}

    def rechiffrer(self, chemins, panneau):
        """Menu contextuel, sur un document sorti d'une archive protégée :
        remet la version actuelle dans l'archive (même mot de passe, les autres
        fichiers de l'archive sont conservés), vérifie l'archive, puis efface
        définitivement le document en clair."""
        if not chemins:
            return
        exe = self._exe_7zip()
        if exe is None:
            return
        dossier = os.path.dirname(chemins[0])
        noms = [os.path.basename(c) for c in chemins]

        ouverts = [os.path.basename(f) for c in chemins for f in fichiers_de(c) if fichier_verrouille(f)]
        if ouverts:
            message(self, "Rechiffrer", "Ce fichier est encore ouvert (dans Word ?) :\n\n"
                    + "\n".join(ouverts[:10]) + "\n\nFermez-le d'abord, puis recommencez.")
            return

        # L'archive à remplacer : celle d'où le document a été extrait, sinon
        # celle qui porte son nom (« rapport.doc » -> « rapport.7z », « rapport (2).7z »…).
        try:
            archives = sorted(n for n in os.listdir(dossier)
                              if n.lower().endswith(".7z") and os.path.isfile(os.path.join(dossier, n)))
        except OSError:
            archives = []
        if not archives:
            message(self, "Rechiffrer", "Aucune archive .7z dans ce dossier.\n"
                    "Utilisez « Chiffrer avec mot de passe » pour en créer une.")
            return
        origine = self.archives_origine.get(chemins[0].lower())
        base = os.path.splitext(noms[0])[0] if os.path.isfile(chemins[0]) else noms[0]
        motif = re.compile(re.escape(base) + r"( \(\d+\))?\.7z$", re.IGNORECASE)
        probables = [n for n in archives if motif.match(n)]
        if origine and os.path.dirname(origine).lower() == dossier.lower() \
                and os.path.basename(origine) in archives:
            probables = [os.path.basename(origine)]
        archives = probables + [n for n in archives if n not in probables]
        nom_archive, ok = demander_choix(self, "Rechiffrer", "Archive à mettre à jour :", archives)
        if not ok or not nom_archive:
            return
        archive = os.path.join(dossier, nom_archive)

        mdp, ok = demander_texte(self, "Rechiffrer", f"Mot de passe de « {nom_archive} » :", masque=True)
        if not ok or not mdp:
            return
        option_mdp = "-p" + mdp
        contenu_avant = self._contenu_archive(exe, archive, option_mdp, casse=True)
        if contenu_avant is None:
            message(self, "Rechiffrer", f"Mot de passe incorrect pour « {nom_archive} »\n"
                    "(ou archive abîmée). Rien n'a été modifié.")
            return

        # Anciennes versions restées dans l'archive (« rapport.doc » quand on
        # rechiffre « rapport.docx ») : sinon elles ressortent à chaque ouverture.
        choisis = {n.lower() for n in noms}
        premiers = {c.split("\\")[0] for c in contenu_avant}
        autres = sorted((n for n in premiers if n.lower() not in choisis), key=str.lower)
        a_retirer = []
        if autres:
            liste = "\n".join("   " + n for n in autres[:15]) + ("\n   …" if len(autres) > 15 else "")
            reponse = QMessageBox.question(
                self, "Rechiffrer",
                f"« {nom_archive} » contient aussi :\n\n{liste}\n\n"
                "Les retirer de l'archive pour n'y garder que ce que vous rechiffrez ?\n"
                "(Leurs copies en clair restées dans ce dossier seront aussi effacées définitivement.)",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes)
            if reponse == QMessageBox.Cancel:
                return
            if reponse == QMessageBox.Yes:
                a_retirer = autres

        def echec(texte):
            message(self, "Rechiffrer", texte + "\n\nLe document en clair n'a PAS été effacé.")

        def verifie(code):
            contenu = self._contenu_archive(exe, archive, option_mdp)
            if code >= 2 or contenu is None or any(n.lower() not in contenu for n in noms) \
                    or any(n.lower() in contenu for n in a_retirer):
                echec(f"La vérification de « {nom_archive} » a échoué (code {code}).")
                return
            restes = []
            # Copies en clair des anciennes versions retirées de l'archive.
            en_clair = [os.path.join(dossier, n) for n in a_retirer
                        if os.path.exists(os.path.join(dossier, n))]
            for c in list(chemins) + en_clair:
                try:
                    effacer_definitivement(c)
                    self.archives_origine.pop(c.lower(), None)
                except OSError as err:
                    restes.append(f"{os.path.basename(c)} : {err}")
            if panneau in self.tous_panneaux():
                panneau.relire(selectionner=nom_archive)
            if restes:
                message(self, "Rechiffrer", f"« {nom_archive} » est à jour, mais ceci n'a pas pu "
                        "être effacé :\n\n" + "\n".join(restes))
                return
            retires = (f"\n\nRetiré de l'archive : {', '.join(a_retirer)}.\n"
                       "Si vous en aviez mis des copies à la Corbeille, videz-la : "
                       "elles y sont encore en clair." if a_retirer else "")
            message(self, "Rechiffrer",
                    f"« {nom_archive} » est à jour et vérifié.\n\n"
                    "Le document en clair a été effacé définitivement "
                    "(contenu écrasé, pas de passage par la Corbeille)." + retires,
                    QMessageBox.Information)

        def tester(code):
            if code >= 2:
                echec(f"7-Zip n'a pas pu mettre à jour « {nom_archive} » (code {code}).")
                return
            self._lancer_7zip(exe, ["t", nom_archive, option_mdp], verifie, dossier)

        def mis_a_jour(code):
            if code >= 2 or not a_retirer:
                tester(code)
                return
            self._lancer_7zip(exe, ["d", option_mdp, "--", nom_archive] + a_retirer, tester, dossier)

        # 7-Zip écrit la nouvelle archive à côté puis remplace l'ancienne : en
        # cas d'échec, l'ancienne reste intacte.
        self._lancer_7zip(exe, ["a", "-t7z", "-mhe=on", "-mx=9", option_mdp, "--", nom_archive] + noms,
                          mis_a_jour, dossier)

    # --- espaces de travail -------------------------------------------------
    def etat(self):
        return self.onglet.etat()

    def appliquer_etat(self, etat):
        fenetres = etat.get("fenetres") or [{"chemin": "C:\\"}]
        for p in self.panneaux:
            p.setParent(None)
            p.deleteLater()
        self.onglet.attente = None
        self.panneaux = []
        self.actif = None
        self.agrandi = None
        for f in fenetres[:MAX_FENETRES]:
            self.ajouter_fenetre(f)
        a = etat.get("agrandi", -1)
        if 0 <= a < len(self.panneaux):
            self.agrandi = self.panneaux[a]
        self.disposer()
        i = min(etat.get("active", 0), len(self.panneaux) - 1)
        cible = self.panneaux[i] if self.panneaux[i] in self.visibles() else self.visibles()[0]
        self.definir_actif(cible)
        QTimer.singleShot(0, self._activer_onglet)

    # --- onglets (un espace ouvert par onglet, 02/01/2027, demandé) ----------
    def tous_panneaux(self):
        """Les fenêtres de tous les onglets, affichés ou non."""
        return [p for o in self.onglets for p in o.panneaux]

    def _activer_onglet(self):
        """Clavier dans la fenêtre active de l'onglet affiché."""
        if self.actif in self.panneaux:
            self.actif.activer()

    def montrer_onglet(self, onglet):
        if onglet is self.onglet or onglet not in self.onglets:
            return
        ancien = self.onglet
        self.zone_pages.setUpdatesEnabled(False)
        try:
            self.onglet = onglet
            if onglet.attente is not None:
                self.appliquer_etat(onglet.attente)
            onglet.page.show()
            visibles = self.visibles()
            cible = self.actif if self.actif in visibles else visibles[0]
            self.definir_actif(cible)
            # Le clavier passe dans le nouvel onglet AVANT de cacher l'ancien,
            # sinon Qt le donnerait à un autre bouton.
            cible.activer()
            ancien.page.hide()
        finally:
            self.zone_pages.setUpdatesEnabled(True)
        self.maj_espaces()

    def _ajouter_onglet(self, nom, etat):
        """Nouvel onglet au bout de la barre, montré aussitôt."""
        o = EspaceOuvert(nom, etat)
        o.page.hide()
        self.lay_pages.addWidget(o.page)
        self.onglets.append(o)
        self.montrer_onglet(o)

    def nouvel_onglet(self):
        """Onglet sans nom, une fenêtre sur le dossier de la fenêtre active."""
        self._ajouter_onglet("", {"fenetres": [{"chemin": self.actif.chemin if self.actif else "C:\\"}]})

    def fermer_onglet(self, i):
        if not 0 <= i < len(self.onglets):
            return
        o = self.onglets[i]
        if len(self.onglets) == 1:
            if not o.nom and len(o.panneaux) == 1:
                return                  # déjà un onglet neuf : rien à fermer
            self.nouvel_onglet()        # toujours au moins un onglet
        elif o is self.onglet:
            self.montrer_onglet(self.onglets[i + 1] if i + 1 < len(self.onglets) else self.onglets[i - 1])
        self.onglets.remove(o)
        for p in o.panneaux:
            p.minuterie.stop()
            p.setParent(None)
            p.deleteLater()
        o.panneaux, o.actif, o.agrandi = [], None, None
        self.lay_pages.removeWidget(o.page)
        o.page.deleteLater()
        self._maj_onglets()

    def fermer_autres_onglets(self, i):
        garder = self.onglets[i]
        self.montrer_onglet(garder)
        for o in list(self.onglets):
            if o is not garder:
                self.fermer_onglet(self.onglets.index(o))

    def deplacer_onglet(self, depuis, vers):
        """Onglet glissé à la souris : il change de place."""
        if 0 <= depuis < len(self.onglets) and 0 <= vers < len(self.onglets):
            self.onglets.insert(vers, self.onglets.pop(depuis))
            self._maj_onglets()

    def onglet_voisin(self, sens):
        self.montrer_onglet(self.onglets[(self.onglets.index(self.onglet) + sens) % len(self.onglets)])

    def regler_survol_onglets(self, actif):
        self.survol_onglets = bool(actif)

    def _onglet_choisi(self, i):
        if 0 <= i < len(self.onglets):
            self.montrer_onglet(self.onglets[i])

    def _maj_onglets(self):
        """Onglets refaits d'après la liste des espaces ouverts."""
        barre = self.barre_onglets
        barre.blockSignals(True)
        while barre.count() > len(self.onglets):
            barre.removeTab(barre.count() - 1)
        for i, o in enumerate(self.onglets):
            nom = o.libelle()
            texte = nom if len(nom) <= 28 else nom[:16] + "…" + nom[-11:]
            if i >= barre.count():
                barre.addTab(texte)
            elif barre.tabText(i) != texte:
                barre.setTabText(i, texte)
            barre.setTabToolTip(i, "\n".join([nom if o.nom else "Espace sans nom (Ctrl+S pour l'enregistrer)"]
                                             + o.dossiers()))
            selectionne = o is self.onglet
            ancien = barre.tabButton(i, QTabBar.RightSide)
            if ancien is None or ancien.property("selectionne") != selectionne or ancien.property("onglet") != str(id(o)):
                barre.setTabButton(i, QTabBar.RightSide, self._croix_onglet(o, selectionne))
                if ancien is not None:
                    ancien.hide()
                    ancien.deleteLater()
        barre.setCurrentIndex(self.onglets.index(self.onglet))
        barre.blockSignals(False)
        barre.rafraichir_disposition()

    def _croix_onglet(self, onglet, selectionne):
        """Grande croix « × » de TEXTE, TABLEUR et du NAVIGATEUR : blanche,
        noire sur l'onglet affiché (fond or)."""
        bouton = QPushButton("×")
        bouton.setFlat(True)
        bouton.setCursor(Qt.PointingHandCursor)
        bouton.setFixedSize(28, 28)
        bouton.setFocusPolicy(Qt.NoFocus)
        bouton.setToolTip("Fermer cet onglet (ou clic du milieu sur l'onglet)\n"
                          "L'espace enregistré reste dans la barre du bas")
        couleur, survol = ("black", "#552222") if selectionne else ("white", "#ff8888")
        bouton.setStyleSheet(f"QPushButton {{ background: transparent; color: {couleur}; border: none;"
                             " font-family: Verdana; font-size: 24px; font-weight: bold;"
                             f" padding: 0px; min-width: 0px; }} QPushButton:hover {{ color: {survol}; }}")
        bouton.clicked.connect(lambda _=False, o=onglet: o in self.onglets
                               and self.fermer_onglet(self.onglets.index(o)))
        conteneur = QWidget()
        conteneur.setStyleSheet("background: transparent;")
        conteneur.setProperty("selectionne", selectionne)
        conteneur.setProperty("onglet", str(id(onglet)))
        lay = QHBoxLayout(conteneur)
        lay.setContentsMargins(0, 0, 6, 0)
        lay.setSpacing(0)
        lay.addWidget(bouton)
        conteneur.setFixedSize(34, 28)
        return conteneur

    def onglet_de(self, nom):
        """L'onglet où cet espace est ouvert, ou None."""
        return next((o for o in self.onglets if o.nom == nom), None) if nom else None

    def liste_espaces(self):
        try:
            return sorted((os.path.splitext(f)[0] for f in os.listdir(DOSSIER_ESPACES)
                           if f.lower().endswith(".json")), key=cle_naturelle)
        except OSError:
            return []

    def maj_espaces(self):
        # Titre = nom de l'espace de travail ouvert (comme PHOTOS avec ses
        # favoris) : c'est ce qu'affiche le bouton de la barre des tâches, ce qui
        # distingue les instances d'un coup d'œil.
        self.maj_titre()
        while self.lay_espaces.count():
            w = self.lay_espaces.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        for p in self.panneaux:
            if p.reduit:
                b = QPushButton("▲ " + (os.path.basename(p.chemin.rstrip("\\")) or p.chemin))
                b.setToolTip(f"Fenêtre réduite : {p.chemin}\nClic : la remettre à sa place")
                b.setStyleSheet(STYLE_BOUTON_GRIS)
                b.clicked.connect(lambda _=False, pn=p: self.restaurer(pn))
                self.lay_espaces.addWidget(b)
        if any(p.reduit for p in self.panneaux):
            ecart = QWidget()
            ecart.setFixedSize(16, 1)
            self.lay_espaces.addWidget(ecart)
        for nom in self.liste_espaces():
            b = QPushButton(nom)
            if nom == self.espace_courant:
                b.setStyleSheet(STYLE_BOUTON_OR)
            b.setToolTip("Clic : ouvrir cet espace dans un onglet (ou montrer le sien)\n"
                         "Sur l'espace affiché (en or) : le remettre comme enregistré\nClic droit : mettre à jour, renommer, supprimer")
            b.clicked.connect(lambda _=False, n=nom: self.charger_espace(n))
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda pos, n=nom, bt=b: self.menu_espace(n, bt, pos))
            self.lay_espaces.addWidget(b)
        self.lay_espaces.invalidate()
        self.barre_bas.updateGeometry()
        self._placer_cadre_pp()
        QTimer.singleShot(0, self._placer_cadre_pp)  # boutons stylés : largeurs définitives

    def eventFilter(self, objet, ev):
        if objet is getattr(self, "barre_bas", None) and ev.type() == QEvent.Resize:
            self._placer_cadre_pp()
        return super().eventFilter(objet, ev)

    def _placer_cadre_pp(self):
        """Le cadre COPIER… SUPPRIMER reste entre les espaces de travail et
        ENREGISTRER / FERMER s'ils tiennent tous sur une ligne, au centre de
        la barre ou au plus près ; sinon il monte sur une ligne à lui, au
        centre (25/11/2026, demandé, comme dans TEXTE)."""
        cadre = getattr(self, "cadre_pp", None)
        if cadre is None:
            return
        ecart = self.rangee_bas.spacing()
        largeurs = [e.sizeHint().width() for e in self.lay_espaces.elements]
        g = sum(largeurs) + self.lay_espaces.espace * max(0, len(largeurs) - 1)
        d = self.zone_droite_bas.sizeHint().width()
        c = cadre.sizeHint().width()
        m = self.barre_bas.layout().contentsMargins()
        largeur = self.barre_bas.width() - m.left() - m.right()
        besoin = g + d + c + 2 * ecart
        ecran = self.screen().availableGeometry().width() if self.screen() else 1 << 20
        en_haut = largeur < besoin or ecran < besoin + m.left() + m.right() + 8
        if en_haut:
            # Les espaces prennent toute la largeur (et passent à la ligne)
            self.rangee_bas.setStretchFactor(self.zone_espaces, 1)
            self.rangee_bas.setStretchFactor(self.zone_droite_bas, 0)
        else:
            # Largeur de gauche : la moitié (cadre centré), sinon ce qu'il
            # faut aux espaces ou ce que laissent ENREGISTRER / FERMER
            dispo = largeur - c - 2 * ecart
            gauche = max(g, min(dispo // 2, dispo - d))
            self.rangee_bas.setStretchFactor(self.zone_espaces, max(1, gauche))
            self.rangee_bas.setStretchFactor(self.zone_droite_bas, max(1, dispo - gauche))
        if en_haut == self.ligne_pp.isVisible():
            return
        if en_haut:
            self.rangee_bas.removeWidget(cadre)
            self.ligne_pp_lay.insertWidget(1, cadre)
            self.ligne_pp.show()
        else:
            self.ligne_pp_lay.removeWidget(cadre)
            self.ligne_pp.hide()
            self.rangee_bas.insertWidget(1, cadre, 0, Qt.AlignTop)

    def _fichier_espace(self, nom):
        return os.path.join(DOSSIER_ESPACES, nom + ".json")

    def charger_espace(self, nom):
        """Déjà ouvert dans un autre onglet : on montre cet onglet. Espace
        affiché : remis comme enregistré. Sinon : nouvel onglet."""
        ouvert = self.onglet_de(nom)
        if ouvert is not None and ouvert is not self.onglet:
            self.montrer_onglet(ouvert)
            return
        try:
            with open(self._fichier_espace(nom), encoding="utf-8") as f:
                etat = json.load(f)
        except (OSError, ValueError) as err:
            message(self, "Espace de travail", f"Impossible de lire « {nom} » :\n{err}")
            return
        if ouvert is None:
            self._ajouter_onglet(nom, etat)
        else:
            self.appliquer_etat(etat)
            self.maj_espaces()

    def _ecrire_espace(self, nom):
        with open(self._fichier_espace(nom), "w", encoding="utf-8") as f:
            json.dump(self.etat(), f, ensure_ascii=False, indent=1)
        # Espace enregistré (ou mis à jour) : même bip que la fin d'une copie.
        ctypes.windll.user32.MessageBeep(0)

    def enregistrer_espace(self):
        nom, ok = demander_texte(self, "Enregistrer l'espace de travail",
                                 "Nom de l'espace de travail :", self.espace_courant)
        nom = nom.strip()
        if not ok or not nom:
            return
        if re.search(r'[\\/:*?"<>|]', nom):
            message(self, "Espace de travail", 'Le nom ne peut pas contenir \\ / : * ? " < > |')
            return
        if os.path.exists(self._fichier_espace(nom)) and nom != self.espace_courant:
            if QMessageBox.question(self, "Espace de travail",
                                    f"« {nom} » existe déjà. Le remplacer ?") != QMessageBox.Yes:
                return
        try:
            self._ecrire_espace(nom)
        except OSError as err:
            message(self, "Espace de travail", f"Enregistrement impossible :\n{err}")
            return
        ancien = self.onglet_de(nom)
        if ancien is not None:
            ancien.nom = ""          # espace remplacé : son ancien onglet n'a plus de nom
        self.espace_courant = nom
        self.maj_espaces()

    def menu_espace(self, nom, bouton, pos):
        menu = QMenu(self)
        menu.addAction("Mettre à jour avec les fenêtres actuelles", lambda: self._maj_espace(nom))
        menu.addAction("Renommer…", lambda: self._renommer_espace(nom))
        menu.addAction("Supprimer", lambda: self._supprimer_espace(nom))
        menu.exec(bouton.mapToGlobal(pos))

    def _maj_espace(self, nom):
        # Ouvert dans un autre onglet : ce sont SES fenêtres qu'on enregistre.
        if self.onglet_de(nom) is not None:
            self.montrer_onglet(self.onglet_de(nom))
        if QMessageBox.question(self, "Espace de travail",
                                f"Remplacer « {nom} » par les fenêtres actuelles ?") == QMessageBox.Yes:
            self._ecrire_espace(nom)
            self.espace_courant = nom
            self.maj_espaces()

    def _renommer_espace(self, nom):
        nouveau, ok = demander_texte(self, "Renommer l'espace", "Nouveau nom :", nom)
        nouveau = nouveau.strip()
        if not ok or not nouveau or nouveau == nom:
            return
        try:
            os.rename(self._fichier_espace(nom), self._fichier_espace(nouveau))
        except OSError as err:
            message(self, "Espace de travail", f"Impossible de renommer :\n{err}")
            return
        if self.onglet_de(nom) is not None:
            self.onglet_de(nom).nom = nouveau
        self.maj_espaces()

    def _supprimer_espace(self, nom):
        if QMessageBox.question(self, "Espace de travail",
                                f"Supprimer l'espace de travail « {nom} » ?\n"
                                "(Les dossiers eux-mêmes ne sont pas touchés.)") != QMessageBox.Yes:
            return
        try:
            os.remove(self._fichier_espace(nom))
        except OSError:
            pass
        if self.onglet_de(nom) is not None:
            self.onglet_de(nom).nom = ""
        self.maj_espaces()

    # --- session (rouverte au démarrage) -------------------------------------
    def charger_session(self):
        try:
            with open(FICHIER_SESSION, encoding="utf-8") as f:
                session = json.load(f)
        except (OSError, ValueError):
            session = {}
        self.theme = session.get("theme", "blanc") if session.get("theme") in THEMES else "blanc"
        self.survol_onglets = session.get("survol_onglets", True) is not False
        depart = "C:\\ADRIEN" if os.path.isdir("C:\\ADRIEN") else "C:\\"
        if getattr(sys, 'frozen', False):
            depart = os.path.expanduser("~")
        # « espace » et « etat » : l'onglet affiché (seuls présents dans les
        # sessions d'avant les onglets). Les autres attendent d'être montrés.
        self.espace_courant = session.get("espace", "")
        etat = session.get("etat") or {"fenetres": [{"chemin": depart}]}
        liste = session.get("onglets") or []
        rang = session.get("onglet_actif", 0)
        if 0 <= rang < len(liste):
            for i, d in enumerate(liste):
                if i != rang:
                    o = EspaceOuvert(d.get("espace", ""), d.get("etat") or {})
                    o.page.hide()
                    self.lay_pages.addWidget(o.page)
                    self.onglets.insert(i, o)
        self.appliquer_etat(etat)
        geo = session.get("geometrie")
        if geo:
            self.restoreGeometry(QByteArray.fromHex(geo.encode()))

    def closeEvent(self, ev):
        # La sauvegarde (robocopy) vit dans cette instance : la fermer
        # arrêterait la copie en cours. On demande d'abord.
        fs = self.fenetre_sauvegarde
        if fs is not None and fs.processus is not None:
            if QMessageBox.question(self, "Sauvegarde en cours",
                                    "Une sauvegarde est en cours dans cette fenêtre.\n"
                                    "Fermer EXPLORATEUR l'arrêtera.\n\nFermer quand même ?") != QMessageBox.Yes:
                ev.ignore()
                return
            fs.sans_question = True      # déjà confirmé : ne pas redemander
            fs.arreter()
        # Les fenêtres SAUVEGARDE et RECHERCHE se ferment avec EXPLORATEUR
        # (sinon le programme resterait ouvert derrière elles).
        for f in (self.fenetre_sauvegarde, self.fenetre_recherche):
            if f is not None:
                f.sans_question = True
                f.close()
        self.vignettes.arreter()
        self.moteur.arreter()
        for th in list(self.calculs):
            th.annule = True
            th.wait(1000)
        try:
            with open(FICHIER_SESSION, "w", encoding="utf-8") as f:
                json.dump({"theme": self.theme, "espace": self.espace_courant, "etat": self.etat(),
                           "onglets": [{"espace": o.nom, "etat": o.etat()} for o in self.onglets],
                           "onglet_actif": self.onglets.index(self.onglet),
                           "survol_onglets": self.survol_onglets,
                           "geometrie": bytes(self.saveGeometry().toHex().data()).decode()},
                          f, ensure_ascii=False, indent=1)
        except OSError:
            pass
        super().closeEvent(ev)


def journal_erreur(type_, valeur, tb):
    texte = "".join(traceback.format_exception(type_, valeur, tb))
    sys.__stderr__ and sys.__stderr__.write(texte)
    try:
        with open(FICHIER_ERREURS, "a", encoding="utf-8") as f:
            f.write(time.strftime("[%d/%m/%Y %H:%M:%S]\n") + texte + "\n")
    except OSError:
        pass


def main():
    sys.excepthook = journal_erreur
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
        "EXPLORATEUR ADRIEN diffusion" if getattr(sys, 'frozen', False) else "Adrien.Explorateur")
    app = QApplication(sys.argv)
    app.setFont(QFont("Verdana", 8))
    app._filtre_menus = FiltreMenus(app)
    app.installEventFilter(app._filtre_menus)
    # Sélection de texte en rouge (et pas le bleu de Windows), comme PHOTOS et
    # NAVIGATEUR : barre du chemin, renommage F2, boîtes de saisie, menus.
    from PySide6.QtGui import QPalette
    palette = app.palette()
    for groupe in (QPalette.Active, QPalette.Inactive):
        palette.setColor(groupe, QPalette.Highlight, QColor(ROUGE))
        palette.setColor(groupe, QPalette.HighlightedText, QColor("white"))
    app.setPalette(palette)
    # Ascenseurs larges et rouges, les mêmes que COURRIER, NAVIGATEUR et PHOTOS.
    app.setStyleSheet("""
        QScrollBar:vertical { background: #000000; width: 32px; }
        QScrollBar::handle:vertical { background: #A52A2A; min-height: 20px; border-radius: 4px; margin: 6px; subcontrol-origin: margin; }
        QScrollBar::handle:vertical:hover { background: #c03030; }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: #000000; }
        QScrollBar:horizontal { background: #000000; height: 32px; }
        QScrollBar::handle:horizontal { background: #A52A2A; min-width: 20px; border-radius: 4px; margin: 6px; subcontrol-origin: margin; }
        QScrollBar::handle:horizontal:hover { background: #c03030; }
        QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: #000000; }
    """)
    # Icône (dossier + loupe) : barre de titre, bouton de la barre des tâches,
    # fenêtres RECHERCHE / SAUVEGARDE. explorateur.ico contient toutes les
    # tailles (16 à 256) ; à défaut, l'icône d'origine.
    charger_icone_dossier()
    for nom in ("explorateur.ico", "explorateur-adrien.ico"):
        icone = os.path.join(dossier_ressources(), "ICONES", nom)
        if os.path.exists(icone):
            app.setWindowIcon(QIcon(icone))
            break
    fen = Principale()
    fen.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
