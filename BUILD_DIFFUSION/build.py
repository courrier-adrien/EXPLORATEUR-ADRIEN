# -*- coding: utf-8 -*-
"""Construit EXPLORATEUR ADRIEN pour la diffusion : mode d'emploi HTML, exe,
essai de démarrage, zip. Changer d'abord VERSION dans ..\\explorateur.py."""
import base64
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

import markdown

ICI = os.path.dirname(os.path.abspath(__file__))
PROJET = os.path.dirname(ICI)
NOM = "EXPLORATEUR ADRIEN"
DIST = os.path.join(ICI, "dist", NOM)
os.chdir(ICI)
# Sur GitHub, le mode d'emploi, ses images et la licence sont à la racine du dépôt
DOCS = ICI if os.path.exists("MODE_EMPLOI.md") else PROJET
VERSION = re.search(r'^VERSION = "([^"]+)"', open(os.path.join(PROJET, "explorateur.py"), encoding="utf-8").read(),
                    re.M).group(1)
print(f"=== {NOM} {VERSION}")

# 1) Mode d'emploi : une seule page HTML, images comprises
corps = markdown.markdown(open(os.path.join(DOCS, "MODE_EMPLOI.md"), encoding="utf-8").read(), extensions=["tables", "sane_lists"])
corps = re.sub(r'src="(images/[^"]+)"', lambda m: 'src="data:image/png;base64,%s"' % base64.b64encode(
    open(os.path.join(DOCS, m.group(1)), "rb").read()).decode(), corps)
STYLE = """body{font:16px/1.55 Verdana,sans-serif;max-width:960px;margin:0 auto;padding:24px;color:#222;background:#fff}
h1{color:#A52A2A}h2{color:#fff;background:#A52A2A;padding:8px 12px;margin-top:40px;font-size:20px}h3{color:#A52A2A}
img{max-width:100%;border:1px solid #999}table{border-collapse:collapse;width:100%;margin:14px 0}
th,td{border:1px solid #ccc;padding:7px 10px;text-align:left;vertical-align:top}th{background:#DAA520;color:#000}
code{background:#F5DEB3;padding:1px 5px;font-family:Consolas,monospace}a{color:#A52A2A}
blockquote{margin:14px 0;padding:4px 16px;border:2px solid #A52A2A;background:#fbeaea}"""
with open("MODE D'EMPLOI.html", "w", encoding="utf-8") as f:
    f.write(f'<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width"><title>{NOM} {VERSION} : mode d\'emploi</title>'
            f'<style>{STYLE}</style></head><body>{corps}<p>Version {VERSION}</p></body></html>')

# 2) Numéro de version dans les propriétés de l'exe
n = (VERSION.split(".") + ["0"] * 4)[:4]
champs = {"CompanyName": NOM, "FileDescription": NOM, "FileVersion": VERSION, "InternalName": NOM,
          "LegalCopyright": "Copyright Stéphane Grannec-Besson - PolyForm Noncommercial 1.0.0",
          "OriginalFilename": NOM + ".exe", "ProductName": NOM, "ProductVersion": VERSION}
with open("version_info.txt", "w", encoding="utf-8") as f:
    f.write(f"VSVersionInfo(ffi=FixedFileInfo(filevers=({','.join(n)}), prodvers=({','.join(n)}), mask=0x3f, "
            "flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),\n"
            "  kids=[StringFileInfo([StringTable('040C04B0', ["
            + ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in champs.items())
            + "])]), VarFileInfo([VarStruct('Translation', [0x040C, 1200])])])\n")

# 3) Exe
icones = os.path.join(PROJET, "ICONES")
subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onedir",
                "--log-level", "WARN", "--name", NOM, "--paths", PROJET,
                "--icon", os.path.join(icones, "explorateur.ico"), "--version-file", "version_info.txt",
                "--add-data", os.path.join(icones, "explorateur.ico") + ";ICONES",
                "--add-data", os.path.join(icones, "dossier.ico") + ";ICONES",
                "--add-data", os.path.join(icones, "types", "*.ico") + ";ICONES/types",
                "--exclude-module", "tkinter", "--exclude-module", "unittest", "demarrage.py"], check=True)
qt = os.path.join(DIST, "_internal", "PySide6")
for inutile in ("opengl32sw.dll", "translations", "plugins/tls", "plugins/networkinformation"):
    c = os.path.join(qt, inutile)
    shutil.rmtree(c) if os.path.isdir(c) else os.path.exists(c) and os.remove(c)
# 7-Zip fourni : celui installé sur ce PC, avec sa licence (LGPL : obligatoire)
sept = os.path.join(DIST, "_internal", "7-Zip")
os.makedirs(os.path.join(sept, "Lang"))
for f in ("7z.exe", "7z.dll", "7zG.exe", "7zFM.exe", "License.txt", "readme.txt", r"Lang\fr.txt"):
    shutil.copy2(os.path.join(r"C:\Program Files\7-Zip", f), os.path.join(sept, f))
shutil.copy2(os.path.join(DOCS, "LICENSE"), os.path.join(DIST, "LICENSE.txt"))
shutil.copy2("MODE D'EMPLOI.html", DIST)

# 4) Essai de démarrage hors écran, avec des réglages jetables
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    env = dict(os.environ, LOCALAPPDATA=t, EXPLORATEUR_ESSAI="1", QT_QPA_PLATFORM="offscreen")
    r = subprocess.run([os.path.join(DIST, NOM + ".exe")], env=env, timeout=60)
    donnees = os.path.join(t, NOM)
    if r.returncode or not os.path.exists(os.path.join(donnees, "session.json")):
        sys.exit(f"ERREUR : l'exe ne démarre pas (code {r.returncode}).")
    if os.path.exists(os.path.join(donnees, "erreurs.log")):
        sys.exit("ERREUR : " + open(os.path.join(donnees, "erreurs.log"), encoding="utf-8").read())
    essai = os.path.join(t, "essai_7zip.txt")
    if not os.path.exists(essai):
        sys.exit("ERREUR : l'essai de 7-Zip n'est pas allé au bout.")
    print(open(essai, encoding="utf-8").read())
print("Essai de démarrage : OK")

# 5) Zip
nom_zip = f"{NOM} {VERSION}.zip"
with zipfile.ZipFile(nom_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for racine, _, fichiers in os.walk(DIST):
        for f in fichiers:
            c = os.path.join(racine, f)
            z.write(c, os.path.join(NOM, os.path.relpath(c, DIST)))
print(f"{nom_zip} : {os.path.getsize(nom_zip) / 1048576:.1f} Mo")
