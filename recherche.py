# -*- coding: utf-8 -*-
"""RECHERCHE d'EXPLORATEUR ADRIEN, façon Everything mais sans Everything.

- Un INDEX de tous les noms de fichiers/dossiers des disques fixes, gardé
  dans INDEX\\<lettre>.idx et rechargé en une ou deux secondes.
- Une SURVEILLANCE EN DIRECT de chaque disque (ReadDirectoryChangesW,
  sous-dossiers compris) : créations, suppressions et renommages faits
  pendant qu'EXPLORATEUR tourne sont pris en compte tout de suite.
- Une RÉINDEXATION complète en arrière-plan (priorité basse) quand l'index
  a plus d'un jour, ou à la demande : elle rattrape ce qui a changé pendant
  qu'EXPLORATEUR était fermé.

Recherche : les mots séparés par des espaces doivent TOUS être dans le nom
(ordre libre, majuscules/accents tels quels mais sans tenir compte de la casse).
Un mot qui contient \\ est cherché dans le chemin complet. * et ? : jokers."""

import os
import re
import sys
import time
import ctypes
import pickle
import fnmatch
import threading
from array import array
from bisect import bisect_right
from ctypes import wintypes

from PySide6.QtCore import (Qt, QObject, Signal, QAbstractTableModel, QModelIndex, QTimer,
                            QFileInfo, QMimeData, QUrl, QByteArray, QRect)
from PySide6.QtGui import (QColor, QFont, QDrag, QKeySequence, QShortcut, QBrush, QPalette, QFontMetrics)
from PySide6.QtGui import QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QTreeView, QLabel,
                               QPushButton, QAbstractItemView, QHeaderView, QFileIconProvider,
                               QMenu, QApplication, QStyledItemDelegate, QStyle, QButtonGroup,
                               QSplitter, QPlainTextEdit, QTextEdit, QMessageBox)

import contenu
import mail_html

VERSION_INDEX = 1
MAX_RESULTATS = 5000
# Réindexation automatique : un disque rapide à parcourir (moins d'une minute,
# comme C:) dès que son index a plus d'une heure ; un disque lent (D:) une
# fois par jour.
AGE_MAX_RAPIDE = 3600
AGE_MAX_LENT = 24 * 3600

kernel32 = ctypes.windll.kernel32
kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                 wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
kernel32.ReadDirectoryChangesW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, wintypes.BOOL,
                                           wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
                                           ctypes.c_void_p]
kernel32.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
INVALID_HANDLE = wintypes.HANDLE(-1).value


def priorite_basse():
    """Thread courant en arrière-plan (processeur ET disque) : l'indexation ne
    ralentit ni EXPLORATEUR ni le reste de Windows."""
    try:
        kernel32.SetThreadPriority(kernel32.GetCurrentThread(), 0x00010000)  # THREAD_MODE_BACKGROUND_BEGIN
    except Exception:
        pass


def disques_fixes():
    masque = kernel32.GetLogicalDrives()
    return [chr(65 + i) for i in range(26)
            if masque & (1 << i) and kernel32.GetDriveTypeW(f"{chr(65 + i)}:\\") == 3]


# Jamais indexés : la Corbeille et le dossier système des disques.
EXCLUS = {"$recycle.bin", "system volume information"}


def commande_ouverture(chemin):
    """Commande « ouvrir » que Windows associe au type de ce fichier ("" si aucune)."""
    ext = os.path.splitext(chemin)[1]
    taille = wintypes.DWORD(0)
    shlwapi = ctypes.windll.shlwapi
    # ASSOCSTR_COMMAND = 1
    if shlwapi.AssocQueryStringW(0, 1, ext, "open", None, ctypes.byref(taille)) not in (0, 1) or not taille.value:
        return ""
    tampon = ctypes.create_unicode_buffer(taille.value)
    if shlwapi.AssocQueryStringW(0, 1, ext, "open", tampon, ctypes.byref(taille)) != 0:
        return ""
    return tampon.value


def exclu(chemin):
    morceaux = chemin.lower().split("\\")
    return len(morceaux) > 1 and morceaux[1] in EXCLUS


def joindre(dossier, nom):
    return dossier + nom if dossier.endswith("\\") else dossier + "\\" + nom


# ---------------------------------------------------------------------------
# Index d'un disque
# ---------------------------------------------------------------------------

