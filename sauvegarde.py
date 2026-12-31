# -*- coding: utf-8 -*-
"""SAUVEGARDE d'EXPLORATEUR ADRIEN : remplace SynchroMagic.

Une seule règle, celle demandée : copier le dossier A vers le dossier B en
- copiant ce qui est nouveau ou PLUS RÉCENT dans A (jamais un fichier plus
  ancien ne remplace un plus récent dans B),
- SUPPRIMANT dans B ce qui n'existe plus dans A.

C'est robocopy (intégré à Windows) qui travaille :
  robocopy A B /MIR /XO /FFT /DCOPY:T /XJ /R:1 /W:1
  /MIR  miroir (copie + suppression dans B de ce qui n'est plus dans A)
  /XO   ne remplace jamais un fichier de B par un plus ancien
  /FFT  tolérance de 2 s sur les dates (clés USB, disques FAT/exFAT, NAS)
  /XJ   ne suit pas les jonctions (pas de boucle)
  /XD   jamais touchés : Corbeille et « System Volume Information » de B

LANCER refait TOUJOURS une simulation (/L) et demande confirmation en
annonçant ce qui sera copié et supprimé."""

import os
import re
import json
import time
import ctypes

from PySide6.QtCore import Qt, QProcess, QTimer
from PySide6.QtGui import QFont, QColor, QBrush
from PySide6.QtWidgets import (QWidget, QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
                               QLineEdit, QPushButton, QTreeWidget, QTreeWidgetItem, QPlainTextEdit,
                               QFileDialog, QMessageBox, QHeaderView, QAbstractItemView)

OPTIONS = ["/MIR", "/XO", "/FFT", "/DCOPY:T", "/XJ", "/R:1", "/W:1", "/NP", "/NDL", "/BYTES",
           "/XD", "$RECYCLE.BIN", "System Volume Information"]
CODE_OEM = f"cp{ctypes.windll.kernel32.GetOEMCP()}"   # encodage de la sortie de robocopy


def lire_resume(sortie):
    """Tableau final de robocopy : lignes Répertoires, Fichiers, Octets, chacune
    Total / Copié / Ignoré / Incompatibilité / ÉCHEC / Extras."""
    lignes = []
    for ligne in sortie.splitlines():
        m = re.match(r"^\s*[^:\d][^:]*:\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*$", ligne)
        if m:
            lignes.append([int(x) for x in m.groups()])
    if len(lignes) < 3:
        return None
    d, f, o = lignes[-3], lignes[-2], lignes[-1]
    return {"dossiers_copies": d[1], "dossiers_supprimes": d[5], "fichiers_copies": f[1],
            "fichiers_supprimes": f[5], "echecs": f[4] + d[4], "octets_copies": o[1], "octets_supprimes": o[5]}


def phrase_resume(r, taille_lisible, simulation):
    if r is None:
        return "Résumé illisible : voir le détail ci-dessous."
    verbe_c, verbe_s = ("à copier", "à supprimer dans B") if simulation else ("copiés", "supprimés dans B")
    t = (f"{r['fichiers_copies']} fichier(s) {verbe_c} ({taille_lisible(r['octets_copies'])})"
         f" · {r['fichiers_supprimes']} fichier(s) et {r['dossiers_supprimes']} dossier(s) {verbe_s}")
    if r["echecs"]:
        t += f" · {r['echecs']} ÉCHEC(S)"
    return t


def verifier(source, destination):
    """Refuse les combinaisons dangereuses pour une copie miroir."""
    s = os.path.normcase(os.path.abspath(source)).rstrip("\\") + "\\"
    d = os.path.normcase(os.path.abspath(destination)).rstrip("\\") + "\\"
    if not os.path.isdir(source):
        return f"Le dossier source A n'existe pas (ou le disque n'est pas branché) :\n{source}"
    if s == d:
        return "A et B sont le même dossier."
    if d.startswith(s) or s.startswith(d):
        return "A et B ne doivent pas être l'un dans l'autre."
    return None


