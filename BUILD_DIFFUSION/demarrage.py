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

    def ouvrir(fen):
        if explorateur.icone_type("pdf") is None:
            raise RuntimeError("icônes absentes")
        fen.show()
        QTimer.singleShot(2000, fen.close)
    explorateur.Principale.showMaximized = ouvrir

explorateur.main()
