"""CONTENU d'EXPLORATEUR ADRIEN : recherche dans le TEXTE des fichiers de tout
le PC (PDF, Word, Excel, PowerPoint, LibreOffice, mails .eml/.msg, texte…),
à la façon de Copernic ou de la recherche globale de COURRIER (09/12/2026).

Deux moitiés, sans Qt :
- l'INDEXEUR, un processus à part (pythonw contenu.py --indexer PID DOSSIER),
  lancé par EXPLORATEUR et arrêté seul quand EXPLORATEUR se ferme. Un seul à
  la fois (mutex), même avec plusieurs instances d'EXPLORATEUR. Il tourne en
  priorité « arrière-plan » (processeur ET disque). Processus séparé : un PDF
  abîmé qui ferait planter le lecteur PDF ne peut pas fermer EXPLORATEUR (le
  fichier fautif est noté et sauté au redémarrage suivant).
- la RECHERCHE (classe Recherche), utilisée par la fenêtre RECHERCHE.

L'index est INDEX\\contenu.db (SQLite FTS5, accents et majuscules ignorés).
Le supprimer ne fait rien perdre : il est reconstruit.
Non lus : PDF scannés (images sans texte), fichiers protégés par mot de passe,
fichiers de plus de 40 Mo (seul leur nom est trouvable, par la recherche des noms).
"""

import os
import re
import sys
import time
import ctypes
import sqlite3
import threading
from ctypes import wintypes

NOM_INDEX = "contenu.db"
VERSION_INDEX = "1"
NOM_MUTEX = "Local\\EXPLORATEUR_INDEX_CONTENU"
if getattr(sys, "frozen", False):      # version diffusée : son propre index, donc son propre indexeur
    NOM_MUTEX += "_DIFFUSION"
TAILLE_MAX = 40 * 1024 * 1024          # fichiers plus gros : non lus
TEXTE_MAX = 2_000_000                  # caractères gardés par fichier
PAGES_MAX_PDF = 300
INTERVALLE_PASSE = 6 * 3600            # tour complet d'un disque (rattrape ce qui a échappé à la surveillance)
MAX_RESULTATS = 2000

EXTENSIONS = {
    ".pdf",
    ".docx", ".docm", ".dotx", ".xlsx", ".xlsm", ".xltx", ".pptx", ".ppsx",
    ".odt", ".ods", ".odp",
    ".doc", ".dot", ".xls", ".ppt", ".pps",
    ".txt", ".md", ".csv", ".rtf", ".htm", ".html",
    ".eml", ".msg",
    ".zip", ".7z", ".rar",
}
# Archives (09/12/2026) : le texte des documents qu'elles contiennent est lu
# (un niveau : une archive dans une archive n'est pas ouverte). zip : Python ;
# 7z et rar : 7-Zip, extraits dans un dossier temporaire aussitôt effacé.
ARCHIVES = {".zip", ".7z", ".rar"}
TAILLE_MAX_ARCHIVE = 1024 * 1024 * 1024    # 1 Go
MEMBRES_MAX = 3000                          # documents lus par archive au plus
# 7-Zip installé sur le PC d'abord (tenu à jour par l'utilisateur), sinon celui
# fourni dans la version diffusée (31/12/2026, demandé).
EXES_7ZIP = (r"C:\Program Files\7-Zip\7z.exe", r"C:\Program Files (x86)\7-Zip\7z.exe")
if getattr(sys, "frozen", False):
    EXES_7ZIP += (os.path.join(getattr(sys, "_MEIPASS", ""), "7-Zip", "7z.exe"),)
MDP_FACTICE = "-pEXPLORATEUR_SANS_MOT_DE_PASSE"   # 7-Zip ne demande jamais de mot de passe
PREFIXE_TEMP = "explorateur_contenu_"
DEBUT_MEMBRE, FIN_MEMBRE = "\u27e6", "\u27e7"     # ⟦chemin dans l'archive⟧ devant chaque document

# Dossiers jamais lus (leurs fichiers restent trouvables PAR LE NOM) : Windows,
# programmes, données d'applications, outils de développement. Ils contiennent
# des milliers de petits fichiers techniques qui noieraient les vrais résultats.
EXCLUS_RACINE = {"$recycle.bin", "system volume information", "windows", "windows.old",
                 "program files", "program files (x86)", "programdata", "recovery",
                 "$windows.~bt", "$windows.~ws", "$winreagent", "msocache", "perflogs",
                 "config.msi", "intel", "amd", "nvidia", "drivers"}
EXCLUS_PARTOUT = {"appdata", "node_modules", ".git", ".svn", "__pycache__", "site-packages",
                  "venv", ".venv", "$recycle.bin"}

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.OpenMutexW.restype = wintypes.HANDLE
kernel32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                 wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
kernel32.ReadDirectoryChangesW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, wintypes.BOOL,
                                           wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
                                           ctypes.c_void_p]
kernel32.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
INVALID_HANDLE = wintypes.HANDLE(-1).value
SYNCHRONIZE = 0x00100000


def disques_fixes():
    masque = kernel32.GetLogicalDrives()
    return [chr(65 + i) for i in range(26)
            if masque & (1 << i) and kernel32.GetDriveTypeW(f"{chr(65 + i)}:\\") == 3]


def dossier_exclu(chemin_min):
    """chemin en minuscules. Vrai si ce dossier (ou un parent) n'est pas lu."""
    morceaux = chemin_min.rstrip("\\").split("\\")
    if len(morceaux) > 1 and morceaux[1] in EXCLUS_RACINE:
        return True
    return any(m in EXCLUS_PARTOUT for m in morceaux[1:])


def a_lire(chemin_min):
    """Fichier dont le texte est indexé (extension connue, dossier non exclu)."""
    return (os.path.splitext(chemin_min)[1] in EXTENSIONS
            and not dossier_exclu(os.path.dirname(chemin_min)))


# ---------------------------------------------------------------------------
# Extraction du texte (reprise de la recherche globale de COURRIER)
# ---------------------------------------------------------------------------

def _html_vers_texte(html_brut):
    import html as _html
    t = re.sub(r"(?is)<(head|style|script|title)\b.*?</\1\s*>", " ", html_brut)
    t = re.sub(r"(?is)<!--.*?-->", " ", t)
    t = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d|table|blockquote)\s*>", "\n", t)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    return _html.unescape(t)


