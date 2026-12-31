# -*- coding: utf-8 -*-
"""Ouverture d'un mail .eml trouvé par la RECHERCHE d'EXPLORATEUR ADRIEN
(demandé le 09/12/2026) : au choix dans COURRIER ADRIEN, ou en HTML dans le
navigateur pour ceux qui n'ont pas COURRIER ADRIEN.

- ouvrir_en_html(chemin) : convertit le .eml en page HTML (en-têtes, texte,
  images intégrées, pièces jointes enregistrées à côté et cliquables) dans
  %TEMP%\\EXPLORATEUR_MAILS, puis l'ouvre dans le navigateur par défaut.
  Les scripts éventuels du mail sont bloqués (Content-Security-Policy).
- courrier_peut_ouvrir(chemin) / ouvrir_dans_courrier(chemin) : un mail du
  cache de COURRIER ADRIEN (C:\\COURRIER\\Storage\\<compte>\\<dossier>\\<n>.eml)
  est confié à COURRIER, qui sélectionne ce mail dans son compte et son
  dossier. COURRIER déjà ouvert : message par le canal local
  « COURRIER2_ouvrir_eml » ; sinon lancement avec --eml <chemin>."""

import os
import re
import html
import base64
import hashlib
import tempfile
import subprocess
import winreg
from email import policy
from email.parser import BytesParser

DOSSIER_COURRIER = r"C:\COURRIER"
STOCKAGE_COURRIER = os.path.join(DOSSIER_COURRIER, "Storage")
CANAL_EML = "COURRIER2_ouvrir_eml"          # versions de COURRIER qui savent ouvrir un .eml
CANAL_ANCIEN = "COURRIER2_instance_unique"  # toute version de COURRIER en marche


def est_mail(chemin):
    return chemin.lower().endswith(".eml")