class IndexDisque:
    """Les noms sont rangés dans un seul grand texte (un nom par ligne) : la
    recherche utilise str.find, qui parcourt un million de noms en quelques
    millisecondes. Les changements en direct vont dans « ajouts » et
    « retraits » jusqu'à la prochaine réindexation."""

    def __init__(self, lettre, dossier_index):
        self.lettre = lettre
        self.racine = f"{lettre}:\\"
        self.fichier = os.path.join(dossier_index, f"{lettre}.idx")
        self.fichier_delta = os.path.join(dossier_index, f"{lettre}.delta")
        self.verrou = threading.Lock()
        self._vider()
        self.date = 0.0
        self.duree = 0.0
        self.pret = False
        self.modifie = False

    def _vider(self):
        self.dossiers = []              # chemins complets des dossiers
        self.texte = ""                 # noms, un par ligne (casse d'origine)
        self.texte_min = ""             # même chose en minuscules (même longueur)
        self.debuts = array("I")        # position du début de chaque nom dans texte
        self.dossier_de = array("I")    # pour chaque nom : indice dans self.dossiers
        self.est_dossier = bytearray()
        self.ajouts = {}                # chemin minuscule -> (nom, dossier, est_dossier)
        self.retraits = set()           # chemins minuscules supprimés depuis l'indexation

    def __len__(self):
        return len(self.debuts) + len(self.ajouts)

    # --- construction --------------------------------------------------------
    def a_reindexer(self):
        if not self.pret:
            return True
        age_max = AGE_MAX_RAPIDE if self.duree < 60 else AGE_MAX_LENT
        return time.time() - self.date > age_max

    def construire(self, annule=lambda: False):
        debut = time.time()
        dossiers, noms, dossier_de, est_dossier = [], [], array("I"), bytearray()
        pile = [self.racine]
        while pile:
            if annule():
                return False
            d = pile.pop()
            i = len(dossiers)
            dossiers.append(d)
            try:
                with os.scandir(d) as it:
                    for x in it:
                        try:
                            rep = x.is_dir(follow_symlinks=False)
                        except OSError:
                            rep = False
                        noms.append(x.name)
                        dossier_de.append(i)
                        est_dossier.append(1 if rep else 0)
                        if rep and not (d == self.racine and x.name.lower() in EXCLUS):
                            pile.append(x.path)
            except OSError:
                pass
        texte = "\n".join(noms) + "\n"
        minus = []
        for n in noms:
            m = n.lower()
            minus.append(m if len(m) == len(n) else n)   # garder les mêmes positions
        debuts = array("I")
        pos = 0
        for n in noms:
            debuts.append(pos)
            pos += len(n) + 1
        with self.verrou:
            self.dossiers, self.texte, self.texte_min = dossiers, texte, "\n".join(minus) + "\n"
            self.debuts, self.dossier_de, self.est_dossier = debuts, dossier_de, est_dossier
            self.ajouts, self.retraits = {}, set()
            self.date = time.time()
            self.duree = self.date - debut
            self.pret = True
            self.modifie = False
        return True

    def enregistrer(self):
        with self.verrou:
            donnees = {"version": VERSION_INDEX, "date": self.date, "duree": self.duree, "dossiers": self.dossiers,
                       "texte": self.texte, "texte_min": self.texte_min, "debuts": self.debuts.tobytes(),
                       "dossier_de": self.dossier_de.tobytes(), "est_dossier": bytes(self.est_dossier)}
        temp = self.fichier + ".tmp"
        with open(temp, "wb") as f:
            pickle.dump(donnees, f, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(temp, self.fichier)
        try:
            os.remove(self.fichier_delta)
        except OSError:
            pass

    def enregistrer_delta(self):
        """Les changements vus en direct, enregistrés à part (petit fichier) :
        ils ne sont pas perdus si EXPLORATEUR est relancé avant la prochaine
        réindexation."""
        with self.verrou:
            if not self.modifie or not self.pret:
                return
            donnees = {"date": self.date, "ajouts": dict(self.ajouts), "retraits": set(self.retraits)}
            self.modifie = False
        temp = self.fichier_delta + ".tmp"
        try:
            with open(temp, "wb") as f:
                pickle.dump(donnees, f, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(temp, self.fichier_delta)
        except OSError:
            pass

    def charger(self):
        try:
            with open(self.fichier, "rb") as f:
                d = pickle.load(f)
            if d.get("version") != VERSION_INDEX:
                return False
            debuts, dossier_de = array("I"), array("I")
            debuts.frombytes(d["debuts"])
            dossier_de.frombytes(d["dossier_de"])
            with self.verrou:
                self.dossiers, self.texte, self.texte_min = d["dossiers"], d["texte"], d["texte_min"]
                self.debuts, self.dossier_de = debuts, dossier_de
                self.est_dossier = bytearray(d["est_dossier"])
                self.ajouts, self.retraits = {}, set()
                self.date = d["date"]
                self.duree = d.get("duree", 0.0)
                self.pret = True
            try:
                with open(self.fichier_delta, "rb") as f:
                    delta = pickle.load(f)
                if delta.get("date") == self.date:     # changements de CET index
                    with self.verrou:
                        self.ajouts.update(delta["ajouts"])
                        self.retraits |= delta["retraits"]
            except Exception:
                pass
            return True
        except Exception:
            return False

    # --- changements en direct -------------------------------------------------
    def ajouter(self, chemin):
        """Nouveau fichier/dossier (ou nouveau nom après un renommage). Pour un
        dossier, tout son contenu est ajouté aussi."""
        if exclu(chemin):
            return
        a_ajouter = []
        try:
            rep = os.path.isdir(chemin) and not os.path.islink(chemin)
        except OSError:
            return
        a_ajouter.append((chemin, rep))
        if rep:
            pile = [chemin]
            while pile:
                d = pile.pop()
                try:
                    with os.scandir(d) as it:
                        for x in it:
                            try:
                                sous = x.is_dir(follow_symlinks=False)
                            except OSError:
                                sous = False
                            a_ajouter.append((x.path, sous))
                            if sous:
                                pile.append(x.path)
                except OSError:
                    pass
        with self.verrou:
            for c, rep in a_ajouter:
                cle = c.lower()
                self.retraits.discard(cle)
                self.ajouts[cle] = (os.path.basename(c), os.path.dirname(c), rep)
            self.modifie = True

    def retirer(self, chemin):
        cle = chemin.lower()
        with self.verrou:
            self.ajouts.pop(cle, None)
            prefixe = cle + "\\"
            for k in [k for k in self.ajouts if k.startswith(prefixe)]:
                del self.ajouts[k]
            self.retraits.add(cle)
            self.modifie = True

    def _retire(self, chemin_min):
        """Vrai si ce chemin, ou un de ses dossiers parents, a été supprimé."""
        if not self.retraits:
            return False
        c = chemin_min
        while True:
            if c in self.retraits:
                return True
            p = c.rfind("\\")
            if p <= 2:
                return False
            c = c[:p]

    # --- recherche ---------------------------------------------------------------
    def chercher(self, critere, limite, annule):
        res = []
        with self.verrou:
            texte, texte_min, debuts = self.texte, self.texte_min, self.debuts
            dossiers, dossier_de, est_dossier = self.dossiers, self.dossier_de, self.est_dossier
            ajouts = list(self.ajouts.values())
        if not texte and not ajouts:
            return res
        n = len(debuts)

        def accepte(i):
            nom = texte[debuts[i]:(debuts[i + 1] - 1) if i + 1 < n else len(texte) - 1]
            d = dossiers[dossier_de[i]]
            if critere.convient(nom, d):
                chemin = joindre(d, nom)
                if not self._retire(chemin.lower()):
                    res.append((nom, d, bool(est_dossier[i])))

        appui = critere.appui()
        if appui:
            # On saute d'occurrence en occurrence du mot le plus long.
            pos = texte_min.find(appui)
            compteur = 0
            while pos >= 0 and len(res) < limite:
                compteur += 1
                if compteur % 2000 == 0 and annule():
                    return res
                i = bisect_right(debuts, pos) - 1
                accepte(i)
                fin_ligne = texte_min.find("\n", pos)
                pos = texte_min.find(appui, fin_ligne + 1) if fin_ligne >= 0 else -1
        else:
            for i in range(n):
                if len(res) >= limite:
                    break
                if i % 5000 == 0 and annule():
                    return res
                accepte(i)
        for nom, d, rep in ajouts:
            if len(res) >= limite:
                break
            if critere.convient(nom, d):
                res.append((nom, d, rep))
        return res


class Critere:
    def __init__(self, requete):
        self.noms, self.chemins, self.jokers = [], [], []
        for mot in requete.lower().split():
            if "*" in mot or "?" in mot:
                self.jokers.append(re.compile(fnmatch.translate(mot), re.IGNORECASE))
            elif "\\" in mot:
                self.chemins.append(mot)
            else:
                self.noms.append(mot)

    def vide(self):
        return not (self.noms or self.chemins or self.jokers)

    def appui(self):
        return max(self.noms, key=len) if self.noms else ""

    def convient(self, nom, dossier):
        nm = nom.lower()
        for m in self.noms:
            if m not in nm:
                return False
        for j in self.jokers:
            if not j.match(nom):
                return False
        if self.chemins:
            complet = joindre(dossier, nom).lower()
            for m in self.chemins:
                if m not in complet:
                    return False
        return True


# ---------------------------------------------------------------------------
# Surveillance en direct d'un disque
# ---------------------------------------------------------------------------

class Surveillance(threading.Thread):
    def __init__(self, index, debordement):
        super().__init__(daemon=True)
        self.index = index
        self.debordement = debordement     # appelé si Windows a perdu des changements
        self.h = None
        self.fin = False

    def run(self):
        self.h = kernel32.CreateFileW(self.index.racine, 0x0001, 0x7, None, 3, 0x02000000, None)
        if not self.h or self.h == INVALID_HANDLE:
            return
        tampon = ctypes.create_string_buffer(1024 * 1024)
        lus = wintypes.DWORD()
        ancien = None
        while not self.fin:
            ok = kernel32.ReadDirectoryChangesW(self.h, tampon, len(tampon), True, 0x1 | 0x2,
                                                ctypes.byref(lus), None, None)
            if self.fin:
                break
            if not ok:
                time.sleep(1)
                continue
            if lus.value == 0:
                self.debordement(self.index)
                continue
            donnees = tampon.raw[:lus.value]
            pos = 0
            while True:
                suivant, action, longueur = (int.from_bytes(donnees[pos + k:pos + k + 4], "little") for k in (0, 4, 8))
                nom = donnees[pos + 12:pos + 12 + longueur].decode("utf-16-le", "replace")
                chemin = joindre(self.index.racine, nom)
                try:
                    if action in (1, 5):          # ajouté, nouveau nom
                        self.index.ajouter(chemin)
                    elif action in (2, 4):        # supprimé, ancien nom
                        self.index.retirer(chemin)
                except Exception:
                    pass
                if suivant == 0:
                    break
                pos += suivant
        kernel32.CloseHandle(self.h)

    def arreter(self):
        self.fin = True
        if self.h and self.h != INVALID_HANDLE:
            kernel32.CancelIoEx(self.h, None)


# ---------------------------------------------------------------------------
# Moteur : index de tous les disques fixes
# ---------------------------------------------------------------------------

class Moteur(QObject):
    etat_change = Signal(str)
    index_change = Signal()

    def __init__(self, dossier_index):
        super().__init__()
        os.makedirs(dossier_index, exist_ok=True)
        self.dossier_index = dossier_index
        self.disques = {l: IndexDisque(l, dossier_index) for l in disques_fixes()}
        self.surveillances = []
        self.en_cours = set()        # lettres en cours d'indexation
        self.demarre = False
        self.fin = False

    def demarrer(self):
        """Appelé au premier usage de la recherche (pas au lancement :
        une instance qui ne cherche rien ne charge rien)."""
        if self.demarre:
            return
        self.demarre = True
        threading.Thread(target=self._demarrage, daemon=True).start()

    def _demarrage(self):
        priorite_basse()
        for idx in self.disques.values():
            if self.fin:
                return
            self.etat_change.emit(f"Chargement de l'index de {idx.lettre}:…")
            idx.charger()
            s = Surveillance(idx, self._debordement)
            s.start()
            self.surveillances.append(s)
            self.index_change.emit()
        self.etat_change.emit("")
        for idx in self.disques.values():
            if idx.a_reindexer():
                self._indexer(idx)
        # Changements en direct mis de côté toutes les minutes.
        while not self.fin:
            for _ in range(60):
                if self.fin:
                    return
                time.sleep(1)
            for idx in self.disques.values():
                idx.enregistrer_delta()

    def reindexer(self):
        self.demarrer()
        threading.Thread(target=lambda: [self._indexer(i) for i in self.disques.values()], daemon=True).start()

    def _debordement(self, idx):
        threading.Thread(target=self._indexer, args=(idx,), daemon=True).start()

    def _indexer(self, idx):
        if idx.lettre in self.en_cours or self.fin:
            return
        self.en_cours.add(idx.lettre)
        priorite_basse()
        try:
            self._annoncer()
            if idx.construire(lambda: self.fin):
                try:
                    idx.enregistrer()
                except OSError:
                    pass
                self.index_change.emit()
        finally:
            self.en_cours.discard(idx.lettre)
            self._annoncer()

    def _annoncer(self):
        if self.en_cours:
            self.etat_change.emit("Indexation de " + ", ".join(f"{l}:" for l in sorted(self.en_cours))
                                  + " en cours (résultats partiels)…")
        else:
            self.etat_change.emit("")

    def total(self):
        return sum(len(i) for i in self.disques.values())

    def chercher(self, requete, annule):
        critere = Critere(requete)
        if critere.vide():
            return [], False
        res = []
        for idx in self.disques.values():
            res.extend(idx.chercher(critere, MAX_RESULTATS + 1 - len(res), annule))
            if len(res) > MAX_RESULTATS or annule():
                break
        vus, uniques = set(), []
        for r in res:
            cle = joindre(r[1], r[0]).lower()
            if cle not in vus:
                vus.add(cle)
                uniques.append(r)
        trop = len(uniques) > MAX_RESULTATS
        return uniques[:MAX_RESULTATS], trop

    def arreter(self):
        self.fin = True
        for s in self.surveillances:
            s.arreter()
        for idx in self.disques.values():
            idx.enregistrer_delta()


# ---------------------------------------------------------------------------
# Fenêtre de recherche
# ---------------------------------------------------------------------------

class ModeleResultats(QAbstractTableModel):
    """Lignes : (nom, dossier, est_dossier) pour la recherche des noms ;
    (nom, dossier, False, ident, extrait, pertinence) pour la recherche dans
    le contenu (extrait None = pas encore calculé : fait à l'affichage de la
    ligne ; pertinence de 1 à 100). La colonne Pertinence (n° 5) est affichée
    entre Dossier et Taille."""
    COLONNES = ("Nom", "Dossier", "Taille", "Date", "Extrait", "Pertinence")

    def __init__(self, taille_lisible):
        super().__init__()
        self.fournir_extrait = None      # ident -> extrait (recherche dans le contenu)
        self.lignes = []
        self.infos = {}
        self.taille_lisible = taille_lisible
        self.icones = QFileIconProvider()
        self.cache_icones = {}
        self.police_dossier = QFont("Verdana", 8)
        self.police_dossier.setBold(True)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.lignes)

    def columnCount(self, parent=QModelIndex()):
        return 6

    def extrait(self, ligne):
        r = self.lignes[ligne]
        if len(r) < 5:
            return ""
        if r[4] is None:
            e = self.fournir_extrait(r[3]) if self.fournir_extrait else ""
            self.lignes[ligne] = r = r[:4] + (e or "",) + r[5:]
        return r[4]

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.COLONNES[section]
        return None

    def chemin(self, ligne):
        nom, d = self.lignes[ligne][:2]
        return joindre(d, nom)

    def _infos(self, ligne):
        c = self.chemin(ligne)
        if c not in self.infos:
            try:
                st = os.stat(c)
                self.infos[c] = (st.st_size, st.st_mtime)
            except OSError:
                self.infos[c] = (None, None)
        return self.infos[c]

    def _icone(self, ligne):
        nom, d, rep = self.lignes[ligne][:3]
        ext = os.path.splitext(nom)[1].lower()
        cle = "<dossier>" if rep else (joindre(d, nom) if ext in (".exe", ".lnk", ".ico", ".url") else ext)
        if cle not in self.cache_icones:
            self.cache_icones[cle] = (self.icones.icon(QFileIconProvider.Folder) if rep
                                      else self.icones.icon(QFileInfo(joindre(d, nom))))
        return self.cache_icones[cle]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        nom, d, rep = self.lignes[index.row()][:3]
        col = index.column()
        if col == 5:
            r = self.lignes[index.row()]
            if role == Qt.DisplayRole:
                return f"{r[5]} %" if len(r) > 5 else ""
            if role == Qt.TextAlignmentRole:
                return int(Qt.AlignRight | Qt.AlignVCenter)
            if role == Qt.ToolTipRole:
                return "100 % = le document le plus pertinent pour cette recherche"
            return None
        if col == 4:
            if role in (Qt.DisplayRole, Qt.ToolTipRole):
                e = self.extrait(index.row())
                return e.replace(contenu.DEBUT_SURLIGNE, "").replace(contenu.FIN_SURLIGNE, "")
            if role == Qt.UserRole:
                return self.extrait(index.row())
            return None
        if role == Qt.DisplayRole:
            if col == 0:
                return nom
            if col == 1:
                return d
            if col == 2:
                if rep:
                    return ""
                t = self._infos(index.row())[0]
                return "" if t is None else self.taille_lisible(t)
            if col == 3:
                m = self._infos(index.row())[1]
                return "" if m is None else time.strftime("%d/%m/%Y %H:%M", time.localtime(m))
        elif role == Qt.DecorationRole and col == 0:
            return self._icone(index.row())
        elif role == Qt.FontRole and rep and col == 0:
            return self.police_dossier
        elif role == Qt.TextAlignmentRole and col == 2:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None

    def sort(self, colonne, ordre=Qt.AscendingOrder):
        inverse = ordre == Qt.DescendingOrder
        cles = {0: lambda r: (r[0].lower(), r[1].lower()),
                1: lambda r: (r[1].lower(), r[0].lower()),
                2: lambda r: self._infos_chemin(joindre(r[1], r[0]))[0] or 0,
                3: lambda r: self._infos_chemin(joindre(r[1], r[0]))[1] or 0,
                4: lambda r: (r[4] or "").lower() if len(r) > 4 else "",
                5: lambda r: r[5] if len(r) > 5 else 0}
        self.layoutAboutToBeChanged.emit()
        self.lignes.sort(key=cles[colonne], reverse=inverse)
        self.layoutChanged.emit()

    def _infos_chemin(self, c):
        if c not in self.infos:
            try:
                st = os.stat(c)
                self.infos[c] = (st.st_size, st.st_mtime)
            except OSError:
                self.infos[c] = (None, None)
        return self.infos[c]

    def remplacer(self, lignes):
        self.beginResetModel()
        self.lignes = lignes
        self.infos = {}
        self.endResetModel()


class DelegueExtrait(QStyledItemDelegate):
    """Colonne Extrait : les mots trouvés en gras."""

    def paint(self, painter, option, index):
        texte = index.data(Qt.UserRole) or ""
        self.initStyleOption(option, index)
        option.text = ""
        vue = option.widget
        style = vue.style() if vue else QApplication.style()
        style.drawControl(QStyle.CE_ItemViewItem, option, painter, vue)
        selection = bool(option.state & QStyle.State_Selected)
        actif = bool(option.state & QStyle.State_Active)
        couleur = QColor("black") if selection and actif else (vue.palette().color(QPalette.Text) if vue
                                                                else QColor("black"))
        rect = option.rect.adjusted(4, 0, -4, 0)
        normale = QFont(option.font)
        grasse = QFont(option.font)
        grasse.setBold(True)
        painter.save()
        painter.setClipRect(option.rect)
        painter.setPen(couleur)
        x = rect.left()
        gras = False
        for morceau in re.split(f"([{contenu.DEBUT_SURLIGNE}{contenu.FIN_SURLIGNE}])", texte):
            if morceau == contenu.DEBUT_SURLIGNE:
                gras = True
                continue
            if morceau == contenu.FIN_SURLIGNE:
                gras = False
                continue
            if not morceau:
                continue
            police = grasse if gras else normale
            painter.setFont(police)
            largeur = QFontMetrics(police).horizontalAdvance(morceau)
            painter.drawText(x, rect.top(), max(1, rect.right() - x), rect.height(),
                             int(Qt.AlignLeft | Qt.AlignVCenter | Qt.TextSingleLine), morceau)
            x += largeur
            if x >= rect.right():
                break
        painter.restore()


class PanneauApercu(QWidget):
    """Volet d'aperçu (mode CONTENU) : le texte du document choisi, toutes
    les occurrences surlignées en blé, l'occurrence courante en or ;
    ▲ ▼ (ou Maj+F3 / F3) pour passer de l'une à l'autre."""
    MAX_SURLIGNAGES = 5000

    def __init__(self):
        super().__init__()
        self.titre = QLabel()
        self.titre.setTextFormat(Qt.PlainText)
        self.compteur = QLabel()
        self.btn_prec = QPushButton("▲")
        self.btn_prec.setToolTip("Occurrence précédente (Maj+F3)")
        self.btn_suiv = QPushButton("▼")
        self.btn_suiv.setToolTip("Occurrence suivante (F3)")
        for b in (self.btn_prec, self.btn_suiv):
            b.setFocusPolicy(Qt.NoFocus)
        self.btn_prec.clicked.connect(self.precedent)
        self.btn_suiv.clicked.connect(self.suivant)
        self.texte = QPlainTextEdit()
        self.texte.setReadOnly(True)
        self.texte.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        haut = QHBoxLayout()
        haut.setContentsMargins(4, 2, 4, 2)
        haut.setSpacing(4)
        haut.addWidget(self.titre, 1)
        haut.addWidget(self.compteur)
        haut.addWidget(self.btn_prec)
        haut.addWidget(self.btn_suiv)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addLayout(haut)
        lay.addWidget(self.texte, 1)
        self.positions = []          # (début, fin) en unités UTF-16 (celles de Qt)
        self.courant = -1
        self.couleur = QColor("#F5DEB3")
        self.couleur_courant = QColor("#DAA520")
        self.vider()

    def appliquer_style(self, styles):
        self.texte.setStyleSheet(styles.get("apercu", ""))
        self.titre.setStyleSheet(styles["statut"])
        self.compteur.setStyleSheet(styles["statut"])
        for b in (self.btn_prec, self.btn_suiv):
            b.setStyleSheet(styles["bouton"])
        self.couleur = QColor(styles.get("surligne", "#F5DEB3"))
        self.couleur_courant = QColor(styles.get("surligne_courant", "#DAA520"))
        if self.positions:
            self._surligner()

    def vider(self, message=""):
        self.positions, self.courant = [], -1
        self.titre.setText(message)
        self.compteur.setText("")
        self.texte.setExtraSelections([])
        self.texte.setPlainText("")

    def charger(self, chemin, texte_marque):
        """texte_marque : texte avec les mots trouvés entre DEBUT_SURLIGNE et FIN_SURLIGNE."""
        morceaux, positions = [], []
        pos = 0               # en unités UTF-16, comme les positions de Qt
        dedans = False
        for m in re.split(f"([{contenu.DEBUT_SURLIGNE}{contenu.FIN_SURLIGNE}])", texte_marque):
            if m == contenu.DEBUT_SURLIGNE:
                dedans, debut = True, pos
                continue
            if m == contenu.FIN_SURLIGNE:
                if dedans:
                    positions.append((debut, pos))
                dedans = False
                continue
            morceaux.append(m)
            pos += len(m.encode("utf-16-le")) // 2
        self.titre.setText(chemin)
        self.texte.setPlainText("".join(morceaux))
        self.positions = positions
        self.courant = 0 if positions else -1
        self._surligner()
        if positions:
            self._montrer()
        else:
            self.compteur.setText("aucune occurrence" if texte_marque else "texte non disponible")

    def _surligner(self):
        selections = []
        for i, (d, f) in enumerate(self.positions[:self.MAX_SURLIGNAGES]):
            s = QTextEdit.ExtraSelection()
            fmt = QTextCharFormat()
            fmt.setBackground(self.couleur_courant if i == self.courant else self.couleur)
            fmt.setForeground(QColor("black"))
            s.format = fmt
            c = QTextCursor(self.texte.document())
            c.setPosition(d)
            c.setPosition(f, QTextCursor.KeepAnchor)
            s.cursor = c
            selections.append(s)
        self.texte.setExtraSelections(selections)

    def _montrer(self):
        d, f = self.positions[self.courant]
        c = self.texte.textCursor()
        c.setPosition(d)
        self.texte.setTextCursor(c)
        self.texte.centerCursor()
        self.compteur.setText(f"{self.courant + 1} / {len(self.positions)}")

    def suivant(self):
        if self.positions:
            self.courant = (self.courant + 1) % len(self.positions)
            self._surligner()
            self._montrer()

    def precedent(self):
        if self.positions:
            self.courant = (self.courant - 1) % len(self.positions)
            self._surligner()
            self._montrer()


class VueResultats(QTreeView):
    def __init__(self, fenetre):
        super().__init__()
        self.fenetre = fenetre
        self.setRootIsDecorated(False)
        self.setUniformRowHeights(True)
        self.setAllColumnsShowFocus(True)
        self.setSortingEnabled(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setFont(QFont("Verdana", 8))

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            if ev.modifiers() & Qt.ControlModifier:
                self.fenetre.ouvrir_fichier()
            else:
                self.fenetre.afficher()
        elif ev.key() == Qt.Key_Escape:
            self.fenetre.champ.setFocus()
            self.fenetre.champ.selectAll()
        elif ev.key() == Qt.Key_Up and self.currentIndex().row() <= 0:
            self.fenetre.champ.setFocus()
        else:
            super().keyPressEvent(ev)

    def mouseDoubleClickEvent(self, ev):
        # Double-clic : un FICHIER s'ouvre directement (comme Ctrl+Entrée) ;
        # un DOSSIER s'affiche dans la fenêtre active d'EXPLORATEUR.
        if self.indexAt(ev.position().toPoint()).isValid():
            _, rep = self.fenetre._courant()
            if rep:
                self.fenetre.afficher()
            else:
                self.fenetre.ouvrir_fichier()

    def startDrag(self, actions):
        # Glisser = COPIER, comme dans les fenêtres d'EXPLORATEUR.
        chemins = self.fenetre.chemins_selectionnes()
        if not chemins:
            return
        from glisser import glisser_windows      # glisser de Windows : de vrais fichiers
        if glisser_windows(int(self.window().winId()), chemins):
            self.setState(QAbstractItemView.NoState)
            return
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(c) for c in chemins])
        md.setData('application/x-qt-windows-mime;value="Preferred DropEffect"', QByteArray((1).to_bytes(4, "little")))
        drag = QDrag(self)
        drag.setMimeData(md)
        drag.exec(Qt.CopyAction, Qt.CopyAction)


