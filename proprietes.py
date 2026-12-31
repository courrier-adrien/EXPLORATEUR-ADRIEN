# -*- coding: utf-8 -*-
"""Propriétés (03/12/2026, demandé).

1. proprietes_windows() : la fenêtre « Propriétés » de Windows elle-même
   (onglets Général, Sécurité, Détails, Versions précédentes...), y compris
   pour plusieurs éléments sélectionnés.
2. FenetreProprietes : « Propriétés détaillées », tout ce que Windows sait sur
   un élément, dans une seule liste, plus ce que l'Explorateur ne montre pas :
   taille exacte en octets et taille sur disque, dates à la seconde, tous les
   attributs, nom court 8.3, propriétaire, liens physiques, identifiant NTFS,
   cible d'un lien/jonction, flux de données cachés (dont « Zone.Identifier » :
   l'adresse d'où un fichier a été téléchargé), empreintes MD5/SHA-1/SHA-256,
   et TOUTES les propriétés du système de propriétés Windows (EXIF, GPS,
   auteur, durée, débit, version...), pas seulement celles de l'onglet Détails."""

import os
import stat
import time
import ctypes
import hashlib
import threading
from ctypes import wintypes

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QTreeWidget,
                               QTreeWidgetItem, QPushButton, QLabel, QApplication,
                               QHeaderView, QAbstractItemView)

# Instances propres à ce module : les argtypes posés ici ne touchent pas
# ctypes.windll.* utilisé par explorateur.py.
shell32 = ctypes.WinDLL("shell32")
ole32 = ctypes.WinDLL("ole32")
propsys = ctypes.WinDLL("propsys")
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32")
for _f in ("FindNextStreamW", "FindClose", "CloseHandle", "GetFileInformationByHandle"):
    getattr(kernel32, _f).argtypes = [wintypes.HANDLE] + ([ctypes.c_void_p] if "Close" not in _f else [])
kernel32.LocalFree.argtypes = [ctypes.c_void_p]
kernel32.GetCompressedFileSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]


# ---------------------------------------------------------------------------
# 1. Fenêtre « Propriétés » de Windows
# ---------------------------------------------------------------------------

def proprietes_windows(chemins, hwnd=0):
    """Ouvre la boîte Propriétés de Windows pour un ou plusieurs éléments
    (tous dans le même dossier, ce qui est toujours le cas ici)."""
    chemins = [os.path.normpath(c) for c in chemins if c]
    if not chemins:
        return
    if len(chemins) == 1:
        # SHOP_FILEPATH = 2 ; marche aussi pour un disque (« C:\ »).
        c = chemins[0]
        if len(c) == 2 and c[1] == ":":
            c += "\\"
        shell32.SHObjectProperties(wintypes.HWND(hwnd), 2, c, None)
        return
    # Plusieurs éléments : objet de données shell + SHMultiFileProperties.
    shell32.SHParseDisplayName.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p,
                                           ctypes.POINTER(ctypes.c_void_p), wintypes.ULONG,
                                           ctypes.c_void_p]
    shell32.ILFindLastID.restype = ctypes.c_void_p
    shell32.ILFindLastID.argtypes = [ctypes.c_void_p]
    shell32.ILFree.argtypes = [ctypes.c_void_p]
    pidl_dossier = ctypes.c_void_p()
    pidls = []
    try:
        if shell32.SHParseDisplayName(os.path.dirname(chemins[0]), None,
                                      ctypes.byref(pidl_dossier), 0, None) != 0:
            return
        for c in chemins:
            p = ctypes.c_void_p()
            if shell32.SHParseDisplayName(c, None, ctypes.byref(p), 0, None) == 0:
                pidls.append(p)
        if not pidls:
            return
        enfants = (ctypes.c_void_p * len(pidls))(*[shell32.ILFindLastID(p) for p in pidls])
        objet = ctypes.c_void_p()
        f = shell32.CIDLData_CreateFromIDArray
        f.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        if f(pidl_dossier, len(pidls), enfants, ctypes.byref(objet)) == 0 and objet:
            shell32.SHMultiFileProperties.argtypes = [ctypes.c_void_p, wintypes.DWORD]
            shell32.SHMultiFileProperties(objet, 0)
            _com_release(objet)
    finally:
        for p in pidls:
            shell32.ILFree(p)
        if pidl_dossier:
            shell32.ILFree(pidl_dossier)