# ---------------------------------------------------------------------------
# COURRIER ADRIEN
# ---------------------------------------------------------------------------
def _commande_courrier():
    """Commande de lancement de COURRIER : celle que COURRIER a inscrite dans
    Windows pour les liens mailto: ("exe" "script" "%1"), sinon l'exe connu."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Classes\COURRIER.mailto\shell\open\command") as k:
            cmd = winreg.QueryValueEx(k, "")[0]
        morceaux = [m for m in re.findall(r'"([^"]*)"|(\S+)', cmd)]
        args = [a or b for a, b in morceaux]
        args = [a for a in args if a != "%1"]
        if args and os.path.isfile(args[0]):
            return args
    except OSError:
        pass
    for exe in (os.path.join(DOSSIER_COURRIER, "dist", "COURRIER", "COURRIER.exe"),
                os.path.join(DOSSIER_COURRIER, "COURRIER ADRIEN.exe")):
        if os.path.isfile(exe):
            return [exe]
    return None


_installe = None


def courrier_installe():
    """Vrai si COURRIER ADRIEN est installé sur ce PC (vérifié une fois)."""
    global _installe
    if _installe is None:
        _installe = _commande_courrier() is not None
    return _installe


def courrier_peut_ouvrir(chemin):
    """Vrai si ce .eml est un mail du cache de COURRIER ADRIEN et que COURRIER
    est installé sur ce PC."""
    if not est_mail(chemin) or not courrier_installe():
        return False
    try:
        rel = os.path.relpath(os.path.normcase(os.path.abspath(chemin)),
                              os.path.normcase(STOCKAGE_COURRIER))
    except ValueError:  # autre disque
        return False
    return not rel.startswith("..") and len(rel.split(os.sep)) == 3


def _envoyer(canal, texte):
    from PySide6.QtNetwork import QLocalSocket
    s = QLocalSocket()
    s.connectToServer(canal)
    if not s.waitForConnected(300):
        return False
    if texte:
        s.write(texte.encode("utf-8"))
        s.waitForBytesWritten(1000)
    s.disconnectFromServer()
    return True


def ouvrir_dans_courrier(chemin):
    """Confie le mail à COURRIER. Retourne None si c'est fait, sinon le
    message d'erreur à montrer."""
    chemin = os.path.abspath(chemin)
    if _envoyer(CANAL_EML, chemin):
        return None
    if _envoyer(CANAL_ANCIEN, ""):
        return ("COURRIER ADRIEN est ouvert, mais c'est une version qui ne sait pas encore "
                "ouvrir un mail venant d'EXPLORATEUR.\n\nFermez COURRIER ADRIEN puis réessayez "
                "(il sera relancé sur ce mail), ou choisissez « Ouvrir en HTML ».")
    cmd = _commande_courrier()
    if not cmd:
        return "COURRIER ADRIEN n'est pas installé sur ce PC."
    try:
        subprocess.Popen(cmd + ["--eml", chemin], cwd=DOSSIER_COURRIER,
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
    except OSError as e:
        return f"Impossible de lancer COURRIER ADRIEN :\n{e}"
    return None


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------
_STYLE = """
body { font-family: Verdana, sans-serif; font-size: 10pt; margin: 0; background: #ffffff; color: #000; }
#ea-entete { background: #F5DEB3; border-bottom: 2px solid #A52A2A; padding: 10px 16px; }
#ea-entete h1 { font-size: 13pt; margin: 0 0 8px 0; color: #A52A2A; }
#ea-entete table { border-collapse: collapse; font-size: 9pt; }
#ea-entete td { padding: 1px 10px 1px 0; vertical-align: top; }
#ea-entete td.ea-cle { font-weight: bold; white-space: nowrap; }
#ea-pj { margin-top: 8px; font-size: 9pt; }
#ea-pj a { display: inline-block; margin: 2px 6px 2px 0; padding: 2px 8px; border: 1px solid #A52A2A;
           border-radius: 3px; color: #A52A2A; text-decoration: none; background: #fff; }
#ea-corps { padding: 12px 16px; }
#ea-corps pre { white-space: pre-wrap; font-family: Verdana, sans-serif; font-size: 10pt; }
"""


def _nom_sur(nom, deja):
    nom = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", nom or "").strip(" .") or "piece_jointe"
    base, ext = os.path.splitext(nom)
    n, cand = 1, nom
    while cand.lower() in deja:
        n += 1
        cand = f"{base} ({n}){ext}"
    deja.add(cand.lower())
    return cand


def _texte_en_html(texte):
    t = html.escape(texte)
    t = re.sub(r'(https?://[^\s<>"]+)', r'<a href="\1">\1</a>', t)
    return f"<pre>{t}</pre>"


def _corps_html(brut):
    """Garde ce qu'il y a dans <body> (styles de <head> compris) et retire
    les scripts ; la CSP de la page les bloque de toute façon."""
    styles = "".join(re.findall(r"<style\b.*?</style>", brut, flags=re.I | re.S))
    m = re.search(r"<body\b[^>]*>(.*)</body>", brut, flags=re.I | re.S)
    corps = m.group(1) if m else re.sub(r"</?(html|head|body)\b[^>]*>", "", brut, flags=re.I)
    corps = re.sub(r"<script\b.*?</script>", "", corps, flags=re.I | re.S)
    return styles + corps


def ouvrir_en_html(chemin):
    """Convertit le .eml et l'ouvre dans le navigateur. Retourne None si c'est
    fait, sinon le message d'erreur à montrer."""
    try:
        with open(chemin, "rb") as f:
            msg = BytesParser(policy=policy.default).parse(f)
    except OSError as e:
        return f"Impossible de lire ce mail :\n{e}"

    cle = hashlib.sha1(os.path.abspath(chemin).lower().encode("utf-8")).hexdigest()[:12]
    dossier = os.path.join(tempfile.gettempdir(), "EXPLORATEUR_MAILS", cle)
    os.makedirs(dossier, exist_ok=True)

    # Corps : HTML de préférence, sinon texte
    corps = None
    try:
        partie = msg.get_body(preferencelist=("html", "plain"))
        if partie is not None:
            contenu = partie.get_content()
            corps = _corps_html(contenu) if partie.get_content_subtype() == "html" else _texte_en_html(contenu)
    except Exception:
        corps = None
    if corps is None:
        corps = "<p><i>(Ce mail n'a pas de texte lisible.)</i></p>"

    # Images intégrées (cid:) et pièces jointes
    deja, liens_pj = set(), []
    for p in msg.walk():
        if p.is_multipart() or p is msg and not p.get_filename():
            continue
        try:
            donnees = p.get_payload(decode=True)
        except Exception:
            donnees = None
        if not donnees:
            continue
        cid = (p.get("Content-ID") or "").strip().strip("<>")
        if cid and p.get_content_maintype() == "image" and f"cid:{cid}" in corps:
            uri = f"data:{p.get_content_type()};base64,{base64.b64encode(donnees).decode('ascii')}"
            corps = corps.replace(f"cid:{cid}", uri)
            continue
        nom = p.get_filename()
        if not nom and p.get_content_disposition() != "attachment":
            continue  # partie texte/HTML du corps
        nom = _nom_sur(nom or "piece_jointe", deja)
        try:
            with open(os.path.join(dossier, nom), "wb") as f:
                f.write(donnees)
        except OSError:
            continue
        taille = len(donnees)
        t = f"{taille / 1048576:.1f} Mo" if taille >= 1048576 else f"{max(1, taille // 1024)} Ko"
        liens_pj.append(f'<a href="{html.escape(nom)}">📎 {html.escape(nom)} ({t})</a>')

    def ligne(cle_, valeur):
        return (f'<tr><td class="ea-cle">{cle_}</td><td>{html.escape(str(valeur))}</td></tr>'
                if valeur else "")

    sujet = str(msg.get("Subject") or "(sans objet)")
    entete = ("<table>" + ligne("De :", msg.get("From")) + ligne("À :", msg.get("To"))
              + ligne("Cc :", msg.get("Cc")) + ligne("Date :", msg.get("Date")) + "</table>")
    pj = f'<div id="ea-pj"><b>Pièces jointes :</b> {"".join(liens_pj)}</div>' if liens_pj else ""

    page = f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="script-src 'none'; object-src 'none'; frame-src 'none'">
<title>{html.escape(sujet)}</title>
<style>{_STYLE}</style></head>
<body>
<div id="ea-entete"><h1>{html.escape(sujet)}</h1>{entete}{pj}</div>
<div id="ea-corps">{corps}</div>
</body></html>"""
    sortie = os.path.join(dossier, "mail.html")
    try:
        with open(sortie, "w", encoding="utf-8") as f:
            f.write(page)
        os.startfile(sortie)
    except OSError as e:
        return f"Impossible d'ouvrir le mail en HTML :\n{e}"
    return None
