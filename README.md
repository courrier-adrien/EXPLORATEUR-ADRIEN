# EXPLORATEUR ADRIEN

Un explorateur de fichiers pour Windows qui affiche **de 1 à 12 dossiers côte à côte**, toujours rangés dans le même ordre.

![EXPLORATEUR ADRIEN](images/fenetres.png)

Pour Windows 10 et 11. Gratuit, sans installation, sans publicité.

- **Espaces de travail** en onglets : un clic rouvre toutes vos fenêtres, et plusieurs espaces restent ouverts en même temps
- **Recherche** dans les noms, ou dans le texte des documents (PDF, Word, Excel, mails…)
- **Vignettes** et images en plein écran
- **Sauvegarde** d'un dossier vers un autre, avec simulation avant toute copie
- **Archives** et chiffrement par mot de passe, avec [7-Zip](https://www.7-zip.org/), fourni : rien d'autre à installer

## Télécharger

👉 **[Dernière version](../../releases/latest)** : fichier `EXPLORATEUR.ADRIEN.x.x.zip`.

Décompressez le zip, ouvrez le dossier, lancez **EXPLORATEUR ADRIEN.exe**. Si Windows affiche « Windows a protégé votre ordinateur » (le programme n'est pas signé) : **Informations complémentaires**, puis **Exécuter quand même**.

## Mode d'emploi

📖 **[Lire le mode d'emploi](MODE_EMPLOI.md)**. Il est aussi dans le zip, et s'ouvre avec F1 dans le programme.

## Contact

Vous aimeriez une évolution, ou vous avez rencontré un problème ? Écrivez-moi : [adrienmel@gmail.com](mailto:adrienmel@gmail.com).

## Licence

Copyright Stéphane Grannec-Besson. [PolyForm Noncommercial 1.0.0](LICENSE) : code ouvert, modifiable et partageable, **usage commercial interdit**.

Le programme utilise Qt for Python (PySide6, licence LGPL v3), pypdfium2, xlrd et 7-Zip (Copyright Igor Pavlov, GNU LGPL et restriction unRAR, [code source](https://www.7-zip.org/)) ; ces bibliothèques sont fournies à part dans le dossier `_internal`.

## Construire depuis le code

Python 3.13 et 7-Zip installé (il est copié dans le programme), puis :

```
cd BUILD_DIFFUSION
python -m venv venv_build
venv_build\Scripts\pip install -r requirements_build.txt
build.bat
```