# ---------------------------------------------------------------------------
# Petits outils COM en ctypes (pas de pywin32)
# ---------------------------------------------------------------------------

def _methode(ptr, index, restype, *argtypes):
    vtable = ctypes.cast(ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))[0],
                         ctypes.POINTER(ctypes.c_void_p))
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtable[index])


def _com_release(ptr):
    if ptr:
        _methode(ptr, 2, ctypes.c_ulong)(ptr)


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]


def _guid(texte):
    g = GUID()
    ole32.CLSIDFromString(texte, ctypes.byref(g))
    return g


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                ("r3", ctypes.c_ushort), ("p1", ctypes.c_void_p), ("p2", ctypes.c_void_p)]


IID_IPropertyStore = "{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}"
IID_IPropertyDescription = "{6F79D558-3E96-4549-A1D1-7D75D2288814}"
VT_EMPTY, VT_NULL = 0, 1


def toutes_proprietes_windows(chemin):
    """[(nom affiché, valeur formatée)] de toutes les propriétés que Windows
    connaît pour ce fichier/dossier (IPropertyStore)."""
    resultat = []
    ole32.CoInitializeEx(None, 2)       # STA ; sans effet si déjà fait
    store = ctypes.c_void_p()
    f = shell32.SHGetPropertyStoreFromParsingName
    f.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(GUID),
                  ctypes.POINTER(ctypes.c_void_p)]
    iid = _guid(IID_IPropertyStore)
    # GPS_DEFAULT puis GPS_BESTEFFORT (fichiers qu'aucun gestionnaire ne lit en entier)
    if f(chemin, None, 0, ctypes.byref(iid), ctypes.byref(store)) != 0 or not store:
        if f(chemin, None, 0x40, ctypes.byref(iid), ctypes.byref(store)) != 0 or not store:
            return resultat
    try:
        n = wintypes.DWORD()
        _methode(store, 3, ctypes.c_long, ctypes.POINTER(wintypes.DWORD))(store, ctypes.byref(n))
        get_at = _methode(store, 4, ctypes.c_long, wintypes.DWORD, ctypes.POINTER(PROPERTYKEY))
        get_val = _methode(store, 5, ctypes.c_long, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT))
        propsys.PSFormatForDisplayAlloc.argtypes = [ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT),
                                                    ctypes.c_int, ctypes.POINTER(ctypes.c_wchar_p)]
        propsys.PSGetPropertyDescription.argtypes = [ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(GUID),
                                                     ctypes.POINTER(ctypes.c_void_p)]
        propsys.PSGetNameFromPropertyKey.argtypes = [ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(ctypes.c_wchar_p)]
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        iid_desc = _guid(IID_IPropertyDescription)
        vus = set()
        for i in range(n.value):
            cle = PROPERTYKEY()
            if get_at(store, i, ctypes.byref(cle)) != 0:
                continue
            pv = PROPVARIANT()
            if get_val(store, ctypes.byref(cle), ctypes.byref(pv)) != 0:
                continue
            try:
                if pv.vt in (VT_EMPTY, VT_NULL):
                    continue
                texte = ctypes.c_wchar_p()
                # PDFF_DEFAULT = 0 : la valeur telle que l'Explorateur l'écrit
                if propsys.PSFormatForDisplayAlloc(ctypes.byref(cle), ctypes.byref(pv), 0,
                                                   ctypes.byref(texte)) != 0:
                    continue
                valeur = texte.value or ""
                ole32.CoTaskMemFree(ctypes.cast(texte, ctypes.c_void_p))
            finally:
                ole32.PropVariantClear(ctypes.byref(pv))
            valeur = valeur.replace("\u200e", "").replace("\u200f", "").strip()
            if not valeur:
                continue
            nom = _nom_propriete(cle, iid_desc)
            # Sans nom traduit (« System.ParsingName »...) : propriété technique, inutile ici.
            if not nom or nom.startswith("System.") or (nom, valeur) in vus:
                continue
            vus.add((nom, valeur))
            resultat.append((nom, valeur))
    finally:
        _com_release(store)
    resultat.sort(key=lambda x: x[0].lower())
    return resultat


