# EXPLORATEUR ADRIEN : mode d'emploi

Un explorateur de fichiers pour Windows 10 et 11 qui affiche **de 1 à 12 dossiers côte à côte**, toujours rangés dans le même ordre.

![Quatre dossiers côte à côte](images/fenetres.png)

## 1. Installer et lancer

1. Décompressez le zip où vous voulez, par exemple dans `Documents`.
2. Ouvrez le dossier **EXPLORATEUR ADRIEN** et lancez **EXPLORATEUR ADRIEN.exe**. Il n'y a pas d'installation.
3. Au premier lancement, Windows peut afficher « Windows a protégé votre ordinateur », car le programme n'est pas signé : cliquez sur **Informations complémentaires**, puis **Exécuter quand même**.

Gardez le dossier `_internal` à côté de l'exe : le programme en a besoin.

Rien d'autre à installer : [7-Zip](https://www.7-zip.org/), qui sert à ouvrir et créer les archives, est fourni avec le programme.

## 2. L'écran

| Endroit | Contenu |
|---|---|
| **En haut** | les boutons du programme et, à droite, les disques ; dessous, un onglet par espace ouvert |
| **À gauche** | le bandeau DOSSIERS / FAVORIS, avec un encadré rouge qui décrit l'élément sélectionné |
| **Au centre** | vos fenêtres ; celle qui est active a un titre **or**, les autres un titre rouge |
| **En bas** | les espaces de travail, COPIER … SUPPRIMER, ENREGISTRER L'ESPACE et FERMER |

Le bouton **THÈME** passe du blanc au sombre.

![Vignettes, thème sombre](images/vignettes_sombre.png)

## 3. Les fenêtres

- **+ FENÊTRE** (Ctrl+T) en ajoute une, jusqu'à 12.
- **RANGER** (Ctrl+R) les remet toutes à la même taille, sans changer leur ordre.
- **Tab** et **Maj+Tab** passent de l'une à l'autre.
- Glisser une barre de titre sur une autre échange les deux places.
- **_ □ ✕** sur le titre : réduire (la fenêtre descend dans la barre du bas, un clic la remet en place), agrandir, fermer. Un double-clic sur le titre agrandit aussi.
- **▲** va au dossier parent, **▼** ouvre le dossier sélectionné.
- Les boutons **C**, **D**… d'une fenêtre changent le disque de cette fenêtre. Ceux du haut agissent sur la fenêtre active. Les clés USB apparaissent toutes seules.
- Vous pouvez taper un chemin dans la barre blanche, puis Entrée.

## 4. Copier, déplacer, supprimer

- **Glisser à la souris = toujours une copie.** Les fichiers vont dans le dossier **affiché** par la fenêtre, même si vous les lâchez au-dessus d'un sous-dossier. Ouvrez donc d'abord le dossier voulu.
- Pour **déplacer** : Ctrl+X, puis Ctrl+V dans l'autre fenêtre.
- **Suppr** met à la corbeille. **Maj+Suppr** supprime définitivement, après confirmation.
- **Détruire immédiatement** (Ctrl+Maj+Suppr) écrase le contenu avant de l'effacer. **Rien n'est récupérable.** Sur un SSD ou une clé USB, aucun logiciel ne peut garantir que toute trace physique disparaît.
- **F2** renomme, **F7** crée un dossier.

Le **clic droit** donne toutes les actions, dont : ouvrir avec, créer un raccourci sur le Bureau, propriétés de Windows, et **propriétés détaillées** (dates à la seconde, attributs, empreintes MD5 et SHA…).

## 5. Images et tailles

- **VIGNETTES** (F4) : passe de la liste aux vignettes dans la fenêtre active.
- **PLEIN ÉCRAN** (F3) : montre les images du dossier. Flèches, Espace ou molette pour défiler ; `+` `-` ou Ctrl+molette pour zoomer ; `0` pour revoir l'image entière ; Échap pour revenir.
- **TAILLES** (F6) : calcule la taille de tous les dossiers de la fenêtre active. Celle du dossier sélectionné s'affiche toujours dans l'encadré rouge.

