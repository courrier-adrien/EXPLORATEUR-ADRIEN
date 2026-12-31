# -*- coding: utf-8 -*-
"""Point d'entrée de la version diffusée d'EXPLORATEUR ADRIEN.
--indexer PID DOSSIER : indexeur du CONTENU (processus à part, sans fenêtre)."""
import os
import sys

if len(sys.argv) >= 4 and sys.argv[1] == "--indexer":
    import contenu
    contenu.Indexeur(sys.argv[3], int(sys.argv[2])).tourner()
    sys.exit(0)

import explorateur

if os.environ.get("EXPLORATEUR_ESSAI"):          # essai de build.py : s'ouvre, puis se ferme seul
    import hashlib
    import sqlite3
    import pypdfium2                             # noqa: F401
    import xlrd                                  # noqa: F401
    from PySide6.QtCore import QTimer
    from PySide6.QtNetwork import QLocalSocket   # noqa: F401
    hashlib.sha256(b"").hexdigest()
    sqlite3.connect(":memory:").execute("CREATE VIRTUAL TABLE t USING fts5(x)")

    def essai_7zip(fen):
        """Vraies fonctions du programme, avec le seul 7-Zip FOURNI : zip, extraction,
        chiffrement, mauvais mot de passe, rechiffrement, lecture pour la recherche."""
        import subprocess
        import time
        import contenu
        contenu.EXES_7ZIP = contenu.EXES_7ZIP[-1:]
        exe = contenu._exe_7zip()
        assert exe and exe.startswith(sys._MEIPASS), "7-Zip fourni absent"
        base = os.environ["LOCALAPPDATA"]
        d = os.path.join(base, "essai é")
        os.makedirs(d)
        doc = os.path.join(d, "lettre été.txt")
        mdp, messages = ["phrase secrète"], []
        explorateur.demander_texte = lambda *a, **k: (mdp[0], True)
        explorateur.demander_choix = lambda p, t, l, choix: (choix[0], True)
        explorateur.message = lambda p, titre, texte, *a: messages.append(texte)

        def ecrire(texte):
            with open(doc, "w", encoding="utf-8") as f:
                f.write(texte)

        def attendre():
            fin = time.time() + 20
            while True:
                explorateur.QApplication.processEvents()
                if not fen.dezips:
                    return
                assert time.time() < fin, "7-Zip ne répond pas"
                time.sleep(0.02)

        def lu():
            with open(doc, encoding="utf-8") as f:
                return f.read()
        for ext in (".zip", ".7z"):
            ecrire("bonjour " + ext)
            fen.ajouter_archive([doc], "simple" + ext)
            attendre()
            os.remove(doc)
            fen.deziper(os.path.join(d, "simple" + ext))
            attendre()
            assert lu() == "bonjour " + ext, ext
        assert "bonjour" in str(contenu._texte_archive_7zip(os.path.join(d, "simple.7z"))), "recherche"
        fen.chiffrer([doc], fen.actif)
        attendre()
        coffre = os.path.join(d, "lettre été.7z")
        with open(coffre, "rb") as f:
            assert "lettre".encode("utf-16-le") not in f.read(), "noms visibles"
        os.remove(doc)
        mdp[0] = "mauvais mot"
        fen.deziper(coffre)
        attendre()
        assert not os.path.exists(doc) and "incorrect" in messages[-1], "mauvais mot de passe accepté"
        mdp[0] = "phrase secrète"
        fen.deziper(coffre)
        attendre()
        ecrire("version modifiée")
        fen.rechiffrer([doc], fen.actif)
        attendre()
        assert not os.path.exists(doc), "copie en clair restée : " + messages[-1]
        fen.deziper(coffre)
        attendre()
        assert lu() == "version modifiée", "rechiffrement"
        formats = subprocess.run([exe, "i"], capture_output=True, text=True, errors="replace",
                                 stdin=subprocess.DEVNULL, creationflags=0x08000000).stdout
        assert "Rar5" in formats, "format .rar absent"
        with open(os.path.join(base, "essai_7zip.txt"), "w", encoding="utf-8") as f:
            f.write("Essai du 7-Zip fourni : zip, 7z, chiffrement, rechiffrement, recherche, rar : OK")

    def ouvrir(fen):
        if explorateur.icone_type("pdf") is None:
            raise RuntimeError("icônes absentes")
        fen.show()
        QTimer.singleShot(500, lambda: (essai_7zip(fen), fen.close()))
    explorateur.Principale.showMaximized = ouvrir

explorateur.main()