def _nom_propriete(cle, iid_desc):
    desc = ctypes.c_void_p()
    if propsys.PSGetPropertyDescription(ctypes.byref(cle), ctypes.byref(iid_desc), ctypes.byref(desc)) == 0 and desc:
        try:
            nom = ctypes.c_wchar_p()
            # IPropertyDescription::GetDisplayName (nom traduit, en français)
            if _methode(desc, 6, ctypes.c_long, ctypes.POINTER(ctypes.c_wchar_p))(desc, ctypes.byref(nom)) == 0 and nom:
                v = nom.value
                ole32.CoTaskMemFree(ctypes.cast(nom, ctypes.c_void_p))
                if v:
                    return v
        finally:
            _com_release(desc)
    nom = ctypes.c_wchar_p()
    if propsys.PSGetNameFromPropertyKey(ctypes.byref(cle), ctypes.byref(nom)) == 0 and nom:
        v = nom.value
        ole32.CoTaskMemFree(ctypes.cast(nom, ctypes.c_void_p))
        return v
    return None


# ---------------------------------------------------------------------------
# Informations du système de fichiers (NTFS)
# ---------------------------------------------------------------------------

ATTRIBUTS = [
    (0x1, "Lecture seule"), (0x2, "Caché"), (0x4, "Système"), (0x10, "Dossier"),
    (0x20, "Archive"), (0x40, "Périphérique"), (0x80, "Normal"), (0x100, "Temporaire"),
    (0x200, "Fichier fragmenté (sparse)"), (0x400, "Point d'analyse (lien/jonction)"),
    (0x800, "Compressé"), (0x1000, "Hors connexion"), (0x2000, "Non indexé"),
    (0x4000, "Chiffré (EFS)"), (0x8000, "Flux d'intégrité"), (0x20000, "Sans nettoyage"),
    (0x40000, "Rappel à l'ouverture (cloud)"), (0x80000, "Toujours disponible (épinglé)"),
    (0x100000, "Libérer l'espace (non épinglé)"), (0x400000, "Rappel à l'accès (cloud)"),
]


def octets(n):
    s = f"{n:,}".replace(",", "\u202f")
    if n < 1024:
        return f"{s} octets"
    for unite in ("Ko", "Mo", "Go", "To"):
        n /= 1024
        if n < 1024 or unite == "To":
            return f"{n:.2f} {unite} ({s} octets)".replace(".", ",")


def date(t):
    try:
        return time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(t))
    except (OSError, OverflowError, ValueError):
        return "?"


class BY_HANDLE_FILE_INFORMATION(ctypes.Structure):
    _fields_ = [("dwFileAttributes", wintypes.DWORD), ("ftCreationTime", wintypes.FILETIME),
                ("ftLastAccessTime", wintypes.FILETIME), ("ftLastWriteTime", wintypes.FILETIME),
                ("dwVolumeSerialNumber", wintypes.DWORD), ("nFileSizeHigh", wintypes.DWORD),
                ("nFileSizeLow", wintypes.DWORD), ("nNumberOfLinks", wintypes.DWORD),
                ("nFileIndexHigh", wintypes.DWORD), ("nFileIndexLow", wintypes.DWORD)]


class WIN32_FIND_STREAM_DATA(ctypes.Structure):
    _fields_ = [("StreamSize", ctypes.c_longlong), ("cStreamName", ctypes.c_wchar * 296)]


def infos_handle(chemin):
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    # 0 = aucun accès (juste les métadonnées) ; BACKUP_SEMANTICS pour les dossiers ;
    # OPEN_REPARSE_POINT pour décrire le lien lui-même.
    h = kernel32.CreateFileW(chemin, 0, 7, None, 3, 0x02000000 | 0x00200000, None)
    if h in (None, wintypes.HANDLE(-1).value):
        return None
    try:
        info = BY_HANDLE_FILE_INFORMATION()
        if kernel32.GetFileInformationByHandle(h, ctypes.byref(info)):
            return info
    finally:
        kernel32.CloseHandle(h)
    return None