## 6. Favoris et dossiers

Onglet **FAVORIS** :

- **Ajouter**, **Renommer** et **Retirer** sont en bas du bandeau.
- Un clic ouvre le favori dans la fenêtre active.
- Glisser un dossier dans la liste en fait un favori. Glisser des fichiers sur un favori les y copie.
- Un favori grisé est introuvable pour le moment, par exemple parce que la clé USB est débranchée.

Onglet **DOSSIERS** : l'arborescence des disques, qui suit la fenêtre active.

## 7. Espaces de travail

Un espace de travail retient vos fenêtres : leurs dossiers, leur ordre, leurs colonnes.

- **ENREGISTRER L'ESPACE** (Ctrl+S) : donnez-lui un nom, il devient un bouton en bas.
- Un clic sur ce bouton ouvre l'espace dans un **onglet**, en haut. Plusieurs espaces restent ainsi ouverts en même temps.
- Le bouton de l'espace affiché est en or. Un clic dessus remet l'espace comme il a été enregistré.
- Onglets : s'arrêter dessus ou cliquer les affiche ; **×** ou clic du milieu les ferme (l'espace enregistré reste en bas) ; **+** en ajoute un ; les glisser change leur ordre. Le clic droit permet de couper l'affichage au survol.
- Clic droit sur le bouton : mettre à jour, renommer, supprimer.

Au démarrage, le programme rouvre les onglets de la dernière fois.

## 8. Recherche

Bouton **RECHERCHE** ou **Ctrl+F**. Les résultats arrivent pendant la frappe.

![Recherche dans les noms](images/recherche.png)

### NOMS (Ctrl+1)