class DialoguePaire(QDialog):
    def __init__(self, parent, paire, styles):
        super().__init__(parent)
        self.setWindowTitle("Sauvegarde")
        self.setMinimumWidth(700)
        self.setStyleSheet(styles["dialogue"])
        self.nom = QLineEdit(paire.get("nom", ""))
        self.source = QLineEdit(paire.get("source", ""))
        self.destination = QLineEdit(paire.get("destination", ""))
        grille = QGridLayout()
        for i, (texte, champ) in enumerate((("Nom", self.nom), ("Source A (l'original)", self.source),
                                            ("Destination B (la copie)", self.destination))):
            grille.addWidget(QLabel(texte), i, 0)
            grille.addWidget(champ, i, 1)
            if i:
                b = QPushButton("…")
                b.setStyleSheet(styles["bouton"])
                b.clicked.connect(lambda _=False, c=champ: self._parcourir(c))
                grille.addWidget(b, i, 2)
        avert = QLabel("⚠  Ce qui n'existe plus dans A sera SUPPRIMÉ de B.")
        avert.setStyleSheet("color: #A52A2A; font-weight: bold;")
        ok = QPushButton("ENREGISTRER")
        ok.setStyleSheet(styles["bouton"])
        ok.clicked.connect(self._valider)
        annuler = QPushButton("ANNULER")
        annuler.setStyleSheet(styles["bouton"])
        annuler.clicked.connect(self.reject)
        bas = QHBoxLayout()
        bas.addWidget(avert, 1)
        bas.addWidget(ok)
        bas.addWidget(annuler)
        lay = QVBoxLayout(self)
        lay.addLayout(grille)
        lay.addLayout(bas)

    def _parcourir(self, champ):
        d = QFileDialog.getExistingDirectory(self, "Choisir le dossier", champ.text() or "C:\\")
        if d:
            champ.setText(os.path.normpath(d))
            if not self.nom.text().strip() and champ is self.source:
                self.nom.setText(os.path.basename(os.path.normpath(d)))

    def _valider(self):
        src, dst = self.source.text().strip().strip('"'), self.destination.text().strip().strip('"')
        if not src or not dst:
            QMessageBox.warning(self, "Sauvegarde", "Il faut un dossier A et un dossier B.")
            return
        probleme = verifier(src, dst)
        if probleme and "n'existe pas" not in probleme:
            QMessageBox.warning(self, "Sauvegarde", probleme)
            return
        self.resultat = {"nom": self.nom.text().strip() or os.path.basename(src.rstrip("\\")),
                         "source": os.path.normpath(src), "destination": os.path.normpath(dst)}
        self.accept()