def flux_caches(chemin):
    """Flux de données alternatifs NTFS : [(nom, taille)] (hors flux principal)."""
    resultat = []
    kernel32.FindFirstStreamW.restype = wintypes.HANDLE
    kernel32.FindFirstStreamW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    d = WIN32_FIND_STREAM_DATA()
    h = kernel32.FindFirstStreamW(chemin, 0, ctypes.byref(d), 0)
    if h in (None, wintypes.HANDLE(-1).value):
        return resultat
    try:
        while True:
            nom = d.cStreamName
            if nom != "::$DATA":
                resultat.append((nom[1:].replace(":$DATA", ""), d.StreamSize))
            if not kernel32.FindNextStreamW(h, ctypes.byref(d)):
                break
    finally:
        kernel32.FindClose(h)
    return resultat


def proprietaire(chemin):
    sid = ctypes.c_void_p()
    sd = ctypes.c_void_p()
    advapi32.GetNamedSecurityInfoW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD,
                                               ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p,
                                               ctypes.c_void_p, ctypes.c_void_p,
                                               ctypes.POINTER(ctypes.c_void_p)]
    # SE_FILE_OBJECT = 1, OWNER_SECURITY_INFORMATION = 1
    if advapi32.GetNamedSecurityInfoW(chemin, 1, 1, ctypes.byref(sid), None, None, None, ctypes.byref(sd)) != 0:
        return None
    try:
        nom = ctypes.create_unicode_buffer(256)
        dom = ctypes.create_unicode_buffer(256)
        n1, n2, usage = wintypes.DWORD(256), wintypes.DWORD(256), wintypes.DWORD()
        if advapi32.LookupAccountSidW(None, sid, nom, ctypes.byref(n1), dom, ctypes.byref(n2), ctypes.byref(usage)):
            return f"{dom.value}\\{nom.value}" if dom.value else nom.value
        texte = ctypes.c_wchar_p()
        if advapi32.ConvertSidToStringSidW(sid, ctypes.byref(texte)):
            v = texte.value
            kernel32.LocalFree(ctypes.cast(texte, ctypes.c_void_p))
            return v
    finally:
        kernel32.LocalFree(sd)
    return None