| Vous tapez | Le programme trouve |
|---|---|
| `facture avril` | les noms qui contiennent les deux mots, dans n'importe quel ordre |
| `facture archives\` | « facture » dans un chemin qui contient « archives » |
| `*.pdf` ou `2026-10-*` | les jokers `*` et `?` |

La première fois, le programme dresse la liste de tous les disques fixes. Comptez de quelques secondes sur un SSD à plusieurs minutes sur un gros disque dur. Les clés USB ne sont pas incluses.

### CONTENU (Ctrl+2)

Cherche dans le **texte** des documents : PDF, Word, Excel, PowerPoint, LibreOffice, mails (.eml, .msg), textes, pages web, et documents rangés dans des archives.

| Vous tapez | Le programme trouve |
|---|---|
| `factur` | facture, factures, facturation… Accents et majuscules ne comptent pas |
| `"contrat de travail"` | l'expression exacte |
| `edf OU engie` | l'un ou l'autre |
| `facture SAUF orange` ou `facture -orange` | sans ce mot |
| `contrat PROCHE résiliation` | les deux mots à moins de 10 mots l'un de l'autre |

Les mots **OU**, **SAUF** et **PROCHE** s'écrivent en majuscules. Le volet de droite montre le texte, mots trouvés surlignés ; **F3** et **Maj+F3** passent de l'un à l'autre.

**La première lecture des documents peut durer plusieurs heures.** Elle se fait en arrière-plan pendant que le programme est ouvert et reprend où elle en était. Tout reste sur votre PC : rien n'est envoyé sur Internet.

Ne sont pas lus : les PDF scannés (images sans texte), les fichiers protégés par mot de passe, ceux de plus de 40 Mo (1 Go pour les archives), et les dossiers de Windows et des programmes.

### Ouvrir un résultat

- **Double-clic** : ouvre le fichier, ou affiche le dossier dans la fenêtre active.
- **Entrée** : affiche le dossier du fichier, fichier sélectionné.
- **OUVRIR EN HTML** : affiche un mail .eml dans votre navigateur.
- **OUVRIR DANS COURRIER ADRIEN** : bouton grisé si ce logiciel n'est pas installé ou si le mail ne vient pas de lui.

## 9. Archives, mots de passe et chiffrage

Ces fonctions utilisent 7-Zip, fourni avec le programme. Si 7-Zip est déjà installé sur votre PC, c'est le vôtre qui est utilisé.

- **Double-clic** ou **Entrée** sur une archive : extraction directe dans le même dossier.
- Clic droit, **7-Zip** : ouvrir, extraire, tester, créer une archive.
- **Chiffrer avec mot de passe** : crée une archive .7z protégée, dont même les noms de fichiers sont cachés. Les originaux restent en place, non protégés. **Un mot de passe perdu ne se retrouve pas.**
- **Rechiffrer et effacer l'original** : sur un document sorti d'une archive protégée, remet votre version modifiée dans l'archive, puis efface définitivement la copie en clair.

## 10. Sauvegarde

Le bouton **SAUVEGARDE** fait d'un dossier B la copie d'un dossier A.

> **Attention :** ce qui n'existe plus dans A est **supprimé de B**. Choisissez pour B un dossier qui ne sert qu'à cette sauvegarde.

1. **AJOUTER** : choisissez A (la source) et B (la destination).
2. **SIMULER** : montre ce qui serait copié et supprimé, sans toucher à rien.
3. **LANCER** : simule, annonce les chiffres, demande confirmation, puis copie.

Un fichier plus ancien dans A ne remplace jamais un fichier plus récent dans B.

## 11. Tous les raccourcis

| Touche | Action |
|---|---|
| F1 | mode d'emploi |
| Entrée / Retour arrière | ouvrir / dossier parent |
| Tab / Maj+Tab | fenêtre suivante / précédente |
| F2 | renommer |
| F3 | images en plein écran |
| F4 | vignettes |
| F5 | relire le dossier (normalement inutile) |
| F6 | taille des dossiers |
| F7 | nouveau dossier |
| Ctrl+A, Ctrl+C, Ctrl+X, Ctrl+V | tout sélectionner, copier, couper, coller |
| Suppr / Maj+Suppr | corbeille / suppression définitive |
| Ctrl+Maj+Suppr | détruire immédiatement |
| Ctrl+T / Ctrl+W | nouvelle fenêtre / fermer la fenêtre active |
| Ctrl+Maj+← / → | déplacer la fenêtre active dans l'ordre |
| Ctrl+R | ranger |
| Ctrl+S | enregistrer l'espace de travail |
| Ctrl+Tab / Ctrl+Maj+Tab | onglet suivant / précédent |
| Ctrl+F | recherche |
| Alt+Entrée | propriétés |

## 12. Réglages, mise à jour, désinstallation

- **Vos réglages**, favoris, espaces et index de recherche sont dans `%LOCALAPPDATA%\EXPLORATEUR ADRIEN`. L'index de recherche peut occuper plusieurs Go si vous avez beaucoup de documents.
- **Numéro de version** : clic droit dans une fenêtre, **À propos…**
- **Mettre à jour** : fermez le programme, puis remplacez son dossier par celui du nouveau zip. Vos réglages sont conservés.
- **Désinstaller** : supprimez le dossier du programme et, si vous voulez, celui des réglages.

## Contact

Vous aimeriez une évolution, ou vous avez rencontré un problème ? Écrivez-moi : [adrienmel@gmail.com](mailto:adrienmel@gmail.com).

## Licence

Copyright Stéphane Grannec-Besson. Licence PolyForm Noncommercial 1.0.0 : usage commercial interdit.

7-Zip est un logiciel libre, Copyright Igor Pavlov, sous licence GNU LGPL (avec la restriction unRAR pour une partie du code). Sa licence est dans `_internal\7-Zip\License.txt`, son code source sur [7-zip.org](https://www.7-zip.org/).