class FenetreRecherche(QWidget):
    """Fenêtre de résultats, façon Everything. Elle reste au-dessus
    d'EXPLORATEUR et garde sa taille/position."""

    AIDE_NOMS = "Rechercher dans les NOMS de tous les disques…  (mots séparés par des espaces ; \\ pour le chemin ; * ? jokers)"
    AIDE_CONTENU = ("Rechercher dans le TEXTE des documents…  (« factur » trouve « facture » ; \"expression exacte\" ; "
                    "edf OU engie ; SAUF mot ou -mot ; contrat PROCHE résiliation ; \\ pour le chemin)")

    def __init__(self, principale, moteur, styles, contenu_recherche=None):
        # Fenêtre normale et non « outil » (10/12/2026, demandé) : la vraie barre
        # de titre de Windows, dont le titre est en gras avec le thème classique
        # (celle d'une fenêtre outil est petite et maigre). Rattachée à
        # EXPLORATEUR : pas de bouton à elle dans la barre des tâches.
        super().__init__(principale, Qt.Window)
        self.principale = principale
        self.moteur = moteur
        self.contenu = contenu_recherche
        self.mode = "noms"
        self.styles = styles
        self.setWindowTitle("RECHERCHE")
        self.resize(1000, 600)
        self.generation = 0
        self.trop = False
        self.etat_contenu = (0, "")

        self.champ = QLineEdit()
        self.champ.setPlaceholderText(self.AIDE_NOMS)
        self.champ.setClearButtonEnabled(True)
        self.champ.textChanged.connect(lambda _: self.minuterie.start())
        self.champ.returnPressed.connect(self._entree_champ)
        self.champ.installEventFilter(self)

        # NOMS / CONTENU : où chercher (le bouton choisi est en or).
        self.btn_noms = QPushButton("NOMS")
        self.btn_noms.setToolTip("Chercher dans les noms des fichiers et dossiers (Ctrl+1)")
        self.btn_contenu = QPushButton("CONTENU")
        self.btn_contenu.setToolTip("Chercher dans le texte des documents : PDF, Word, Excel, PowerPoint,\n"
                                    "LibreOffice, mails, texte… de tout le PC (Ctrl+2)")
        self.groupe_mode = QButtonGroup(self)
        for b in (self.btn_noms, self.btn_contenu):
            b.setCheckable(True)
            b.setFocusPolicy(Qt.NoFocus)
            self.groupe_mode.addButton(b)
        self.btn_noms.setChecked(True)
        self.btn_noms.clicked.connect(lambda: self.changer_mode("noms"))
        self.btn_contenu.clicked.connect(lambda: self.changer_mode("contenu"))
        if self.contenu is None:
            self.btn_contenu.hide()
            self.btn_noms.hide()

        self.modele = ModeleResultats(styles["taille_lisible"])
        if self.contenu is not None:
            self.modele.fournir_extrait = lambda ident: self.contenu.extrait(self.champ.text(), ident)
        self.vue = VueResultats(self)
        self.vue.setModel(self.modele)
        self.vue.setItemDelegateForColumn(4, DelegueExtrait(self.vue))
        en_tete = self.vue.header()
        en_tete.setStretchLastSection(False)
        en_tete.setSectionResizeMode(0, QHeaderView.Interactive)
        en_tete.setSectionResizeMode(1, QHeaderView.Stretch)
        en_tete.resizeSection(0, 320)
        en_tete.resizeSection(2, 80)
        en_tete.resizeSection(3, 120)
        self.vue.setColumnHidden(4, True)
        en_tete.moveSection(en_tete.visualIndex(5), 2)      # Pertinence entre Dossier et Taille
        en_tete.resizeSection(5, 80)
        self.vue.setColumnHidden(5, True)
        self.vue.sortByColumn(0, Qt.AscendingOrder)
        self.vue.customContextMenuRequested.connect(self._menu)
        self.vue.selectionModel().currentRowChanged.connect(lambda *_: self.minuterie_apercu.start())

        # Volet d'aperçu à droite des résultats (mode CONTENU seulement).
        self.apercu = PanneauApercu()
        self.separateur = QSplitter(Qt.Horizontal)
        self.separateur.addWidget(self.vue)
        self.separateur.addWidget(self.apercu)
        self.separateur.setStretchFactor(0, 3)
        self.separateur.setStretchFactor(1, 2)
        self.separateur.setChildrenCollapsible(False)
        self.apercu.hide()
        self.generation_apercu = 0
        self.ident_apercu = None
        self.minuterie_apercu = QTimer(self)
        self.minuterie_apercu.setSingleShot(True)
        self.minuterie_apercu.setInterval(120)       # flèches tenues : seul le dernier document est chargé
        self.minuterie_apercu.timeout.connect(self._charger_apercu)
        self._apercu_pret.connect(self._recevoir_apercu)

        self.statut = QLabel()
        self.btn_reindexer = QPushButton("RÉINDEXER")
        self.btn_reindexer.setToolTip("Reparcourir tous les disques fixes (en arrière-plan).\n"
                                      "Utile si des fichiers ont changé pendant qu'EXPLORATEUR était fermé.")
        self.btn_reindexer.clicked.connect(self.moteur.reindexer)

        # Mails .eml (09/12/2026, demandé) : OUVRIR EN HTML (navigateur, pour
        # ceux qui n'ont pas COURRIER ADRIEN) et OUVRIR DANS COURRIER ADRIEN,
        # grisé sans COURRIER ADRIEN ou pour un mail qui n'est pas dans ses comptes.
        self.btn_html = QPushButton("OUVRIR EN HTML")
        self.btn_html.setFocusPolicy(Qt.NoFocus)
        self.btn_html.clicked.connect(lambda: self._ouvrir_mail("html"))
        self.btn_courrier = QPushButton("OUVRIR DANS COURRIER ADRIEN")
        self.btn_courrier.setFocusPolicy(Qt.NoFocus)
        self.btn_courrier.clicked.connect(lambda: self._ouvrir_mail("courrier"))
        self.vue.selectionModel().currentRowChanged.connect(lambda *_: self._maj_boutons_mail())
        self.modele.modelReset.connect(self._maj_boutons_mail)
        self._maj_boutons_mail()

        bas = QHBoxLayout()
        bas.setContentsMargins(4, 2, 4, 2)
        bas.addWidget(self.statut, 1)
        # FERMER en bas à droite, comme dans toutes les fenêtres (09/12/2026, demandé).
        self.btn_fermer = QPushButton("FERMER")
        self.btn_fermer.setToolTip("Fermer la fenêtre RECHERCHE (Échap)")
        self.btn_fermer.setFocusPolicy(Qt.NoFocus)
        self.btn_fermer.clicked.connect(self.close)
        bas.addSpacing(10)
        bas.addWidget(self.btn_fermer)

        # Barre de boutons en haut (10/12/2026, demandé) : MAIL à gauche,
        # NOMS / CONTENU / RÉINDEXER à droite ; le champ de recherche dessous.
        self.lbl_mail = QLabel("MAIL :")
        self.btn_reindexer.setFocusPolicy(Qt.NoFocus)
        barre = QHBoxLayout()
        barre.setContentsMargins(4, 4, 4, 4)
        barre.setSpacing(4)
        barre.addWidget(self.lbl_mail)
        barre.addWidget(self.btn_html)
        barre.addWidget(self.btn_courrier)
        barre.addStretch(1)
        barre.addWidget(self.btn_noms)
        barre.addWidget(self.btn_contenu)
        barre.addSpacing(10)
        barre.addWidget(self.btn_reindexer)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addLayout(barre)
        lay.addWidget(self.champ)
        lay.addWidget(self.separateur, 1)
        lay.addLayout(bas)

        self.minuterie = QTimer(self)
        self.minuterie.setSingleShot(True)
        self.minuterie.setInterval(150)
        self.minuterie.timeout.connect(self.lancer)
        self._resultats_prets.connect(self._recevoir)
        self.etat_index = ""
        moteur.etat_change.connect(self._etat_index)
        moteur.index_change.connect(lambda: self.mode == "noms" and self.champ.text().strip()
                                    and self.minuterie.start())
        # Avancement de la lecture des documents, en mode CONTENU.
        self.minuterie_etat = QTimer(self)
        self.minuterie_etat.setInterval(3000)
        self.minuterie_etat.timeout.connect(self._maj_etat_contenu)
        QShortcut(QKeySequence("Escape"), self, activated=self.close)
        QShortcut(QKeySequence("Ctrl+1"), self, activated=lambda: self.changer_mode("noms"))
        QShortcut(QKeySequence("Ctrl+2"), self, activated=lambda: self.changer_mode("contenu"))
        QShortcut(QKeySequence("F3"), self, activated=self.apercu.suivant)
        QShortcut(QKeySequence("Shift+F3"), self, activated=self.apercu.precedent)
        self.appliquer_style(styles)
        self.maj_statut()

    def appliquer_style(self, styles):
        self.styles = styles
        self.setStyleSheet(styles["fenetre"])
        self.champ.setStyleSheet(styles["champ"])
        self.vue.setStyleSheet(styles["liste"])
        self.statut.setStyleSheet(styles["statut"])
        self.btn_reindexer.setStyleSheet(styles["bouton"])
        self.btn_fermer.setStyleSheet(styles["bouton"])
        gris = ("QPushButton:disabled { background-color: #B4B4B4; color: #EEEEEE;"
                " border-bottom: 3px solid #8C8C8C; border-right: 2px solid #8C8C8C; }")
        self.btn_html.setStyleSheet(styles["bouton"] + gris)
        self.btn_courrier.setStyleSheet(styles["bouton"] + gris)
        self.lbl_mail.setStyleSheet(f"color: {styles.get('texte', '#000')}; font-family: Verdana;"
                                    " font-size: 11px; font-weight: bold; padding-right: 2px;")
        self.apercu.appliquer_style(styles)
        self._style_modes()

    def _style_modes(self):
        for b in (self.btn_noms, self.btn_contenu):
            b.setStyleSheet(self.styles.get("bouton_or", self.styles["bouton"]) if b.isChecked()
                            else self.styles["bouton"])

    def changer_mode(self, mode):
        if self.contenu is None:
            mode = "noms"
        (self.btn_contenu if mode == "contenu" else self.btn_noms).setChecked(True)
        self._style_modes()
        if mode == self.mode:
            return
        self.mode = mode
        contenu_ = mode == "contenu"
        self.champ.setPlaceholderText(self.AIDE_CONTENU if contenu_ else self.AIDE_NOMS)
        self.btn_reindexer.setVisible(not contenu_)
        en_tete = self.vue.header()
        self.vue.setColumnHidden(4, not contenu_)
        self.vue.setColumnHidden(5, not contenu_)
        self.apercu.setVisible(contenu_)
        self.apercu.vider()
        self.ident_apercu = None
        if contenu_:
            en_tete.setSectionResizeMode(1, QHeaderView.Interactive)
            en_tete.setSectionResizeMode(4, QHeaderView.Stretch)
            en_tete.resizeSection(0, 220)
            en_tete.resizeSection(1, 180)
            self.vue.sortByColumn(5, Qt.DescendingOrder)     # les plus pertinents d'abord
            self._maj_etat_contenu()
            self.minuterie_etat.start()
        else:
            en_tete.setSectionResizeMode(4, QHeaderView.Interactive)
            en_tete.setSectionResizeMode(1, QHeaderView.Stretch)
            en_tete.resizeSection(0, 320)
            self.vue.sortByColumn(0, Qt.AscendingOrder)
            self.minuterie_etat.stop()
        self.modele.remplacer([])
        self.trop = False
        self.lancer()
        self.maj_statut()
        self.champ.setFocus()

    # --- volet d'aperçu (chargé dans un thread : la liste reste fluide) --------
    _apercu_pret = Signal(int, int, str, str)

    def _charger_apercu(self):
        if self.mode != "contenu" or not self.apercu.isVisible():
            return
        i = self.vue.currentIndex()
        if not i.isValid() or len(self.modele.lignes[i.row()]) < 5:
            self.ident_apercu = None
            self.apercu.vider()
            return
        ident = self.modele.lignes[i.row()][3]
        if ident == self.ident_apercu:
            return
        self.ident_apercu = ident
        chemin = self.modele.chemin(i.row())
        saisie = self.champ.text()
        self.generation_apercu += 1
        gen = self.generation_apercu

        def travail():
            texte = self.contenu.texte_surligne(saisie, ident)
            if gen == self.generation_apercu:
                self._apercu_pret.emit(gen, ident, chemin, texte)
        threading.Thread(target=travail, daemon=True).start()

    def _recevoir_apercu(self, gen, ident, chemin, texte):
        if gen == self.generation_apercu:
            self.apercu.charger(chemin, texte)

    def _maj_etat_contenu(self):
        if self.contenu is not None and self.isVisible():
            self.etat_contenu = self.contenu.etat()
            self.maj_statut()

    def eventFilter(self, obj, ev):
        if obj is self.champ and ev.type() == ev.Type.KeyPress and ev.key() == Qt.Key_Down:
            self._aller_liste()
            return True
        return super().eventFilter(obj, ev)

    def ouvrir(self, texte=None):
        self.moteur.demarrer()
        if self.mode == "contenu":
            self.minuterie_etat.start()
            QTimer.singleShot(0, self._maj_etat_contenu)
        if texte is not None:
            self.champ.setText(texte)
        self.show()
        self.raise_()
        self.activateWindow()
        self.champ.setFocus()
        self.champ.selectAll()

    def _entree_champ(self):
        self.lancer()
        self._aller_liste()

    def _aller_liste(self):
        if self.modele.rowCount():
            self.vue.setFocus()
            if not self.vue.currentIndex().isValid():
                self.vue.setCurrentIndex(self.modele.index(0, 0))

    # --- recherche dans un thread : la frappe n'est jamais bloquée ------------
    def lancer(self):
        self.generation += 1
        gen = self.generation
        requete = self.champ.text()
        mode = self.mode

        def travail():
            if mode == "contenu":
                res, trop = self.contenu.chercher(requete, lambda: gen != self.generation)
            else:
                res, trop = self.moteur.chercher(requete, lambda: gen != self.generation)
            if gen == self.generation:
                self._resultats_prets.emit(gen, res, trop)
        threading.Thread(target=travail, daemon=True).start()

    _resultats_prets = Signal(int, list, bool)

    def _recevoir(self, gen, res, trop):
        if gen != self.generation:
            return
        self.trop = trop
        self.modele.remplacer(res)
        en_tete = self.vue.header()
        self.modele.sort(en_tete.sortIndicatorSection(), en_tete.sortIndicatorOrder())
        self.maj_statut()
        if self.mode == "contenu":
            # Nouvelle recherche : l'aperçu montre le premier document.
            self.ident_apercu = None
            if self.modele.rowCount():
                self.vue.setCurrentIndex(self.modele.index(0, 0))
                self.minuterie_apercu.start()
            else:
                self.apercu.vider()

    def _etat_index(self, texte):
        self.etat_index = texte
        self.maj_statut()

    def maj_statut(self):
        n = self.modele.rowCount()
        if self.mode == "contenu":
            lus, etat = self.etat_contenu
            index = f"{lus:,} documents lus".replace(",", " ")
            if etat:
                index += f" — lecture en cours ({etat}), résultats partiels"
            if not self.champ.text().strip():
                self.statut.setText(index)
            elif self.trop:
                self.statut.setText(f"plus de {n:,} documents : précisez la recherche".replace(",", " ")
                                    + f"    —    {index}")
            else:
                self.statut.setText(f"{n:,} document{'s' if n > 1 else ''}".replace(",", " ") + f"    —    {index}")
            return
        if not self.champ.text().strip():
            resultats = f"{self.moteur.total():,} éléments indexés".replace(",", " ")
        elif self.trop:
            resultats = f"plus de {n:,} résultats : précisez la recherche".replace(",", " ")
        else:
            resultats = f"{n:,} résultat{'s' if n > 1 else ''}".replace(",", " ")
        self.statut.setText(resultats + (f"    —    {self.etat_index}" if self.etat_index else ""))

    # --- actions ------------------------------------------------------------
    def chemins_selectionnes(self):
        lignes = sorted({i.row() for i in self.vue.selectionModel().selectedIndexes()})
        return [self.modele.chemin(r) for r in lignes]

    def _courant(self):
        i = self.vue.currentIndex()
        return (self.modele.chemin(i.row()), self.modele.lignes[i.row()][2]) if i.isValid() else (None, False)

    def afficher(self, nouvelle_fenetre=False):
        """Entrée (ou double-clic sur un dossier) : le dossier s'ouvre dans la fenêtre active
        d'EXPLORATEUR ; pour un fichier, on ouvre son dossier et on le sélectionne."""
        chemin, rep = self._courant()
        if chemin is None:
            return
        self.principale.montrer_chemin(chemin, rep, nouvelle_fenetre)

    def ouvrir_fichier(self):
        chemin, _ = self._courant()
        if chemin:
            if self.mode == "contenu" and self._ouvrir_dans_tableur(chemin):
                return
            try:
                os.startfile(chemin)
            except OSError:
                pass

    def _ouvrir_dans_tableur(self, chemin):
        """Tableau trouvé par son CONTENU et ouvert par TABLEUR ADRIEN (10/12/2026,
        demandé) : TABLEUR reçoit les mots cherchés (--chercher) et va
        directement à la ligne qui les contient, au lieu d'ouvrir en haut du
        fichier et d'obliger à chercher une seconde fois."""
        if os.path.splitext(chemin)[1].lower() not in (".xls", ".xlsx", ".xlsm", ".csv"):
            return False
        mots = contenu.mots_cles(self.champ.text())
        commande = commande_ouverture(chemin)
        if not mots or "tableur" not in commande.lower():
            return False
        m = re.match(r'\s*"([^"]+)"|\s*(\S+)', commande)
        exe = m and (m.group(1) or m.group(2))
        if not exe or not os.path.isfile(exe):
            return False
        try:
            import subprocess
            subprocess.Popen([exe, chemin, "--chercher", " ".join(mots)],
                             cwd=os.path.dirname(exe), close_fds=True)
            return True
        except OSError:
            return False

    def _maj_boutons_mail(self):
        chemin, rep = self._courant()
        mail = bool(chemin) and not rep and mail_html.est_mail(chemin)
        self.btn_html.setEnabled(mail)
        self.btn_html.setToolTip("Ouvrir le mail sélectionné dans le navigateur, en page HTML\n"
                                 "(pour ceux qui n'ont pas COURRIER ADRIEN)" if mail
                                 else "Sélectionnez un mail (.eml) dans la liste")
        if not mail_html.courrier_installe():
            ok, aide = False, "COURRIER ADRIEN n'est pas installé sur ce PC"
        elif not mail:
            ok, aide = False, "Sélectionnez un mail (.eml) dans la liste"
        elif not mail_html.courrier_peut_ouvrir(chemin):
            ok, aide = False, ("Ce mail ne fait pas partie des comptes de COURRIER ADRIEN\n"
                               "(il n'est pas dans C:\\COURRIER\\Storage) : utilisez OUVRIR EN HTML")
        else:
            ok, aide = True, "Ouvrir le mail sélectionné dans COURRIER ADRIEN, dans son compte et son dossier"
        self.btn_courrier.setEnabled(ok)
        self.btn_courrier.setToolTip(aide)

    def _ouvrir_mail(self, facon):
        chemin, _ = self._courant()
        if not chemin:
            return
        try:
            erreur = (mail_html.ouvrir_dans_courrier(chemin) if facon == "courrier"
                      else mail_html.ouvrir_en_html(chemin))
        except Exception as e:
            erreur = f"Erreur inattendue :\n{type(e).__name__} : {e}"
        if erreur:
            QMessageBox.information(self, "Ouvrir le mail", erreur)

    def _menu(self, pos):
        if not self.vue.indexAt(pos).isValid():
            return
        menu = QMenu(self)
        menu.addAction("Afficher dans la fenêtre active\tEntrée", self.afficher)
        menu.addAction("Afficher dans une nouvelle fenêtre", lambda: self.afficher(True))
        menu.addAction("Ouvrir\tDouble-clic / Ctrl+Entrée", lambda: self.ouvrir_fichier())
        menu.addSeparator()
        menu.addAction("Copier le chemin", lambda: QApplication.clipboard().setText("\n".join(self.chemins_selectionnes())))
        menu.exec(self.vue.viewport().mapToGlobal(pos))