def _xml_vers_texte(xml_brut, fins_paragraphe=()):
    import html as _html
    t = xml_brut
    for fin in fins_paragraphe:
        t = t.replace(fin, fin + "\n")
    t = re.sub(r"<[^>]+>", " ", t)
    return _html.unescape(t)


def _decoder(donnees, charset=None):
    if donnees[:3] == b"\xef\xbb\xbf":
        donnees = donnees[3:]
    elif donnees[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return donnees.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for enc in ([charset] if charset else []) + ["utf-8", "cp1252"]:
        try:
            return donnees.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return donnees.decode("latin-1", errors="replace")


def _flux_ole(donnees):
    """{nom: octets} des flux d'un fichier Office ancien (OLE2) : .doc, .xls,
    .ppt, .msg. Lecture maison, sans Office installé (comme COURRIER)."""
    import struct
    if donnees[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ValueError("pas un fichier OLE")
    taille_secteur = 1 << struct.unpack_from("<H", donnees, 0x1E)[0]
    taille_mini = 1 << struct.unpack_from("<H", donnees, 0x20)[0]
    (nb_fat, premier_rep, _tr, seuil_mini, premier_minifat, nb_minifat,
     premier_difat, nb_difat) = struct.unpack_from("<IIIIIIII", donnees, 0x2C)
    nb_secteurs = (len(donnees) - taille_secteur) // taille_secteur + 1

    def secteur(n):
        debut = (n + 1) * taille_secteur
        return donnees[debut:debut + taille_secteur]

    difat = list(struct.unpack_from("<109I", donnees, 0x4C))
    n, vus = premier_difat, 0
    while n < 0xFFFFFFFA and vus < nb_difat and n < nb_secteurs:
        valeurs = struct.unpack(f"<{taille_secteur // 4}I", secteur(n))
        difat.extend(valeurs[:-1])
        n, vus = valeurs[-1], vus + 1
    fat = []
    for s in difat[:nb_fat]:
        if s >= 0xFFFFFFFA:
            break
        fat.extend(struct.unpack(f"<{taille_secteur // 4}I", secteur(s)))

    def chaine(debut, table, lire, taille_bloc):
        morceaux, n, garde = [], debut, 0
        while n < len(table) and n < 0xFFFFFFFA and garde <= len(table):
            morceaux.append(lire(n))
            n, garde = table[n], garde + 1
        return b"".join(morceaux)

    repertoire = chaine(premier_rep, fat, secteur, taille_secteur)
    entrees = []
    for i in range(0, len(repertoire) - 127, 128):
        e = repertoire[i:i + 128]
        lg = struct.unpack_from("<H", e, 64)[0]
        nom = e[:max(0, lg - 2)].decode("utf-16-le", errors="replace")
        entrees.append((nom, e[66], struct.unpack_from("<I", e, 116)[0],
                        struct.unpack_from("<I", e, 120)[0]))
    if not entrees:
        raise ValueError("répertoire vide")
    _n, _t, debut_racine, taille_racine = entrees[0]
    flux_mini = chaine(debut_racine, fat, secteur, taille_secteur)[:taille_racine]
    minifat = []
    if nb_minifat:
        brut = chaine(premier_minifat, fat, secteur, taille_secteur)
        minifat = list(struct.unpack(f"<{len(brut) // 4}I", brut[:len(brut) // 4 * 4]))

    def mini(n):
        return flux_mini[n * taille_mini:(n + 1) * taille_mini]

    flux = {}
    for nom, type_entree, debut, taille in entrees[1:]:
        if type_entree != 2 or nom in flux:   # 2 = flux (stream)
            continue
        if taille < seuil_mini:
            flux[nom] = chaine(debut, minifat, mini, taille_mini)[:taille]
        else:
            flux[nom] = chaine(debut, fat, secteur, taille_secteur)[:taille]
    return flux


def _nettoyer_texte_word(t):
    for _ in range(5):
        t2 = re.sub(r"\x13[^\x13\x14\x15]*\x14([^\x13\x14\x15]*)\x15", r"\1", t)
        t2 = re.sub(r"\x13[^\x13\x14\x15]*\x15", "", t2)
        if t2 == t:
            break
        t = t2
    t = t.replace("\r", "\n").replace("\x0b", "\n").replace("\x0c", "\n").replace("\x07", "\t")
    return re.sub(r"[\x00-\x08\x0e-\x1f]", "", t)


def _texte_doc_ancien(donnees):
    """Word 97 à 2003 (table des morceaux du document)."""
    import struct
    flux = _flux_ole(donnees)
    wd = flux.get("WordDocument")
    if not wd or struct.unpack_from("<H", wd, 0)[0] != 0xA5EC:
        raise ValueError("flux WordDocument absent")
    drapeaux = struct.unpack_from("<H", wd, 0x0A)[0]
    if drapeaux & 0x0100:
        raise ValueError("document protégé par mot de passe")
    table = flux.get("1Table" if drapeaux & 0x0200 else "0Table")
    pos = 32
    csw = struct.unpack_from("<H", wd, pos)[0]
    pos += 2 + csw * 2
    cslw = struct.unpack_from("<H", wd, pos)[0]
    pos += 2 + cslw * 4
    pos += 2
    fc_clx, lcb_clx = struct.unpack_from("<II", wd, pos + 33 * 8)
    if not table or not lcb_clx:
        raise ValueError("table des morceaux absente")
    clx = table[fc_clx:fc_clx + lcb_clx]
    i = 0
    while i < len(clx) and clx[i] == 0x01:
        i += 3 + struct.unpack_from("<H", clx, i + 1)[0]
    if i >= len(clx) or clx[i] != 0x02:
        raise ValueError("table des morceaux illisible")
    lcb = struct.unpack_from("<I", clx, i + 1)[0]
    plc = clx[i + 5:i + 5 + lcb]
    nb = (lcb - 4) // 12
    cps = struct.unpack_from(f"<{nb + 1}I", plc, 0)
    morceaux = []
    for k in range(nb):
        fc = struct.unpack_from("<I", plc, (nb + 1) * 4 + k * 8 + 2)[0]
        nb_car = cps[k + 1] - cps[k]
        if nb_car <= 0:
            continue
        if fc & 0x40000000:
            debut = (fc & 0x3FFFFFFF) // 2
            morceaux.append(wd[debut:debut + nb_car].decode("cp1252", errors="replace"))
        else:
            morceaux.append(wd[fc:fc + 2 * nb_car].decode("utf-16-le", errors="replace"))
    return _nettoyer_texte_word("".join(morceaux))


def _texte_ppt_ancien(donnees):
    """PowerPoint 97 à 2003 : diapositives et commentaires, sans les masques."""
    import struct
    flux = _flux_ole(donnees)
    pp = flux.get("PowerPoint Document")
    if not pp:
        raise ValueError("flux PowerPoint Document absent")
    morceaux = []

    def parcourir(debut, fin, profondeur):
        pos = debut
        while pos + 8 <= fin:
            ver_inst, type_rec, lg = struct.unpack_from("<HHI", pp, pos)
            contenu = pos + 8
            if contenu + lg > fin:
                lg = fin - contenu
            if (ver_inst & 0x0F) == 0x0F:
                if type_rec not in (0x03F8, 0x0FD9) and profondeur < 20:
                    parcourir(contenu, contenu + lg, profondeur + 1)
            elif type_rec == 0x0FA0:
                morceaux.append(pp[contenu:contenu + lg].decode("utf-16-le", errors="replace"))
            elif type_rec == 0x0FA8:
                morceaux.append(pp[contenu:contenu + lg].decode("cp1252", errors="replace"))
            pos = contenu + lg

    parcourir(0, len(pp), 0)
    vus, uniques = set(), []
    for m in morceaux:
        m = re.sub(r"[\x00-\x08\x0e-\x1f]", "", m.replace("\r", "\n").replace("\x0b", "\n")).strip()
        if m and m not in vus:
            vus.add(m)
            uniques.append(m)
    return "\n".join(uniques)


def _texte_msg(donnees):
    """Mail Outlook .msg : sujet, expéditeur, destinataires, texte."""
    flux = _flux_ole(donnees)
    morceaux = []
    for code in ("0037", "0C1A", "0E04", "0E03", "1000"):     # sujet, de, à, cc, texte
        for suffixe, enc in (("001F", "utf-16-le"), ("001E", "cp1252")):
            brut = flux.get(f"__substg1.0_{code}{suffixe}")
            if brut:
                morceaux.append(brut.decode(enc, errors="replace").rstrip("\x00"))
                break
    return "\n".join(morceaux)


def _entete(valeur):
    from email.header import decode_header, make_header
    try:
        return str(make_header(decode_header(valeur or "")))
    except Exception:
        return str(valeur or "")


def _texte_eml(donnees):
    """Mail .eml : sujet, expéditeur, destinataires, texte et texte des PJ."""
    import email
    msg = email.message_from_bytes(donnees)
    morceaux = [_entete(msg.get(c, "")) for c in ("Subject", "From", "To", "Cc")]
    brut, html, pj = [], [], []
    taille_pj = 0
    for part in msg.walk():
        if part.is_multipart():
            continue
        type_mime = (part.get_content_type() or "").lower()
        nom = _entete(part.get_filename() or "")
        dispo = str(part.get("Content-Disposition") or "").lower()
        if nom or dispo.startswith("attachment"):
            if not nom:
                continue
            pj.append(nom)
            ext = os.path.splitext(nom)[1].lower()
            if ext in EXTENSIONS and ext not in (".eml", ".msg") and taille_pj < TEXTE_MAX:
                try:
                    t = extraire_donnees(ext, part.get_payload(decode=True) or b"")
                except Exception:
                    t = ""
                if t:
                    taille_pj += len(t)
                    pj.append(t)
            continue
        if type_mime not in ("text/plain", "text/html"):
            continue
        try:
            d = part.get_payload(decode=True) or b""
        except Exception:
            continue
        (brut if type_mime == "text/plain" else html).append(_decoder(d, part.get_content_charset()))
    corps = "\n".join(brut).strip()
    depuis_html = _html_vers_texte("\n".join(html)) if html else ""
    morceaux.append(corps if len(corps) >= 0.3 * len(depuis_html) else depuis_html)
    morceaux.extend(pj)
    return "\n".join(morceaux)


def _texte_pdf(donnees):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(donnees)
    morceaux, total = [], 0
    try:
        for i in range(min(len(doc), PAGES_MAX_PDF)):
            page = doc[i]
            try:
                tp = page.get_textpage()
                try:
                    t = tp.get_text_range()
                finally:
                    tp.close()
            finally:
                page.close()
            morceaux.append(t)
            total += len(t)
            if total > TEXTE_MAX:
                break
    finally:
        doc.close()
    return "\n".join(morceaux)


def extraire_donnees(ext, donnees):
    """Texte brut d'un fichier d'après son extension (exceptions si illisible)."""
    import io
    import zipfile
    if not donnees:
        return ""
    if ext == ".zip":
        return _texte_zip(io.BytesIO(donnees))
    if ext in (".7z", ".rar"):
        import tempfile
        d = tempfile.mkdtemp(prefix=PREFIXE_TEMP)
        try:
            chemin = os.path.join(d, "archive" + ext)
            with open(chemin, "wb") as f:
                f.write(donnees)
            return _texte_archive_7zip(chemin)
        finally:
            import shutil
            shutil.rmtree(d, ignore_errors=True)
    if ext == ".pdf":
        return _texte_pdf(donnees)
    if ext == ".eml":
        return _texte_eml(donnees)
    if ext == ".msg":
        return _texte_msg(donnees)
    if ext in (".doc", ".dot", ".ppt", ".pps", ".xls"):
        # Un « .doc » est parfois un .docx renommé, un RTF ou une page web.
        if donnees[:2] == b"PK":
            return extraire_donnees(ext + "x", donnees)
        if donnees[:5] == b"{\\rtf":
            return extraire_donnees(".rtf", donnees)
        debut = donnees[:200].lstrip(b"\xef\xbb\xbf \r\n\t").lower()
        if debut.startswith((b"<?xml", b"<html", b"<!doctype")):
            return _html_vers_texte(_decoder(donnees))
        if ext in (".doc", ".dot"):
            return _texte_doc_ancien(donnees)
        if ext in (".ppt", ".pps"):
            return _texte_ppt_ancien(donnees)
        import xlrd
        classeur = xlrd.open_workbook(file_contents=donnees, on_demand=True)
        morceaux, total = [], 0
        try:
            for feuille in classeur.sheets():
                morceaux.append(feuille.name)
                for r in range(feuille.nrows):
                    ligne = " ".join(str(v) for v in feuille.row_values(r) if v not in (None, ""))
                    morceaux.append(ligne)
                    total += len(ligne)
                if total > TEXTE_MAX:
                    break
        finally:
            classeur.release_resources()
        return "\n".join(morceaux)
    if ext in (".docx", ".docm", ".dotx", ".xlsx", ".xlsm", ".xltx", ".pptx", ".ppsx",
               ".odt", ".ods", ".odp"):
        morceaux = []
        with zipfile.ZipFile(io.BytesIO(donnees)) as z:
            noms = z.namelist()
            if ext in (".odt", ".ods", ".odp"):
                parties = [n for n in noms if n == "content.xml"]
                fins = ("</text:p>", "</text:h>", "</table:table-cell>")
            elif ext.startswith(".doc"):
                parties = [n for n in noms if re.fullmatch(
                    r"word/(document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml", n)]
                fins = ("</w:p>", "</w:tc>")
            elif ext.startswith(".pp"):
                parties = sorted(n for n in noms if re.fullmatch(r"ppt/(slides|notesSlides)/\w+\d+\.xml", n))
                fins = ("</a:p>",)
            else:
                parties = ["xl/sharedStrings.xml"] if "xl/sharedStrings.xml" in noms else []
                fins = ("</si>",)
            for partie in parties:
                morceaux.append(_xml_vers_texte(z.read(partie).decode("utf-8", errors="replace"), fins))
            if ext.startswith(".xl"):
                for partie in sorted(n for n in noms if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)):
                    xml_f = z.read(partie).decode("utf-8", errors="replace")
                    valeurs = re.findall(r'<c\b(?![^>]*\bt="s")[^>]*>(?:<f[^>]*>.*?</f>|<f[^>]*/>)?<v>([^<]*)</v>', xml_f)
                    valeurs += re.findall(r"<is>.*?<t[^>]*>([^<]*)</t>", xml_f)
                    morceaux.append(" ".join(valeurs))
                    if sum(len(m) for m in morceaux) > TEXTE_MAX:
                        break
        return "\n".join(morceaux)
    texte = _decoder(donnees)
    if ext in (".htm", ".html"):
        return _html_vers_texte(texte)
    if ext == ".rtf":
        texte = re.sub(r"\\'([0-9a-fA-F]{2})",
                       lambda m: bytes([int(m.group(1), 16)]).decode("cp1252", "replace"), texte)
        texte = re.sub(r"\\(par|line|tab)\b ?", "\n", texte)
        texte = re.sub(r"\\[a-zA-Z]+-?\d* ?|[{}]", "", texte)
    return texte


def _nettoyer(texte):
    # Espaces en trop retirés : l'index est plus petit, les extraits plus lisibles.
    texte = re.sub(r"[ \t\r\f\v\u00a0]+", " ", texte[:TEXTE_MAX])
    return re.sub(r"\s*\n\s*", "\n", texte).strip()


class _Membres:
    """Assemble le texte des documents d'une archive, chacun précédé de
    ⟦son chemin dans l'archive⟧, jusqu'à TEXTE_MAX caractères."""

    def __init__(self):
        self.morceaux, self.total, self.nb = [], 0, 0

    def plein(self):
        return self.total >= TEXTE_MAX or self.nb >= MEMBRES_MAX

    def ajouter(self, nom, lire):
        ext = os.path.splitext(nom)[1].lower()
        if ext not in EXTENSIONS or ext in ARCHIVES or self.plein():
            return
        self.nb += 1
        try:
            t = _nettoyer(extraire_donnees(ext, lire()))
        except Exception:
            return                  # document illisible ou chiffré : les autres sont lus
        if t:
            self.morceaux.append(f"{DEBUT_MEMBRE}{nom}{FIN_MEMBRE}\n{t}")
            self.total += len(t)

    def texte(self):
        return "\n".join(self.morceaux)


def _texte_zip(source):
    import zipfile
    m = _Membres()
    with zipfile.ZipFile(source) as z:
        for info in z.infolist():
            if m.plein():
                break
            if info.is_dir() or info.flag_bits & 0x1 or info.file_size > TAILLE_MAX:
                continue            # dossier, document chiffré, trop gros
            nom = info.filename
            if not info.flag_bits & 0x800:     # nom non UTF-8 : page de codes DOS d'Europe de l'Ouest
                try:
                    nom = nom.encode("cp437").decode("cp850")
                except (UnicodeEncodeError, UnicodeDecodeError):
                    pass
            m.ajouter(nom, lambda: z.read(info))
    return m.texte()


def _exe_7zip():
    return next((c for c in EXES_7ZIP if os.path.exists(c)), None)


def _texte_archive_7zip(chemin):
    """7z, rar : seuls les documents lisibles sont extraits (dossier temporaire)."""
    import shutil
    import tempfile
    import subprocess
    exe = _exe_7zip()
    if exe is None:
        raise RuntimeError("7-Zip introuvable")
    d = tempfile.mkdtemp(prefix=PREFIXE_TEMP)
    try:
        filtres = [f"-ir!*{e}" for e in sorted(EXTENSIONS - ARCHIVES)]
        try:
            subprocess.run([exe, "x", chemin, f"-o{d}", "-y", MDP_FACTICE, "-bd", "-bso0", "-bsp0", "-bse0"]
                           + filtres, timeout=600, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=0x08000000 | 0x00000040)   # sans fenêtre, priorité basse
        except subprocess.TimeoutExpired:
            pass                    # ce qui est déjà extrait est lu
        m = _Membres()
        for racine, _dossiers, fichiers in os.walk(d):
            for nom in fichiers:
                if m.plein():
                    break
                c = os.path.join(racine, nom)
                try:
                    if os.path.getsize(c) > TAILLE_MAX:
                        continue
                except OSError:
                    continue

                def lire(c=c):
                    with open(c, "rb") as f:
                        return f.read()
                m.ajouter(os.path.relpath(c, d), lire)
        return m.texte()
    finally:
        shutil.rmtree(d, ignore_errors=True)


def nettoyer_temporaires():
    """Dossiers temporaires laissés par un indexeur arrêté brutalement."""
    import shutil
    import tempfile
    try:
        for x in os.scandir(tempfile.gettempdir()):
            if x.name.startswith(PREFIXE_TEMP) and x.is_dir():
                shutil.rmtree(x.path, ignore_errors=True)
    except OSError:
        pass


def extraire_fichier(chemin):
    ext = os.path.splitext(chemin)[1].lower()
    if ext == ".zip":
        return _nettoyer(_texte_zip(chemin))
    if ext in ARCHIVES:
        return _nettoyer(_texte_archive_7zip(chemin))
    with open(chemin, "rb") as f:
        donnees = f.read(TAILLE_MAX + 1)
    return _nettoyer(extraire_donnees(ext, donnees))


# ---------------------------------------------------------------------------
# Base SQLite
# ---------------------------------------------------------------------------

def ouvrir_base(chemin_db):
    conn = sqlite3.connect(chemin_db, timeout=30, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("CREATE TABLE IF NOT EXISTS info(cle TEXT PRIMARY KEY, valeur TEXT)")
    ligne = conn.execute("SELECT valeur FROM info WHERE cle='version'").fetchone()
    if not ligne or ligne[0] != VERSION_INDEX:
        conn.execute("DROP TABLE IF EXISTS fichiers")
        conn.execute("DROP TABLE IF EXISTS texte")
        conn.execute("INSERT OR REPLACE INTO info VALUES('version', ?)", (VERSION_INDEX,))
    # etat : 1 texte lu, 0 aucun texte (PDF scanné…), -1 illisible, -2 a fait
    # planter le lecteur, -3 trop gros. Sauf 1 et 0, le fichier n'est relu que
    # s'il change.
    conn.execute("""CREATE TABLE IF NOT EXISTS fichiers(
        id INTEGER PRIMARY KEY, cle TEXT UNIQUE, chemin TEXT, taille INTEGER, mtime REAL, etat INTEGER)""")
    conn.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS texte USING fts5(
        contenu, tokenize='unicode61 remove_diacritics 2')""")
    conn.commit()
    return conn


# ---------------------------------------------------------------------------
# Indexeur (processus à part)
# ---------------------------------------------------------------------------

class Surveillance(threading.Thread):
    """Changements en direct d'un disque (création, renommage, écriture,
    suppression), mis de côté pour l'indexeur."""

    def __init__(self, lettre, indexeur):
        super().__init__(daemon=True)
        self.lettre = lettre
        self.racine = f"{lettre}:\\"
        self.indexeur = indexeur
        self.h = None

    def run(self):
        self.h = kernel32.CreateFileW(self.racine, 0x0001, 0x7, None, 3, 0x02000000, None)
        if not self.h or self.h == INVALID_HANDLE:
            return
        tampon = ctypes.create_string_buffer(1024 * 1024)
        lus = wintypes.DWORD()
        while not self.indexeur.fin:
            ok = kernel32.ReadDirectoryChangesW(self.h, tampon, len(tampon), True, 0x1 | 0x2 | 0x10,
                                                ctypes.byref(lus), None, None)
            if self.indexeur.fin:
                break
            if not ok:
                time.sleep(1)
                continue
            if lus.value == 0:                 # trop de changements : Windows en a perdu
                self.indexeur.prochaine_passe[self.lettre] = 0
                continue
            donnees = tampon.raw[:lus.value]
            pos = 0
            while True:
                suivant, action, longueur = (int.from_bytes(donnees[pos + k:pos + k + 4], "little") for k in (0, 4, 8))
                nom = donnees[pos + 12:pos + 12 + longueur].decode("utf-16-le", "replace")
                chemin = self.racine + nom
                cle = chemin.lower()
                if not dossier_exclu(os.path.dirname(cle)):
                    ext = os.path.splitext(cle)[1]
                    if action in (2, 4):                  # supprimé, ancien nom
                        self.indexeur.noter(cle, chemin, "retirer")
                    elif action in (1, 5) or ext in EXTENSIONS:
                        # ajouté / nouveau nom (peut-être un dossier) ; écrit
                        self.indexeur.noter(cle, chemin, "lire")
                if suivant == 0:
                    break
                pos += suivant
        kernel32.CloseHandle(self.h)

    def arreter(self):
        if self.h and self.h != INVALID_HANDLE:
            kernel32.CancelIoEx(self.h, None)


class Indexeur:
    def __init__(self, dossier_index, pid_parent):
        self.dossier_index = dossier_index
        self.fichier_marque = os.path.join(dossier_index, "contenu.en_cours")
        self.pid_parent = pid_parent
        self.h_parent = kernel32.OpenProcess(SYNCHRONIZE, False, pid_parent) if pid_parent else None
        self.fin = False
        self.verrou = threading.Lock()
        self.changements = {}            # cle -> (chemin, "lire" | "retirer")
        self.prochaine_passe = {}
        self.racines = {}
        self.disques = None
        self.conn = None
        self.dernier_commit = time.time()
        self.dernier_point = 0.0
        self.etat = ""

    # --- utilitaires -------------------------------------------------------------
    def parent_vivant(self):
        if not self.pid_parent:
            return True
        if not self.h_parent:
            return False
        return kernel32.WaitForSingleObject(self.h_parent, 0) == 0x102     # WAIT_TIMEOUT

    def continuer(self):
        if self.fin or not self.parent_vivant():
            self.fin = True
        return not self.fin

    def noter(self, cle, chemin, action):
        with self.verrou:
            self.changements[cle] = (chemin, action)

    def annoncer(self, etat):
        self.etat = etat
        self.conn.execute("INSERT OR REPLACE INTO info VALUES('etat', ?)", (etat,))

    def valider(self, force=False):
        """Commit toutes les 2 s (un commit par fichier ralentirait tout)."""
        if force or time.time() - self.dernier_commit > 2:
            if force or time.time() - self.dernier_point > 15:
                n = self.conn.execute("SELECT count(*) FROM fichiers WHERE etat=1").fetchone()[0]
                self.conn.execute("INSERT OR REPLACE INTO info VALUES('lus', ?)", (str(n),))
                self.dernier_point = time.time()
            self.conn.execute("INSERT OR REPLACE INTO info VALUES('vivant', ?)", (str(time.time()),))
            self.conn.commit()
            self.dernier_commit = time.time()

    # --- un fichier ----------------------------------------------------------------
    def retirer(self, cle):
        """Le fichier, ou tout ce que contenait le dossier, sort de l'index."""
        ids = [i for (i,) in self.conn.execute(
            "SELECT id FROM fichiers WHERE cle=? OR (cle>=? AND cle<?)", (cle, cle + "\\", cle + "]"))]
        for i in ids:
            self.conn.execute("DELETE FROM texte WHERE rowid=?", (i,))
            self.conn.execute("DELETE FROM fichiers WHERE id=?", (i,))

    def enregistrer(self, cle, chemin, taille, mtime, etat, texte):
        ligne = self.conn.execute("SELECT id FROM fichiers WHERE cle=?", (cle,)).fetchone()
        if ligne:
            ident = ligne[0]
            self.conn.execute("UPDATE fichiers SET chemin=?, taille=?, mtime=?, etat=? WHERE id=?",
                              (chemin, taille, mtime, etat, ident))
            self.conn.execute("DELETE FROM texte WHERE rowid=?", (ident,))
        else:
            ident = self.conn.execute("INSERT INTO fichiers(cle, chemin, taille, mtime, etat) VALUES(?,?,?,?,?)",
                                      (cle, chemin, taille, mtime, etat)).lastrowid
        if texte:
            self.conn.execute("INSERT INTO texte(rowid, contenu) VALUES(?, ?)", (ident, texte))

    def lire(self, chemin, taille, mtime):
        cle = chemin.lower()
        if taille > (TAILLE_MAX_ARCHIVE if os.path.splitext(cle)[1] in ARCHIVES else TAILLE_MAX):
            self.enregistrer(cle, chemin, taille, mtime, -3, "")
            return
        # Marque posée avant la lecture : si le lecteur fait planter le
        # processus, ce fichier est sauté au redémarrage.
        try:
            with open(self.fichier_marque, "w", encoding="utf-8") as f:
                f.write(chemin)
        except OSError:
            pass
        try:
            texte = extraire_fichier(chemin)
            etat = 1 if texte else 0
        except OSError:
            return                     # verrouillé, disparu… : réessayé plus tard
        except Exception:
            texte, etat = "", -1
        self.enregistrer(cle, chemin, taille, mtime, etat, texte)

    def lire_si_change(self, chemin, st=None):
        try:
            st = st or os.stat(chemin)
        except OSError:
            return
        ligne = self.conn.execute("SELECT taille, mtime FROM fichiers WHERE cle=?", (chemin.lower(),)).fetchone()
        if ligne is None or ligne[0] != st.st_size or ligne[1] != st.st_mtime:
            self.lire(chemin, st.st_size, st.st_mtime)

    def reprendre_apres_plantage(self):
        try:
            with open(self.fichier_marque, encoding="utf-8") as f:
                chemin = f.read().strip()
        except OSError:
            return
        if chemin:
            try:
                st = os.stat(chemin)
                self.enregistrer(chemin.lower(), chemin, st.st_size, st.st_mtime, -2, "")
                self.conn.commit()
            except OSError:
                pass
        try:
            os.remove(self.fichier_marque)
        except OSError:
            pass

    # --- parcours ----------------------------------------------------------------
    def parcourir(self, racine, rappel):
        """Appelle rappel(chemin, stat) pour chaque fichier à lire sous racine.
        Faux si interrompu."""
        pile = [racine]
        n = 0
        while pile:
            d = pile.pop()
            n += 1
            if n % 200 == 0 and not self.continuer():
                return False
            try:
                with os.scandir(d) as it:
                    for x in it:
                        try:
                            if x.is_dir(follow_symlinks=False):
                                if not dossier_exclu(x.path.lower()):
                                    pile.append(x.path)
                            elif os.path.splitext(x.name)[1].lower() in EXTENSIONS:
                                rappel(x.path, x.stat(follow_symlinks=False))
                        except OSError:
                            pass
            except OSError:
                pass
        return True

    def passe(self, lettre):
        """Tour complet d'un disque : fichiers nouveaux ou modifiés lus, les plus
        récents d'abord ; fichiers disparus retirés."""
        racine = self.racines.get(lettre, f"{lettre}:\\")     # (autre racine : tests)
        base = racine.lower().rstrip("\\")
        cle_min, cle_max = base + "\\", base + "]"
        self.annoncer(f"{lettre}: liste des fichiers…")
        self.valider(True)
        connus = {cle: (taille, mtime) for cle, taille, mtime in self.conn.execute(
            "SELECT cle, taille, mtime FROM fichiers WHERE cle>=? AND cle<?", (cle_min, cle_max))}
        vus, a_faire = set(), []

        def rappel(chemin, st):
            cle = chemin.lower()
            vus.add(cle)
            if connus.get(cle) != (st.st_size, st.st_mtime):
                a_faire.append((st.st_mtime, chemin, st.st_size))

        if not self.parcourir(racine, rappel):
            return False
        for cle in connus.keys() - vus:
            self.retirer(cle)
        a_faire.sort(reverse=True)            # les plus récents d'abord
        total = len(a_faire)
        dernier_direct = time.time()
        for k, (mtime, chemin, taille) in enumerate(a_faire):
            if not self.continuer():
                return False
            if k % 20 == 0:
                self.annoncer(f"{lettre}: {total - k:,} fichiers à lire".replace(",", " "))
            self.lire(chemin, taille, mtime)
            self.valider()
            if time.time() - dernier_direct > 30:     # les fichiers qu'on enregistre passent avant
                self.traiter_changements()
                dernier_direct = time.time()
        self.valider(True)
        return True

    def traiter_changements(self):
        with self.verrou:
            items, self.changements = self.changements, {}
        maintenant = time.time()
        for cle, (chemin, action) in items.items():
            if self.fin:
                break
            if action == "retirer":
                self.retirer(cle)
                continue
            try:
                st = os.stat(chemin)
            except OSError:
                self.retirer(cle)
                continue
            if os.path.isdir(chemin):
                if not dossier_exclu(cle):
                    self.parcourir(chemin, lambda c, s: self.lire_si_change(c, s))
            elif os.path.splitext(cle)[1] in EXTENSIONS:
                if maintenant - st.st_mtime < 5:      # encore en cours d'écriture : au tour suivant
                    self.noter(cle, chemin, "lire")
                else:
                    self.lire_si_change(chemin, st)
            self.valider()
        self.valider(True)

    # --- boucle principale ---------------------------------------------------------
    def tourner(self):
        mutex = kernel32.CreateMutexW(None, False, NOM_MUTEX)
        if ctypes.get_last_error() == 183:          # ERROR_ALREADY_EXISTS : un autre indexeur tourne
            return
        try:
            kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), 0x00100000)   # PROCESS_MODE_BACKGROUND_BEGIN
        except Exception:
            pass
        os.makedirs(self.dossier_index, exist_ok=True)
        self.conn = ouvrir_base(os.path.join(self.dossier_index, NOM_INDEX))
        self.reprendre_apres_plantage()
        nettoyer_temporaires()
        disques = self.disques or disques_fixes()
        surveillances = []
        for l in disques:
            s = Surveillance(l, self)
            s.start()
            surveillances.append(s)
        self.prochaine_passe = {l: 0 for l in disques}
        try:
            while self.continuer():
                for l in disques:
                    if self.continuer() and time.time() >= self.prochaine_passe.get(l, 0):
                        if self.passe(l):
                            self.prochaine_passe[l] = time.time() + INTERVALLE_PASSE
                if not self.fin:
                    self.annoncer("")
                    self.traiter_changements()
                for _ in range(10):
                    if not self.continuer():
                        break
                    time.sleep(1)
        finally:
            self.fin = True
            for s in surveillances:
                s.arreter()
            try:
                self.annoncer("")
                self.conn.commit()
                self.conn.close()
            except Exception:
                pass
            try:
                os.remove(self.fichier_marque)
            except OSError:
                pass
            kernel32.CloseHandle(mutex)


def indexeur_actif():
    h = kernel32.OpenMutexW(SYNCHRONIZE, False, NOM_MUTEX)
    if h:
        kernel32.CloseHandle(h)
        return True
    return False


def lancer_indexeur(dossier_app, dossier_index):
    """Lance l'indexeur s'il ne tourne pas déjà (appelé régulièrement par
    chaque EXPLORATEUR ouvert : si celui qui l'a lancé se ferme, un autre
    prend le relais)."""
    if indexeur_actif():
        return
    import subprocess
    pythonw = os.path.join(dossier_app, "venv", "Scripts", "pythonw.exe")
    if not os.path.exists(pythonw):
        pythonw = sys.executable
    commande = [pythonw, os.path.join(dossier_app, "contenu.py")]
    if getattr(sys, "frozen", False):  # version diffusée : l'exe fait lui-même l'indexeur (demarrage.py)
        commande = [sys.executable]
    try:
        subprocess.Popen(commande + ["--indexer", str(os.getpid()), dossier_index],
                         cwd=dossier_app, close_fds=True,
                         creationflags=0x08000000 | 0x00000200)   # sans fenêtre, groupe à part
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Recherche (fenêtre RECHERCHE)
# ---------------------------------------------------------------------------

DEBUT_SURLIGNE, FIN_SURLIGNE = "\x02", "\x03"


DISTANCE_PROCHE = 10          # mots d'écart au plus pour PROCHE
OPERATEURS = {"OU": "ou", "OR": "ou", "SAUF": "sauf", "NOT": "sauf", "PROCHE": "proche", "NEAR": "proche"}


def analyser(saisie):
    """(requête FTS5, filtres de chemin) d'une saisie. Requête "" si rien à chercher.
    - mots séparés par des espaces : tous présents (ordre libre) ;
    - "texte entre guillemets" : expression exacte ;
    - OU entre deux mots : l'un ou l'autre (facture EDF OU Engie) ;
    - SAUF mot, ou -mot : sans ce mot ;
    - PROCHE entre deux mots : à moins de 10 mots l'un de l'autre ;
    - un mot avec \\ : filtre le chemin.
    Les opérateurs s'écrivent en MAJUSCULES (« ou » minuscule reste un mot).
    Chaque mot est cherché en début de mot (« factur » trouve « facture ») ;
    les petits mots en entier quand un plus long est tapé (sinon « de »
    réveille des milliers de mots — même règle que COURRIER)."""
    filtres, jetons = [], []           # jeton : (opérateur,) ou ("terme", texte, expression, négatif)
    for moins, expr, mot in re.findall(r'(-?)"([^"]*)"|(\S+)', saisie or ""):
        if not mot:
            mots = re.findall(r"\w+", expr)
            if mots:
                jetons.append(("terme", " ".join(mots), True, bool(moins)))
        elif "\\" in mot:
            filtres.append(mot.lower())
        elif mot in OPERATEURS:
            jetons.append((OPERATEURS[mot],))
        else:
            negatif = mot.startswith("-") and len(mot) > 1
            jetons.extend(("terme", m, False, negatif) for m in re.findall(r"\w+", mot))
    simples = [j[1] for j in jetons if j[0] == "terme" and not j[2]]
    a_des_longs = any(len(t) > 1 for t in simples) or any(j[0] == "terme" and j[2] for j in jetons)
    entiers = any(len(t) > 3 for t in simples)

    def fts(terme, expression):
        entier = expression or len(terme) <= 2 or (entiers and len(terme) <= 3)
        return f'"{terme}"' if entier else f'"{terme}"*'

    positifs, negatifs = [], []        # positifs : [clause] ; clause : [alternative] ; alternative : [terme] (plusieurs = PROCHE)
    operateur, sauf = None, False
    for j in jetons:
        if j[0] == "sauf":
            sauf = True
            continue
        if j[0] != "terme":
            operateur = j[0]
            continue
        _t, texte, expression, negatif = j
        if not expression and len(texte) == 1 and a_des_longs:
            operateur = sauf = None    # lettres isolées (l', d', qu'…) ignorées
            continue
        f = fts(texte, expression)
        if negatif or sauf:
            negatifs.append(f)
        elif operateur == "ou" and positifs:
            positifs[-1].append([f])
        elif operateur == "proche" and positifs:
            positifs[-1][-1].append(f)
        else:
            positifs.append([[f]])
        operateur, sauf = None, False
    if not positifs:
        return "", filtres
    parties = []
    for clause in positifs:
        alts = [a[0] if len(a) == 1 else f"NEAR({' '.join(a)}, {DISTANCE_PROCHE})" for a in clause]
        parties.append(alts[0] if len(alts) == 1 else "(" + " OR ".join(alts) + ")")
    requete = " AND ".join(parties)
    if negatifs:
        requete = f"({requete})" + "".join(f" NOT {n}" for n in negatifs)
    return requete, filtres


def _sans_accents(texte):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", texte) if not unicodedata.combining(c))


def mots_cles(saisie):
    """Mots cherchés (sans ceux à exclure, ni opérateurs, ni filtres de
    chemin, ni lettres isolées), en minuscules sans accents : pour les bonus
    de pertinence."""
    mots, sauf = [], False
    for moins, expr, mot in re.findall(r'(-?)"([^"]*)"|(\S+)', saisie or ""):
        if mot in OPERATEURS:
            sauf = OPERATEURS[mot] == "sauf"
            continue
        if moins or sauf or (mot and (mot.startswith("-") or "\\" in mot)):
            sauf = False
            continue
        mots.extend(w for w in re.findall(r"\w+", expr or mot) if len(w) > 1)
    return list(dict.fromkeys(_sans_accents(m.lower()) for m in mots))


class Recherche:
    def __init__(self, dossier_index):
        self.chemin_db = os.path.join(dossier_index, NOM_INDEX)

    def _conn(self):
        if not os.path.exists(self.chemin_db):
            return None
        try:
            conn = sqlite3.connect(self.chemin_db, timeout=5, check_same_thread=False)
            conn.execute("SELECT 1 FROM fichiers LIMIT 1")
            return conn
        except sqlite3.Error:
            return None

    def chercher(self, saisie, annule, nb_extraits=200):
        """([(nom, dossier, False, ident, extrait, pertinence)], trop). Les mots
        qui contiennent une barre oblique inverse filtrent le chemin, comme
        dans la recherche des noms.
        Les MAX_RESULTATS documents les plus pertinents ; pertinence de 1 à 100
        (100 = le meilleur). Extrait calculé pour les premiers seulement (None
        pour les autres : voir extrait())."""
        requete, filtres = analyser(saisie)
        if not requete:
            return [], False
        conn = self._conn()
        if conn is None:
            return [], False
        conn.set_progress_handler(lambda: 1 if annule() else 0, 20000)
        try:
            # bm25 : note standard des moteurs de recherche (mots fréquents dans
            # le document, mots rares sur le PC, document court) ; négative,
            # d'autant plus basse que le document est pertinent.
            sql = ("SELECT f.id, f.chemin, bm25(texte) AS note FROM texte t JOIN fichiers f ON f.id = t.rowid"
                   " WHERE texte MATCH ?")
            params = [requete]
            for m in filtres:
                sql += " AND f.cle LIKE ? ESCAPE '|'"
                params.append("%" + m.replace("|", "||").replace("%", "|%").replace("_", "|_") + "%")
            sql += " ORDER BY note LIMIT ?"
            params.append(MAX_RESULTATS + 1)
            lignes = conn.execute(sql, params).fetchall()
            trop = len(lignes) > MAX_RESULTATS
            lignes = lignes[:MAX_RESULTATS]
            proches = self._proches(conn, saisie, [i for i, _c, _n in lignes])
            extraits = {}
            premiers = [i for i, _c, _n in lignes[:nb_extraits]]
            if premiers:
                extraits = self._extraits(conn, requete, premiers)
        except sqlite3.Error:
            return [], False
        finally:
            conn.close()
        mots = mots_cles(saisie)
        notes = {}
        for ident, chemin, note in lignes:
            s = max(-(note or 0.0), 1e-6)
            if ident in proches:                # mots tapés proches les uns des autres
                s *= 1.5
            if mots:                            # mots tapés dans le nom du fichier
                nom = _sans_accents(os.path.basename(chemin).lower())
                dans_nom = sum(1 for m in mots if m in nom)
                if dans_nom == len(mots):
                    s *= 2.0
                elif dans_nom:
                    s *= 1.0 + 0.5 * dans_nom / len(mots)
            notes[ident] = s
        meilleure = max(notes.values(), default=1.0)
        res = []
        for ident, chemin, _note in lignes:
            d, nom = os.path.split(chemin)
            res.append((nom, d, False, ident, extraits.get(ident),
                        max(1, round(100 * notes[ident] / meilleure))))
        return res, trop

    def _proches(self, conn, saisie, ids):
        """Documents où tous les mots tapés sont à moins de DISTANCE_PROCHE
        mots les uns des autres (bonus de pertinence)."""
        mots = mots_cles(saisie)
        if len(mots) < 2 or not ids:
            return set()
        import json
        termes = " ".join(f'"{m}"' if len(m) <= 3 else f'"{m}"*' for m in mots)
        try:
            return {i for (i,) in conn.execute(
                "SELECT rowid FROM texte WHERE texte MATCH ? AND rowid IN (SELECT value FROM json_each(?))",
                (f"NEAR({termes}, {DISTANCE_PROCHE})", json.dumps(ids)))}
        except sqlite3.Error:
            return set()

    def _extraits(self, conn, requete, ids):
        import json
        return {i: (e or "").replace("\n", " ") for i, e in conn.execute(
            "SELECT rowid, snippet(texte, 0, ?, ?, '…', 16) FROM texte WHERE texte MATCH ? "
            "AND rowid IN (SELECT value FROM json_each(?))",
            (DEBUT_SURLIGNE, FIN_SURLIGNE, requete, json.dumps(ids)))}

    def extrait(self, saisie, ident):
        requete, _f = analyser(saisie)
        conn = self._conn() if requete else None
        if conn is None:
            return ""
        try:
            return self._extraits(conn, requete, [ident]).get(ident, "")
        except sqlite3.Error:
            return ""
        finally:
            conn.close()

    def texte_surligne(self, saisie, ident):
        """Texte complet du document, mots trouvés entre DEBUT_SURLIGNE et
        FIN_SURLIGNE (volet d'aperçu). "" si introuvable."""
        requete, _f = analyser(saisie)
        conn = self._conn() if requete else None
        if conn is None:
            return ""
        try:
            ligne = conn.execute("SELECT highlight(texte, 0, ?, ?) FROM texte WHERE texte MATCH ? AND rowid=?",
                                 (DEBUT_SURLIGNE, FIN_SURLIGNE, requete, ident)).fetchone()
            if ligne is None:      # (document modifié depuis : texte sans surlignage)
                ligne = conn.execute("SELECT contenu FROM texte WHERE rowid=?", (ident,)).fetchone()
            return (ligne[0] or "") if ligne else ""
        except sqlite3.Error:
            return ""
        finally:
            conn.close()

    def etat(self):
        """(nombre de documents lus, texte d'avancement de l'indexeur)."""
        conn = self._conn()
        if conn is None:
            return 0, ("Lecture des documents en préparation…" if indexeur_actif() else "")
        try:
            infos = dict(conn.execute("SELECT cle, valeur FROM info"))
        except sqlite3.Error:
            infos = {}
        finally:
            conn.close()
        etat = infos.get("etat", "") if indexeur_actif() else ""
        try:
            lus = int(infos.get("lus", "0"))
        except ValueError:
            lus = 0
        return lus, etat


if __name__ == "__main__" and len(sys.argv) >= 4 and sys.argv[1] == "--indexer":
    Indexeur(sys.argv[3], int(sys.argv[2])).tourner()