def taille_sur_disque(chemin, taille):
    haut = wintypes.DWORD()
    kernel32.GetCompressedFileSizeW.restype = wintypes.DWORD
    ctypes.set_last_error(0)
    bas = kernel32.GetCompressedFileSizeW(chemin, ctypes.byref(haut))
    if bas == 0xFFFFFFFF and ctypes.get_last_error() != 0:
        reel = taille
    else:
        reel = (haut.value << 32) + bas
    racine = os.path.splitdrive(chemin)[0] + "\\"
    spc, bps, l1, l2 = (wintypes.DWORD() for _ in range(4))
    if kernel32.GetDiskFreeSpaceW(racine, ctypes.byref(spc), ctypes.byref(bps), ctypes.byref(l1), ctypes.byref(l2)):
        grappe = spc.value * bps.value
        if grappe:
            reel = -(-reel // grappe) * grappe
    return reel


def nom_court(chemin):
    tampon = ctypes.create_unicode_buffer(1024)
    if kernel32.GetShortPathNameW(chemin, tampon, 1024):
        return os.path.basename(tampon.value)
    return None


def infos_fichier(chemin):
    """Sections [(titre, [(nom, valeur)])] pour la fenêtre détaillée."""
    sections = []
    gen = [("Nom", os.path.basename(chemin) or chemin), ("Emplacement", os.path.dirname(chemin) or chemin)]
    try:
        st = os.stat(chemin, follow_symlinks=False)
    except OSError as err:
        return [("Général", gen + [("Erreur", str(err))])], False
    est_dossier = stat.S_ISDIR(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x10)
    if not est_dossier:
        gen.append(("Extension", os.path.splitext(chemin)[1] or "(aucune)"))
        gen.append(("Taille", octets(st.st_size)))
        try:
            gen.append(("Taille sur disque", octets(taille_sur_disque(chemin, st.st_size))))
        except OSError:
            pass
    court = nom_court(chemin)
    if court and court != os.path.basename(chemin):
        gen.append(("Nom court (8.3)", court))
    gen.append(("Longueur du chemin", f"{len(chemin)} caractères"))
    sections.append(("Général", gen))

    sections.append(("Dates (à la seconde)", [
        ("Créé le", date(st.st_ctime)), ("Modifié le", date(st.st_mtime)),
        ("Dernier accès le", date(st.st_atime))]))

    attr = getattr(st, "st_file_attributes", 0)
    lignes = [("Attributs", ", ".join(n for b, n in ATTRIBUTS if attr & b) or "(aucun)"),
              ("Valeur brute", f"0x{attr:08X}")]
    sections.append(("Attributs", lignes))

    ntfs = []
    p = proprietaire(chemin)
    if p:
        ntfs.append(("Propriétaire", p))
    info = infos_handle(chemin)
    if info:
        ntfs.append(("Liens physiques", str(info.nNumberOfLinks)))
        ntfs.append(("Identifiant de fichier NTFS", f"{(info.nFileIndexHigh << 32) + info.nFileIndexLow:016X}"))
        ntfs.append(("Numéro de série du volume", f"{info.dwVolumeSerialNumber >> 16:04X}-{info.dwVolumeSerialNumber & 0xFFFF:04X}"))
    if attr & 0x400:
        try:
            ntfs.append(("Cible du lien", os.readlink(chemin)))
        except OSError:
            pass
    if ntfs:
        sections.append(("Système de fichiers", ntfs))

    flux = flux_caches(chemin)
    if flux:
        lignes = [(nom, octets(t)) for nom, t in flux]
        for nom, t in flux:
            if nom.lower() == "zone.identifier" and t < 65536:
                try:
                    with open(chemin + ":Zone.Identifier", "r", encoding="utf-8", errors="replace") as f:
                        for ligne in f.read().splitlines():
                            if "=" in ligne:
                                k, v = ligne.split("=", 1)
                                k = {"ZoneId": "Zone de provenance", "ReferrerUrl": "Page d'origine",
                                     "HostUrl": "Téléchargé depuis"}.get(k, k)
                                if k == "Zone de provenance":
                                    v = {"0": "0 (ordinateur local)", "1": "1 (intranet)", "2": "2 (sites de confiance)",
                                         "3": "3 (Internet)", "4": "4 (sites sensibles)"}.get(v, v)
                                lignes.append(("   " + k, v))
                except OSError:
                    pass
        sections.append(("Flux de données cachés", lignes))
    return sections, est_dossier


# ---------------------------------------------------------------------------
# Calculs longs en arrière-plan
# ---------------------------------------------------------------------------

class CalculContenu(QThread):
    """Nombre de fichiers/sous-dossiers et taille totale d'un dossier."""
    resultat = Signal(int, int, object, int)   # fichiers, dossiers, taille, fini (0/1)

    def __init__(self, chemin):
        super().__init__()
        self.chemin = chemin
        self.arret = False

    def run(self):
        nf = nd = total = 0
        dernier = time.monotonic()
        pile = [self.chemin]
        while pile and not self.arret:
            d = pile.pop()
            try:
                with os.scandir(d) as it:
                    for e in it:
                        try:
                            if e.is_dir(follow_symlinks=False):
                                nd += 1
                                if not e.is_symlink():
                                    pile.append(e.path)
                            else:
                                nf += 1
                                total += e.stat(follow_symlinks=False).st_size
                        except OSError:
                            pass
            except OSError:
                pass
            if time.monotonic() - dernier > 0.3:
                dernier = time.monotonic()
                self.resultat.emit(nf, nd, total, 0)
        if not self.arret:
            self.resultat.emit(nf, nd, total, 1)


class CalculEmpreintes(QThread):
    resultat = Signal(str, str, str, str)   # md5, sha1, sha256, avancement

    def __init__(self, chemin):
        super().__init__()
        self.chemin = chemin
        self.arret = False

    def run(self):
        hs = [hashlib.md5(), hashlib.sha1(), hashlib.sha256()]
        try:
            taille = max(1, os.path.getsize(self.chemin))
            lu = 0
            dernier = time.monotonic()
            with open(self.chemin, "rb") as f:
                while not self.arret:
                    bloc = f.read(4 * 1024 * 1024)
                    if not bloc:
                        break
                    for h in hs:
                        h.update(bloc)
                    lu += len(bloc)
                    if time.monotonic() - dernier > 0.3:
                        dernier = time.monotonic()
                        self.resultat.emit("", "", "", f"{lu * 100 // taille} %")
        except OSError as err:
            self.resultat.emit("", "", "", f"impossible : {err}")
            return
        if not self.arret:
            self.resultat.emit(*(h.hexdigest().upper() for h in hs), "")


# ---------------------------------------------------------------------------
# 2. Fenêtre « Propriétés détaillées »
# ---------------------------------------------------------------------------

class FenetreProprietes(QDialog):
    def __init__(self, parent, chemin, styles):
        super().__init__(parent)
        self.chemin = os.path.normpath(chemin)
        if len(self.chemin) == 2 and self.chemin[1] == ":":
            self.chemin += "\\"
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(f"Propriétés détaillées — {os.path.basename(self.chemin) or self.chemin}")
        self.setStyleSheet(styles["dialogue"] + styles["bouton"])
        self.resize(760, 680)
        lay = QVBoxLayout(self)

        titre = QLabel(self.chemin)
        titre.setStyleSheet(styles["resume"])
        titre.setTextInteractionFlags(Qt.TextSelectableByMouse)
        titre.setWordWrap(True)
        lay.addWidget(titre)

        self.arbre = QTreeWidget()
        self.arbre.setColumnCount(2)
        self.arbre.setHeaderLabels(["Propriété", "Valeur"])
        self.arbre.setStyleSheet(styles["liste"])
        self.arbre.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.arbre.setRootIsDecorated(False)
        self.arbre.setWordWrap(True)
        self.arbre.header().setSectionResizeMode(0, QHeaderView.Interactive)
        self.arbre.header().setStretchLastSection(True)
        self.arbre.setColumnWidth(0, 250)
        lay.addWidget(self.arbre, 1)

        bas = QHBoxLayout()
        self.btn_empreintes = QPushButton("CALCULER LES EMPREINTES")
        self.btn_empreintes.setToolTip("MD5, SHA-1 et SHA-256 du fichier (pour vérifier une copie ou un téléchargement)")
        self.btn_empreintes.clicked.connect(self.calculer_empreintes)
        bas.addWidget(self.btn_empreintes)
        btn_copier = QPushButton("COPIER")
        btn_copier.setToolTip("Copier les lignes sélectionnées (ou tout si rien n'est sélectionné)")
        btn_copier.clicked.connect(self.copier)
        bas.addWidget(btn_copier)
        bas.addStretch(1)
        btn_fermer = QPushButton("FERMER")
        btn_fermer.clicked.connect(self.close)
        bas.addWidget(btn_fermer)
        lay.addLayout(bas)

        self.calcul_contenu = None
        self.calcul_empreintes = None
        self.items_contenu = {}
        self.items_empreintes = {}
        self.remplir()

    # -- remplissage --
    def _section(self, titre):
        it = QTreeWidgetItem(self.arbre, [titre.upper(), ""])
        f = it.font(0)
        f.setBold(True)
        it.setFont(0, f)
        it.setFirstColumnSpanned(True)
        return it

    def _ligne(self, nom, valeur):
        it = QTreeWidgetItem(self.arbre, [nom, valeur])
        it.setToolTip(1, valeur)
        return it

    def remplir(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            racine = len(self.chemin) == 3 and self.chemin.endswith(":\\")
            if racine:
                self._remplir_disque()
                est_dossier = True
            else:
                sections, est_dossier = infos_fichier(self.chemin)
                for titre, lignes in sections:
                    self._section(titre)
                    for nom, val in lignes:
                        self._ligne(nom, val)
            if est_dossier:
                self._section("Contenu")
                for k in ("Fichiers", "Sous-dossiers", "Taille totale"):
                    self.items_contenu[k] = self._ligne(k, "calcul en cours…")
                self.calcul_contenu = CalculContenu(self.chemin)
                self.calcul_contenu.resultat.connect(self._maj_contenu)
                self.calcul_contenu.start()
                self.btn_empreintes.setVisible(False)
            try:
                props = toutes_proprietes_windows(self.chemin)
            except OSError:
                props = []
            if props:
                self._section(f"Propriétés Windows ({len(props)})")
                for nom, val in props:
                    self._ligne(nom, val)
        finally:
            QApplication.restoreOverrideCursor()

    def _remplir_disque(self):
        self._section("Disque")
        import shutil
        nom = ctypes.create_unicode_buffer(261)
        fs = ctypes.create_unicode_buffer(261)
        serie, maxlen, drapeaux = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
        if kernel32.GetVolumeInformationW(self.chemin, nom, 261, ctypes.byref(serie), ctypes.byref(maxlen),
                                          ctypes.byref(drapeaux), fs, 261):
            self._ligne("Nom du volume", nom.value or "(sans nom)")
            self._ligne("Système de fichiers", fs.value)
            self._ligne("Numéro de série", f"{serie.value >> 16:04X}-{serie.value & 0xFFFF:04X}")
        types = {2: "Amovible (clé USB, carte)", 3: "Disque fixe", 4: "Réseau", 5: "CD/DVD", 6: "Disque virtuel (RAM)"}
        self._ligne("Type", types.get(kernel32.GetDriveTypeW(self.chemin), "Inconnu"))
        try:
            u = shutil.disk_usage(self.chemin)
            self._ligne("Capacité", octets(u.total))
            self._ligne("Utilisé", f"{octets(u.used)} — {u.used * 100 / max(1, u.total):.1f} %".replace(".", ",", 1))
            self._ligne("Libre", octets(u.free))
        except OSError:
            pass
        spc, bps, l1, l2 = (wintypes.DWORD() for _ in range(4))
        if kernel32.GetDiskFreeSpaceW(self.chemin, ctypes.byref(spc), ctypes.byref(bps), ctypes.byref(l1), ctypes.byref(l2)):
            self._ligne("Taille d'une grappe", octets(spc.value * bps.value))

    def _maj_contenu(self, nf, nd, total, fini):
        suite = "" if fini else "  (calcul en cours…)"
        self.items_contenu["Fichiers"].setText(1, f"{nf:,}".replace(",", "\u202f") + suite)
        self.items_contenu["Sous-dossiers"].setText(1, f"{nd:,}".replace(",", "\u202f") + suite)
        self.items_contenu["Taille totale"].setText(1, octets(total) + suite)

    def calculer_empreintes(self):
        if self.calcul_empreintes is not None or not os.path.isfile(self.chemin):
            return
        self.btn_empreintes.setEnabled(False)
        self._section("Empreintes")
        for k in ("MD5", "SHA-1", "SHA-256"):
            self.items_empreintes[k] = self._ligne(k, "calcul en cours…")
        self.arbre.scrollToItem(self.items_empreintes["SHA-256"])
        self.calcul_empreintes = CalculEmpreintes(self.chemin)
        self.calcul_empreintes.resultat.connect(self._maj_empreintes)
        self.calcul_empreintes.start()

    def _maj_empreintes(self, md5, sha1, sha256, avancement):
        if avancement:
            for it in self.items_empreintes.values():
                it.setText(1, f"calcul en cours… {avancement}" if avancement[0].isdigit() else avancement)
            return
        for k, v in (("MD5", md5), ("SHA-1", sha1), ("SHA-256", sha256)):
            self.items_empreintes[k].setText(1, v)

    def copier(self):
        items = self.arbre.selectedItems() or [self.arbre.topLevelItem(i) for i in range(self.arbre.topLevelItemCount())]
        lignes = []
        for it in items:
            if it.isFirstColumnSpanned():
                lignes.append(("\n" if lignes else "") + it.text(0))
            else:
                lignes.append(f"{it.text(0).strip()} : {it.text(1)}")
        QApplication.clipboard().setText(self.chemin + "\n\n" + "\n".join(lignes))

    def closeEvent(self, ev):
        for t in (self.calcul_contenu, self.calcul_empreintes):
            if t is not None:
                t.arret = True
                t.wait(2000)
        super().closeEvent(ev)