class FenetreSauvegarde(QWidget):
    def __init__(self, principale, dossier_app, styles):
        super().__init__(principale, Qt.Window)
        self.principale = principale
        self.styles = styles
        self.fichier = os.path.join(dossier_app, "sauvegardes.json")
        self.dossier_journaux = os.path.join(dossier_app, "SAUVEGARDES")
        self.setWindowTitle("SAUVEGARDE  (A → B : plus récent copié, absent de A supprimé de B)")
        self.resize(1100, 650)
        self.paires = []
        self.file = []            # paires restant à traiter
        self.processus = None
        self.mode = None          # "simulation", "confirmation" ou "copie"
        self.sortie = ""

        self.liste = QTreeWidget()
        self.liste.setHeaderLabels(["Nom", "Source A", "Destination B", "Dernière sauvegarde"])
        self.liste.setRootIsDecorated(False)
        self.liste.setSelectionMode(QAbstractItemView.SingleSelection)
        self.liste.itemDoubleClicked.connect(lambda *_: self.modifier())
        self.liste.itemChanged.connect(lambda *_: self._enregistrer())
        en_tete = self.liste.header()
        en_tete.setSectionResizeMode(1, QHeaderView.Stretch)
        en_tete.setSectionResizeMode(2, QHeaderView.Stretch)
        en_tete.resizeSection(0, 180)

        self.boutons = {}
        ligne = QHBoxLayout()
        for cle, texte, action in (("ajouter", "AJOUTER", self.ajouter), ("modifier", "MODIFIER", self.modifier),
                                   ("supprimer", "SUPPRIMER", self.supprimer), (None, None, None),
                                   ("simuler", "SIMULER", lambda: self.demarrer("simulation")),
                                   ("lancer", "LANCER", lambda: self.demarrer("confirmation")),
                                   ("arreter", "ARRÊTER", self.arreter)):
            if cle is None:
                ligne.addStretch(1)
                continue
            b = QPushButton(texte)
            b.clicked.connect(action)
            ligne.addWidget(b)
            self.boutons[cle] = b
        self.boutons["simuler"].setToolTip("Montre ce qui SERAIT copié et supprimé, sans rien toucher")
        self.boutons["lancer"].setToolTip("Simulation, puis confirmation, puis sauvegarde des lignes cochées")

        self.resume = QLabel("Cochez les sauvegardes à faire, puis SIMULER ou LANCER.")
        self.resume.setWordWrap(True)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setFont(QFont("Consolas", 9))
        self.detail.setMaximumBlockCount(20000)

        lay = QVBoxLayout(self)
        lay.addWidget(self.liste, 2)
        lay.addLayout(ligne)
        lay.addWidget(self.resume)
        lay.addWidget(self.detail, 3)
        self.appliquer_style(styles)
        self._charger()
        self._maj_boutons()

    def appliquer_style(self, styles):
        self.styles = styles
        self.setStyleSheet(styles["fenetre"])
        self.liste.setStyleSheet(styles["liste"])
        self.detail.setStyleSheet(styles["detail"])
        self.resume.setStyleSheet(styles["resume"])
        for b in self.boutons.values():
            b.setStyleSheet(styles["bouton"])

    # --- liste des sauvegardes -------------------------------------------------
    def _charger(self):
        try:
            with open(self.fichier, encoding="utf-8") as f:
                self.paires = json.load(f)
        except (OSError, ValueError):
            self.paires = []
        self._remplir()

    def _remplir(self):
        self.liste.blockSignals(True)
        self.liste.clear()
        for p in self.paires:
            it = QTreeWidgetItem([p["nom"], p["source"], p["destination"], p.get("derniere", "")])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked if p.get("cochee", True) else Qt.Unchecked)
            self.liste.addTopLevelItem(it)
        self.liste.blockSignals(False)

    def _enregistrer(self):
        for i, p in enumerate(self.paires):
            it = self.liste.topLevelItem(i)
            if it is not None:
                p["cochee"] = it.checkState(0) == Qt.Checked
        try:
            with open(self.fichier, "w", encoding="utf-8") as f:
                json.dump(self.paires, f, ensure_ascii=False, indent=1)
        except OSError as err:
            QMessageBox.warning(self, "Sauvegarde", f"Enregistrement impossible :\n{err}")

    def ajouter(self):
        # A = fenêtre active, B = fenêtre suivante : le cas le plus courant.
        pr = self.principale
        a = pr.actif.chemin if pr.actif else ""
        vis = pr.visibles()
        b = ""
        if pr.actif in vis and len(vis) > 1:
            b = vis[(vis.index(pr.actif) + 1) % len(vis)].chemin
        d = DialoguePaire(self, {"source": a, "destination": b, "nom": os.path.basename(a.rstrip("\\"))}, self.styles)
        if d.exec():
            self.paires.append(dict(d.resultat, cochee=True))
            self._remplir()
            self._enregistrer()

    def _ligne(self):
        it = self.liste.currentItem()
        return self.liste.indexOfTopLevelItem(it) if it else -1

    def modifier(self):
        i = self._ligne()
        if i < 0:
            return
        d = DialoguePaire(self, self.paires[i], self.styles)
        if d.exec():
            self.paires[i].update(d.resultat)
            self._remplir()
            self._enregistrer()

    def supprimer(self):
        i = self._ligne()
        if i < 0:
            return
        if QMessageBox.question(self, "Sauvegarde", f"Retirer « {self.paires[i]['nom']} » de la liste ?\n"
                                "(Aucun fichier n'est touché.)") == QMessageBox.Yes:
            del self.paires[i]
            self._remplir()
            self._enregistrer()

    # --- exécution ----------------------------------------------------------
    def _maj_boutons(self):
        occupe = self.processus is not None
        for cle in ("ajouter", "modifier", "supprimer", "simuler", "lancer"):
            self.boutons[cle].setEnabled(not occupe)
        self.boutons["arreter"].setEnabled(occupe)
        self.liste.setEnabled(not occupe)

    def demarrer(self, mode):
        self._enregistrer()
        cochees = [p for p in self.paires if p.get("cochee", True)]
        if not cochees:
            QMessageBox.information(self, "Sauvegarde", "Aucune sauvegarde cochée.")
            return
        for p in cochees:
            probleme = verifier(p["source"], p["destination"])
            if probleme:
                QMessageBox.warning(self, "Sauvegarde", f"« {p['nom']} » : {probleme}")
                return
        self.detail.clear()
        self.file = list(cochees)
        self.mode = mode
        self._suivante()

    def _suivante(self):
        if not self.file:
            self.processus = None
            self._maj_boutons()
            return
        p = self.file[0]
        simulation = self.mode in ("simulation", "confirmation")
        self.paire = p
        self.sortie = ""
        titre = "SIMULATION" if simulation else "SAUVEGARDE"
        self.detail.appendPlainText(f"===== {titre} : {p['nom']}   {p['source']}  →  {p['destination']}"
                                    f"   ({time.strftime('%d/%m/%Y %H:%M:%S')})")
        self.resume.setText(f"{titre} en cours : {p['nom']}…")
        self.processus = QProcess(self)
        self.processus.setProcessChannelMode(QProcess.MergedChannels)
        self.processus.readyReadStandardOutput.connect(self._lire)
        self.processus.finished.connect(self._fini)
        args = [p["source"], p["destination"]] + OPTIONS + (["/L"] if simulation else [])
        self.processus.start("robocopy", args)
        self._maj_boutons()

    def _lire(self):
        texte = bytes(self.processus.readAllStandardOutput().data()).decode(CODE_OEM, "replace")
        self.sortie += texte
        lignes = [l for l in texte.replace("\r", "").split("\n") if l.strip()]
        if lignes:
            self.detail.appendPlainText("\n".join(lignes))

    def _fini(self, code, _statut):
        self._lire()
        p = self.paire
        simulation = self.mode in ("simulation", "confirmation")
        resume = lire_resume(self.sortie)
        phrase = phrase_resume(resume, self.styles["taille_lisible"], simulation)
        if code >= 8:
            phrase += f"  —  robocopy signale des erreurs (code {code}) : voir le détail."
        self.detail.appendPlainText(f"----- {p['nom']} : {phrase}\n")
        self.resume.setText(f"{p['nom']} : {phrase}")
        self.processus = None

        if self.mode == "confirmation":
            # Simulation faite : on montre les chiffres et on demande.
            if resume and resume["fichiers_copies"] == 0 and resume["fichiers_supprimes"] == 0 \
                    and resume["dossiers_supprimes"] == 0 and resume["dossiers_copies"] == 0:
                self.detail.appendPlainText(f"----- {p['nom']} : déjà à jour, rien à faire.\n")
                self._noter(p)
                self.file.pop(0)
                QTimer.singleShot(0, self._suivante)
                return
            rep = QMessageBox.question(self, "Sauvegarde",
                                       f"{p['nom']}\n{p['source']}  →  {p['destination']}\n\n{phrase}\n\nLancer la sauvegarde ?",
                                       QMessageBox.Yes | QMessageBox.No)
            if rep == QMessageBox.Yes:
                self.mode = "copie"
                QTimer.singleShot(0, self._suivante)       # même paire, pour de vrai
            else:
                self.detail.appendPlainText(f"----- {p['nom']} : annulée.\n")
                self.file.pop(0)
                QTimer.singleShot(0, self._suivante)
            return
        if self.mode == "copie":
            self._journal(p)
            if code < 8:
                self._noter(p)
            self.file.pop(0)
            self.mode = "confirmation"                      # la paire suivante repasse par la simulation
            QTimer.singleShot(0, self._suivante)
            return
        self.file.pop(0)
        QTimer.singleShot(0, self._suivante)

    def _noter(self, p):
        p["derniere"] = time.strftime("%d/%m/%Y %H:%M")
        self._remplir()
        self._enregistrer()

    def _journal(self, p):
        try:
            os.makedirs(self.dossier_journaux, exist_ok=True)
            nom = re.sub(r'[\\/:*?"<>|]', "_", p["nom"])
            with open(os.path.join(self.dossier_journaux, f"{time.strftime('%Y%m%d_%H%M%S')} {nom}.txt"),
                      "w", encoding="utf-8") as f:
                f.write(f"{p['source']}  ->  {p['destination']}\n\n{self.sortie}")
        except OSError:
            pass

    def arreter(self):
        if self.processus is not None:
            self.file = []
            self.processus.kill()
            self.detail.appendPlainText("----- ARRÊTÉ à la demande.")

    def closeEvent(self, ev):
        if self.processus is not None and not getattr(self, "sans_question", False):
            if QMessageBox.question(self, "Sauvegarde", "Une sauvegarde est en cours. L'arrêter ?") != QMessageBox.Yes:
                ev.ignore()
                return
            self.arreter()
        super().closeEvent(ev)
