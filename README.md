# Présentations de chants

Le script crée un fichier PowerPoint (`.pptx`) au format paysage 16:9, avec
des paroles blanches centrées sur fond noir (`#000000`), en police
Aptos, comme dans le modèle de Gilles « Troisième dimanche de l’Avent - B ».
Chaque ligne contenant uniquement
`---` (avec éventuellement des espaces) commence une nouvelle diapositive.
Les parties vides sont ignorées et les retours à la ligne sont conservés.

Pour identifier un refrain, placer `<!-- refrain -->` sur une ligne au début
de son bloc. Le script conserve ce bloc à sa position dans le fichier et le
répète entre chaque paire de couplets successifs. Un bloc sans marque est
considéré comme un couplet ; `<!-- couplet -->` est aussi accepté.

Un pont peut être identifié par `<!-- pont -->` : il reste à sa place et
n'entraîne pas l'ajout d'un refrain autour de lui. Ces marques ne sont pas
affichées sur les diapositives. Un seul bloc peut être marqué comme refrain.
Sans refrain marqué, le découpage reste celui du fichier Markdown.

Exemple :

```markdown
<!-- refrain -->
Paroles du refrain

---

Paroles du premier couplet

---

Paroles du deuxième couplet

---

<!-- pont -->
Paroles du pont
```

Cet exemple produit : refrain → couplet 1 → refrain → couplet 2 → pont.
Le refrain n'est pas ajouté automatiquement après le dernier couplet.

Pour choisir précisément l'ordre, ajouter une directive en tête du fichier :

```markdown
<!-- ordre: R C1 R C2 R -->

<!-- refrain -->
Paroles du refrain

---

<!-- couplet: C1 -->
Paroles du premier couplet

---

<!-- couplet: C2 -->
Paroles du deuxième couplet
```

Cet exemple produit : refrain → couplet 1 → refrain → couplet 2 → refrain.
Chaque partie est écrite une seule fois. La directive peut répéter, omettre
ou réordonner les parties ; aucun refrain supplémentaire n'est inséré.
`R` désigne le refrain, `C1`, `C2`, etc. les couplets, et `P1`, `P2`, etc.
les ponts (par exemple `<!-- pont: P1 -->`). Sans identifiant explicite,
les couplets et les ponts sont numérotés séparément dans leur ordre d'apparition.
Un identifiant utilisé dans l'ordre doit exister et être défini une seule fois.
Sans directive `ordre`, le comportement décrit plus haut est conservé.
L'aperçu Streamlit et le PowerPoint utilisent tous deux cet ordre.

Depuis la racine du projet, sous PowerShell :

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/markdown_to_pptx.py chants/notre_pere_glorious.md -o diaporamas/notre_pere_glorious.pptx
```

Le résultat est `diaporamas/notre_pere_glorious.pptx`. Sans l'option `-o`,
le fichier PowerPoint est créé à côté du fichier source.

Pour choisir le fichier de sortie et la taille maximale du texte :

```powershell
.\.venv\Scripts\python.exe scripts/markdown_to_pptx.py chants/notre_pere_glorious.md -o diaporamas/notre_pere_glorious.pptx --font-size 44
```

La taille diminue automatiquement lorsque le texte est long. Cet ajustement
est une estimation : vérifier le rendu dans PowerPoint ou LibreOffice avant
projection, notamment pour les chants comportant de longues lignes.
Le texte entre `**…**` (ou `__…__`) apparaît en gras dans le PowerPoint,
y compris lorsqu'il ne concerne qu'une partie de la ligne.
Les titres Markdown, l'italique et les liens sont convertis en texte simple ;
les tableaux, images et blocs de code ne sont pas interprétés.

Pour générer le diaporama d'une messe à partir de son index :

```powershell
.\.venv\Scripts\python.exe scripts/markdown_to_pptx.py feuilles_de_chant/index_28eme_dimanche_a.md --index -o diaporamas/messe_28eme_dimanche_a.pptx
```

## Application web

### Éléments de la préparation

L’état de la préparation contient une seule liste `preparation_items` d’objets
`PreparationItem` : chemin du chant ou du texte, titre, moment liturgique,
couplets/versets sélectionnés et identifiant d’occurrence. Déplacer ou retirer
un élément agit sur cet objet entier. Deux occurrences du même chant disposent
d’identifiants distincts et peuvent conserver des moments et des couplets différents.

Les clés des champs et des boutons Streamlit utilisent cet identifiant, jamais
la position dans la feuille. Un déplacement conserve ainsi l’association avec
les valeurs déjà présentes dans le navigateur. Les champs sont synchronisés avant
les opérations sur la liste, y compris pour un changement situé plus bas dans la page.

Les anciennes sessions à trois listes sont converties une fois, puis ces listes
sont supprimées de la session. Les sauvegardes JSON versions 1 et 2 restent lisibles ;
la version 2 conserve son format d’objets `path`, `moment`, `verses`.
Les identifiants d’interface sont recréés à la réouverture. Les générateurs d’exports
reçoivent des vues temporaires dérivées de la liste d’objets après l’édition.

### Sauvegarde des préparations

Chaque préparation dispose d’un identifiant aléatoire dans le paramètre d’URL
`preparation`. Les modifications sont sauvegardées indépendamment de la publication
GitHub, y compris avant l’envoi et lors des relances Streamlit après déplacement.
Les brouillons JSON conservent titre, date, chants/textes, ordre, moments, couplets
et sources AELF. Les jetons et codes de publication sont exclus.

Les fichiers `.cantus.json` sont encodés en UTF-8 et indentés sur plusieurs lignes.
Le format version 2 regroupe les chants dans `preparation.songs`, un tableau ordonné
d’objets contenant `path` (chemin relatif ou identifiant de texte AELF), `moment`
et `verses` (liste des couplets sélectionnés). Les doublons sont conservés ;
`verses: null` conserve tous les couplets et `verses: []` n’en sélectionne aucun.
Par compatibilité, pour les anciens psaumes sans balises de parties, `[]`
conserve le texte entier : ces fichiers n’avaient aucun couplet sélectionnable.
Les sauvegardes version 1 restent importables et sont réenregistrées en version 2.

Le répertoire par défaut est `.cantus-drafts/` (ignoré par Git). Configurer
`CANTUS_DRAFT_DIR` vers un volume persistant et accessible en écriture pour conserver
les brouillons après redémarrage ou redéploiement. Avec plusieurs instances, elles
doivent utiliser le même stockage. Un stockage éphémère, notamment selon l’hébergement
Streamlit, ne garantit pas la conservation après remplacement du serveur.
Les écritures utilisent un fichier temporaire synchronisé puis un remplacement
atomique pour préserver le brouillon précédent en cas d’échec.

Le lien est une clé d’accès au brouillon, sans compte utilisateur : ne pas le publier
ni journaliser ses paramètres. Ne pas ouvrir le même brouillon simultanément dans
plusieurs onglets pour le modifier. Un nouveau lien crée un brouillon distinct.
Les fichiers ne sont pas publiés sur GitHub Pages. Prévoir la sauvegarde et la
gestion de rétention de ce répertoire dans l’exploitation du serveur.

L’interface propose aussi un export/import `.cantus.json`, indépendant du serveur.
Une restauration valide tout le document et les chants avant de modifier la session.
Un brouillon illisible n’est jamais écrasé automatiquement par une sélection vide.

### carnet de chants

Dans la préparation, l'ajout d'un chant typé l'insère selon l'ordre des moments
liturgiques. Un psaume ajouté est placé après le Gloria et avant l'Alléluia.
Les titres du carnet
au format « Messe de … - Gloria » ou « Messe de … - Alléluia » sont reconnus.
La version du psaume trouvée dans le carnet conserve ses paroles et sa mise en
forme. Les intitulés AELF des lectures et de l’Évangile s’ajoutent séparément
avec leurs boutons dédiés. Ils se déplacent et se retirent comme les chants,
et leur ordre est conservé dans les exports et à la réouverture d’une feuille.
Le psaume et l’Alléluia n’insèrent plus ces intitulés automatiquement.

Le sélecteur **Choisir un psaume ou cantique à ajouter** reprend les 217 références
de la page HTML Psautier.org. Chaque ajout conserve les autres chants et permet
plusieurs psaumes ou cantiques, avec le même réordonnancement et le même choix
de strophes que les chants. Sous réserve des droits de reproduction, le premier
ajout importe le texte complet avec ses soulignements et son gras dans
`chants/psautier_<référence>.md` ; les suivants réutilisent ce fichier local sans
l’écraser. La source et les mentions de droits sont conservées en métadonnées.
Les doxologies annexes et commentaires ne sont pas importés.
Le changement de date ou de messe AELF présélectionne aussi le psaume du jour
dans ce sélecteur si sa référence y figure ; le choix reste modifiable avant ajout.
Pour déployer ces ajouts ailleurs, transférer aussi les fichiers du carnet.

À la récupération sur AELF, les psaumes bénéficient des soulignements, du gras
éventuel et des retours à la ligne de psautier.org. L’index des pages est fourni
dans `scripts/psautier_index.json`, extrait de l’index HTML du site. Seuls les
passages dont les paroles correspondent sont enrichis : refrain, sélection des
versets, ponctuation et strophes restent ceux de l’AELF. Les prières et commentaires
du site ne sont pas importés. La source de la mise en forme est conservée dans les
informations du psaume, avec les paroles mises en forme pour la réouverture et
les exports HTML, Word et PowerPoint. Les pages consultées sont mises en cache en
mémoire. En cas d’indisponibilité du site ou de correspondance ambiguë, le texte
AELF est conservé ; un nouvel essai de récupération peut enrichir la mise en forme.
Les versions du carnet restent prioritaires. Les cantiques et les références
sans page correspondante conservent leur présentation AELF.
Les références numériques sans préfixe « Ps » sont également reconnues.
Lorsqu’une strophe saute des demi-versets, les lignes correspondantes sont mises
en forme séparément, sans réintroduire les passages omis.

Le moment **Notre Père** suit **Anamnèse** et précède **Agneau de Dieu** (Agnus).
Les chants « Notre Père » sont reconnus et insérés à cette place. Si un tel
chant est sélectionné, aucun titre « Notre Père » supplémentaire n'est ajouté
après l'anamnèse dans l'aperçu ou les exports. Sinon, ce titre reste ajouté automatiquement.

Le champ **Rechercher un chant par titre ou paroles**, disponible dans la préparation
et dans le **carnet de chants**, filtre tout le catalogue à partir d’un titre ou
d’une phrase des paroles. Les accents, majuscules, ponctuations et retours à la
ligne sont ignorés. Effacer le champ réaffiche tous les chants.
Dans le **carnet de chants**, cette recherche s’étend aussi aux noms des auteurs
et compositeurs renseignés dans les métadonnées des chants.
L’onglet **carnet de chants** permet ensuite de vérifier les paroles sans l’ajouter à une
célébration. Les parties sont affichées dans l’ordre de projection, avec les
reprises du refrain et la mise en forme Markdown. La préparation en cours est
conservée pendant la consultation.

### Ajouter un chant sur GitHub

Dans **carnet de chants**, cliquer sur **Ajouter un chant**, renseigner le
**Titre du chant**, les **Paroles (Markdown)** et, si souhaité, le **Type du chant
dans le carnet**, puis cliquer sur **Enregistrer**. Le titre devient un commentaire
de métadonnées ; les paroles acceptent les séparateurs `---`, les repères de
parties et la directive `ordre` habituels. **Annuler** abandonne la création.

Le fichier `chants/*.md` est nommé automatiquement à partir du titre, sans accents.
Si ce nom existe déjà, l'ajout est refusé : préciser par exemple l'auteur ou la
messe dans le titre pour distinguer les versions. La création GitHub n'envoie
aucun SHA et ne peut pas écraser un fichier existant, même créé entre-temps.
L'ajout utilise le même accès GitHub que l'édition et reste disponible si le
catalogue est vide. Après succès, le nouveau chant est sélectionné dans le carnet
et disponible pour la préparation. La sélection de la célébration est conservée.
En cas d'erreur, le brouillon reste affiché et aucun fichier local n'est créé.

### Modifier un chant sur GitHub

Dans **carnet de chants**, sélectionner un chant, cliquer sur **Modifier**,
puis modifier les paroles dans l’**Éditeur visuel**, ouvert par défaut. Chaque
strophe dispose de sa propre zone de saisie. La barre propose **Gras**,
**Souligner**, **Annuler**, **Rétablir** et un zoom de travail de 16 à 40 px.
Le zoom ne modifie pas les exports.
Le bouton **Ajouter une strophe**, sous les paroles, crée une nouvelle carte à la
fin et y place le curseur. Renseigner ses paroles avant d’enregistrer ; elle peut
être déplacée dans **Ordre de présentation**. L’ajout peut être annulé ou rétabli
avec la barre d’outils et reste conservé lors d’un passage au mode source.
Les raccourcis Ctrl+B, Ctrl+U, Ctrl+Z et Ctrl+Maj+Z sont disponibles (Cmd sur Mac).

**Informations du chant** regroupe titre, auteur, compositeur, tonalité, accords,
sources, partitions et type. **Ordre de présentation** permet de déplacer chaque
passage, y compris les reprises du refrain, avec des flèches. L’ordre est enregistré
dans une directive explicite uniquement s’il a changé. **Aperçu des paroles**
propose une feuille continue et une projection sur fond noir, actualisées pendant
la saisie ; cet aperçu ne remplace pas la vérification des fichiers exportés.

Le mode avancé **Source Markdown** donne accès au document complet : titre,
métadonnées, ordre, repères, séparateurs et paroles. Les changements sont conservés
lors des passages entre les deux modes. La source est enregistrée sans réécriture
si les champs dédiés restent inchangés. Les parties non modifiées visuellement
conservent leur texte source. Un document invalide reste accessible en mode source.
L’historique Annuler/Rétablir concerne les paroles et leur ordre dans la session
visuelle courante ; un changement de mode démarre un nouvel historique.

Saisir le **Code de publication**, puis cliquer sur **Enregistrer**. Le bouton
transmet aussi la toute dernière frappe. **Annuler les modifications** ferme
l’éditeur visuel sans enregistrer. Le brouillon reste en session pendant l’édition
et après une erreur d’envoi ; il ne constitue pas une sauvegarde après fermeture
ou rechargement du navigateur.

Le gras est enregistré en Markdown (`**texte**`) et le soulignement avec `<u>`.
Les deux styles sont conservés dans la consultation, les feuilles HTML et Word
et les exports PowerPoint. Les balises restent accessibles en mode source.
Le formulaire charge la dernière version du fichier sur GitHub. Un enregistrement
crée un commit dans le même fichier `chants/*.md`, sur la branche configurée.
Le nom du fichier reste stable lorsque son titre change.

Le jeton, le dépôt et la branche sont les mêmes que pour la publication des
feuilles : le jeton doit avoir la permission **Contents: Read and write**.
Le bouton reste désactivé tant que le jeton n’est pas configuré. Le jeton reste
côté serveur. L'ajout et la modification demandent le même **Code de publication**
que GitHub Pages (`github.publish_password` ou `SHEET_PUBLISH_PASSWORD`).
Ce code est vérifié côté serveur avant chaque enregistrement. Sans jeton ou sans
code configuré, les boutons d'ajout et de modification sont désactivés.
Le paramètre `edit_password` n’est plus utilisé et peut être retiré des secrets.

```toml
[github]
token = "VOTRE_JETON_GITHUB"
repository = "eboyard/cantus"
branch = "main"
publish_password = "UN_CODE_LONG_RESERVE_AUX_ORGANISATEURS"
```

Les séparateurs `---`, les marques de parties et la directive `ordre` sont
éditables dans le mode source. Les éventuels commentaires d’auteur, d’accords,
de tonalité et d’informations y sont également visibles. Les valeurs
des commentaires de métadonnées sont des chaînes JSON pour conserver les retours
à la ligne. Ces informations ne sont pas projetées dans les exports.

Si le fichier change pendant l’édition, GitHub refuse l’écriture grâce au SHA
de la version chargée. Le brouillon reste affiché : le copier avant d’annuler
et de rouvrir la dernière version. Une erreur d’envoi ne modifie pas la copie
locale. Après succès, la copie utilisée par l’application est actualisée et
les exports en cours doivent être régénérés. Les feuilles déjà publiées
conservent leur contenu. Les autres instances de l’application récupèrent les
changements au prochain déploiement ; la lecture du catalogue reste locale.

L’API utilisée est documentée dans
[GitHub Contents](https://docs.github.com/en/rest/repos/contents#create-or-update-file-contents).

### Feuilles publiées

L’onglet **Feuilles publiées** intègre le site GitHub Pages dans un cadre avec
défilement et propose aussi un bouton pour l’ouvrir dans un nouvel onglet.
L’adresse est définie par `GITHUB_PAGES_URL` et vaut par défaut
`https://eboyard.github.io/cantus/`. La consultation nécessite Internet.

### Aide en ligne

L’onglet **Aide en ligne** de l’application propose un guide destiné aux
utilisateurs, consultable en entier ou par rubrique, tout en conservant la
préparation dans l’onglet **Préparer la célébration**. Il couvre la sélection
des chants, la reprise d’une feuille, les exports PowerPoint, HTML et Word,
la publication et les difficultés courantes.

Son contenu est maintenu dans [help/guide_utilisateur.md](help/guide_utilisateur.md)
et intégré directement au déploiement Streamlit, sans service supplémentaire.
Lors d’un changement du parcours utilisateur, mettre aussi à jour ce guide.

### Choisir les couplets d’une feuille

Dans **Ordre des chants et des textes**, la liste **Couplets à garder** de chaque chant propose
une case à cocher par couplet, avec le début de ses paroles. Toutes les cases sont
masquées lorsqu’il n’y a qu’un seul couplet, conservé automatiquement. Elles sont
cochées par défaut ; décocher les couplets à retirer. Les choix
s’appliquent à l’aperçu, au PowerPoint et aux feuilles HTML téléchargées, publiées et Word imprimables.
Ils sont propres à chaque occurrence et suivent les déplacements du chant.
Le carnet reste intact ; les refrains suivent les couplets retenus et les ponts
sont conservés. Les numéros des couplets du document Word restent ceux du carnet.
Après un changement, générer à nouveau les documents avant la publication.
Le PowerPoint contient uniquement les couplets cochés, avec les refrains et les ponts.
Après un changement de couplets, recréer le PowerPoint pour télécharger la version à jour.

### Choisir les versets d’un psaume

La préparation affiche **Versets à garder** pour les types `Psaume` et `Cantique`,
y compris pour les anciens psaumes du carnet et les imports Psautier.org.
`selected_song_parts` rend leurs strophes sélectionnables sans réécrire les fichiers.
Sans balises de parties ni directive d’ordre, les strophes sont séparées par `---`
ou des lignes vides ; leurs identifiants `C1`, `C2`, etc. restent stables après filtrage.
Une directive d’ordre explicite conserve ses identifiants et ses répétitions.
Les psaumes AELF déjà balisés gardent leur découpage et leur refrain.

La sélection est partagée par l’aperçu, les exports et la reprise des feuilles.
Le refrain seul peut être conservé, même avec une unique strophe. Sans refrain,
l’interface garde au moins une strophe. Les anciens brouillons qui enregistraient
`[]` pour un psaume entièrement sans balises retrouvent le texte complet ; la prochaine
sauvegarde mémorise explicitement les strophes cochées. Les autres chants conservent
leur règle : seuls les couplets balisés sont sélectionnables.

### Repartir d’une feuille existante

Ouvrir **Repartir d’une feuille existante**, puis choisir la source :

- **Une feuille publiée** : choisir une paroisse et une date dans
  **Choisir une feuille de chants existante**.
- **Un fichier JSON sauvegardé** : utiliser **Charger un fichier JSON sauvegardé**
  pour reprendre une préparation `.cantus.json` téléchargée auparavant. Le titre,
  la date, les chants, les moments et les couplets sont restaurés dans un nouveau
  brouillon. Un fichier invalide laisse la préparation actuelle intacte.

Pour une feuille publiée, la sélection remplace immédiatement
la liste des chants par ceux de la feuille, dans le même ordre, y compris les chants
présents plusieurs fois. Vous pouvez ensuite ajouter, retirer ou déplacer des chants
et créer une nouvelle feuille HTML, un document Word ou un PowerPoint. Le nom de la nouvelle
célébration et sa date restent à choisir pour cette nouvelle feuille.

Les feuilles présentes dans `docs/` sont proposées au démarrage. Le bouton
**↻**, à droite de la liste, récupère les feuilles sur le dépôt et la branche
configurés, notamment les feuilles publiées après le démarrage de Streamlit. La lecture
utilise le jeton configuré côté serveur ; un dépôt public peut aussi être lu sans jeton.

Les anciennes feuilles sont reconnues à partir des titres de leur sommaire
(en tolérant les différences de casse, d’accents et de ponctuation). Les nouvelles
feuilles conservent la référence du chant dans sa section de paroles pour permettre sa
reprise même si son titre change. Si un chant manque ou si plusieurs chants ont le même
titre, un message les signale et la liste actuelle reste intacte.

### Feuille de chants à imprimer dans Word

Après avoir choisi et ordonné les chants, utiliser le bloc **Générer les documents** :
choisir la **Paroisse** et la **Taille du texte imprimé**, puis cliquer sur
**Générer les documents**, puis **Télécharger les documents** à sa droite. Le ZIP
contient le PowerPoint, la feuille HTML pour mobile, le document Word à imprimer
et la sauvegarde JSON de la préparation. Réimporter ce JSON permet de reprendre
le titre, la date, la paroisse, les chants, les moments et les couplets choisis.
Le nom de l’église est déduit de la paroisse choisie. L’adresse du site est configurée
par la variable d’environnement `GITHUB_PAGES_URL`.
Un autre réglage ou une autre sélection invalide
l’ensemble des fichiers : les générer à nouveau avant de les enregistrer.

**Générer les documents** publie automatiquement la feuille HTML sur GitHub Pages,
sans code de publication à saisir. Une feuille de la même paroisse et de la même
date est mise à jour. Le ZIP reste téléchargeable si la publication échoue ;
cliquer à nouveau sur **Générer les documents** permet de réessayer.

Le modèle `templates/feuille_chants.dotx` reprend la feuille de Saint Pierre–Boussy
du 14 novembre 2026 : A4 portrait, police Calibri 12 points par défaut, photo de
l’église, date et lieu, nom de la célébration, rubriques grasses soulignées, titres
italiques, refrains gras et couplets courts côte à côte. Les strophes longues
occupent la largeur disponible. Le document ajoute des pages selon le contenu ;
la taille choisie (9, 10, 11 ou 12 points) n’est jamais réduite automatiquement.
Les soulignements des psaumes, les couplets choisis, leur numérotation d’origine,
l’ordre des parties, les ponts et les introductions des lectures sont conservés.
Le refrain complet paraît une fois, puis les reprises sont indiquées par
« Refrain ». L’illustration de la Cène accompagne l’Agneau de Dieu.

Le lieu est modifiable pour chaque feuille. La date suit la date de célébration
sélectionnée. Un changement de date, de lieu, de taille, de chant, de couplet ou
de moment nécessite une nouvelle génération. Ouvrir le résultat dans Word pour
vérifier l’aperçu, ajuster la disposition et imprimer en recto verso avec
retournement sur le bord long. Word calcule la pagination à l’ouverture ; aucun
nombre de pages approximatif n’est affiché dans l’application.

Pour adapter la présentation, ouvrir le fichier DOTX dans Word et modifier les
styles `Cantus` ou les images, puis enregistrer au même emplacement. Conserver
les emplacements `{{DATE}}`, `{{LIEU}}`, `{{CELEBRATION}}`, `{{ANNEE}}`,
`{{CHANTS}}` et `{{ILLUSTRATION}}`. Le générateur `scripts/word_song_sheet.py`
utilise ce modèle à chaque création et produit un DOCX autonome, sans installation
de Word sur le serveur. L’ancien module PDF reste disponible pour les scripts
existants, mais n’est plus proposé dans l’interface.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

### Feuille de chants pour téléphone

La section **Feuille de chants pour téléphone** permet de créer et télécharger
un fichier `.html` à partir des chants sélectionnés. Choisir la **Date de la célébration**
avant de créer la feuille : elle apparaît dans son titre et sert aussi à la publication
sur GitHub Pages. Le **Moment de la messe** choisi dans l’éditeur apparaît au-dessus
du titre de chaque chant, dans le fichier téléchargé et dans la version à publier.
Les moments implicites Gloire à Dieu, Psaume, Acclamation de l’Évangile, Sanctus
et Agneau de Dieu ne sont pas affichés.
Les rubriques non renseignées des chants intermédiaires sont omises.
Un changement de date ou de rubrique nécessite de générer à nouveau les documents avant la publication.
Les chants se suivent
directement, sans sommaire, sur une seule colonne adaptée aux petits écrans, avec des paroles
en gras lorsque le Markdown le demande. L'ordre des chants et l'alternance
couplets/refrain sont les mêmes que pour le PowerPoint.

Transférer le fichier sur le téléphone, puis l'ouvrir avec un navigateur.
Le document contient son style et ses paroles : après téléchargement,
aucune connexion Internet n'est nécessaire. Le partage public utilise GitHub Pages,
avec une page HTML par paroisse et date.
La feuille HTML est créée en même temps que le PowerPoint et le document Word.

### Publier les feuilles avec GitHub Pages

GitHub Pages publie les feuilles depuis le dossier `docs` de `main`. Il n'est pas nécessaire
de déployer Streamlit pour la lecture des feuilles, ni de configurer une base de données.

Configuration initiale du dépôt `eboyard/cantus` :

1. Ouvrir **Settings → Pages** sur GitHub.
2. Choisir **Deploy from a branch**, la branche **main** et **/docs**.
3. Enregistrer. Ces réglages sont décrits dans la
   [documentation GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site).

Pour chaque célébration :

1. Préparer les chants dans Streamlit et choisir la **Date de la célébration**.
2. Dans **Générer les documents**, choisir la paroisse et la taille du texte, puis
   cliquer sur **Générer les documents** pour créer les fichiers et publier la feuille,
   puis **Télécharger les documents**.
   Extraire le ZIP et vérifier les documents. Conserver le JSON pour reprendre la préparation.
3. La génération crée automatiquement un commit contenant la feuille HTML et l'index
   de la paroisse sur `main`, sans code à saisir. Une nouvelle génération remplace
   la feuille de la même paroisse et de la même date.
4. Attendre la fin du déploiement **pages build and deployment** dans l'onglet **Actions**,
   puis ouvrir le lien pour vérifier la feuille avant de distribuer le QR code.

L'adresse est de la forme
`https://eboyard.github.io/cantus/saint-pierre/2026-10-18/`.
Le fichier publié est `docs/saint-pierre/2026-10-18/index.html`. Le dossier `docs` ne figure
pas dans l'URL publique. Le QR code peut être téléchargé
depuis la page des feuilles publiées de la paroisse pour impression.

Chaque paroisse possède aussi une page regroupant ses feuilles, de la date la plus
récente à la plus ancienne :

- [Boussy-saint-Antoine](https://eboyard.github.io/cantus/boussy-saint-antoine/)
- [Quincy-sous-Sénart](https://eboyard.github.io/cantus/quincy-sous-senart/)

Dans chaque index, une icône QR à côté du lien de chaque feuille publiée permet
d’afficher son QR code et de le télécharger au format SVG pour impression.
Le QR code est intégré à l’index et reste disponible pour les anciennes feuilles.


À chaque publication directe, cet index est reconstruit à partir des feuilles
présentes sur la branche GitHub et de la nouvelle feuille. Un remplacement ne crée
pas de doublon. La feuille et l'index sont publiés ensemble ; si la branche change
pendant l'envoi, la publication est refusée pour conserver les modifications concurrentes.
Le bouton **Toutes les feuilles de la paroisse** permet d'ouvrir cet index après publication.
L'enregistrement local met également l'index à jour à partir des feuilles locales.
Le ZIP contient uniquement la nouvelle feuille et son QR code : après un envoi manuel,
l'index distant sera actualisé lors de la prochaine publication directe pour cette paroisse.
Le bouton **Générer les documents** envoie automatiquement la feuille à GitHub.
Le succès de l'envoi confirme le commit, pas la fin du déploiement Pages.

Une même paroisse et une même date donnent toujours la même adresse. Pour remplacer
une feuille, cliquer à nouveau sur **Générer les documents**.
La feuille correspondante est automatiquement mise à jour. Si le fichier change pendant
l'envoi, GitHub refuse la mise à jour concurrente et l'application affiche une erreur.
Conserver les dossiers des anciennes célébrations pour maintenir leurs liens actifs.
Les feuilles sont des copies HTML : modifier ensuite le catalogue des chants ne les change pas.
Pour plusieurs offices le même jour, utiliser des noms distincts comme « Saint-Pierre matin »
et « Saint-Pierre soir ». Le QR code SVG est téléchargeable pour impression.

La publication directe fonctionne aussi depuis Streamlit Community Cloud. Les options
de téléchargement ZIP et d'enregistrement local restent disponibles : elles créent
`docs/paroisse/date/index.html`, `qr.svg` dans le même dossier que la feuille, et `docs/.nojekyll`.
Extraire le ZIP à la racine du dépôt, pas à l'intérieur de `docs`. Si vous utilisez
ces options, l'envoi sur GitHub reste manuel. Les anciennes feuilles stockées à la racine
doivent être recopiées sous `docs` avec la même structure paroisse/date pour conserver
leurs adresses et QR codes après le changement de source Pages.

### Configurer la publication directe une seule fois

1. Dans GitHub, créer un **fine-grained personal access token** avec une expiration,
   limité au dépôt `eboyard/cantus`, et la permission **Contents: Read and write**.
   Aucun droit Workflows n'est nécessaire. Voir l'[API GitHub Contents](https://docs.github.com/en/rest/repos/contents).
2. Copier [.streamlit/secrets.toml.example](.streamlit/secrets.toml.example) dans
   `.streamlit/secrets.toml` en local, ou coller la configuration dans **Settings → Secrets**
   de l'application Streamlit Community Cloud.

```toml
[github]
token = "VOTRE_JETON_GITHUB"
repository = "eboyard/cantus"
branch = "main"
publish_password = "UN_CODE_LONG_RESERVE_AUX_ORGANISATEURS"
```

Le jeton reste côté serveur et n'est jamais inclus dans la feuille, le ZIP ou le QR code.
La génération publie automatiquement, sans code à saisir. `publish_password` reste
utilisé pour créer ou modifier les chants du carnet, mais n’est pas requis pour publier une feuille.
Ne pas versionner `.streamlit/secrets.toml` (il est ignoré par Git).
Sans jeton configuré, les documents restent téléchargeables et la publication est désactivée.
Les variables `GITHUB_TOKEN`, `GITHUB_REPOSITORY`, `GITHUB_BRANCH` et `SHEET_PUBLISH_PASSWORD`
peuvent remplacer ces réglages. Pour un autre dépôt ou un domaine personnalisé,
définir également `GITHUB_PAGES_URL`.
La branche configurée doit être celle publiée par Pages et autoriser les commits du jeton.
L'application ne modifie pas les réglages Pages et ne contourne pas les protections de branche.

Les tests de publication simulent l'API GitHub : la première publication réelle doit
être faite après configuration du jeton. Aucun fichier n'est envoyé automatiquement au démarrage.

Pour personnaliser le nom affiché dans la liste des chants et l'aperçu,
ajouter un tag facultatif en tête du fichier Markdown :

```markdown
<!-- titre: Kyrie (Messe de Saint Augustin) -->
```

La casse, les accents et la ponctuation du titre sont conservés. Si le tag
est absent ou vide, le nom du fichier sert de titre comme auparavant.
Ce tag n'apparaît pas dans les paroles ni sur les diapositives. Il peut
précéder ou suivre la directive `ordre`, avant les paroles.

Les crédits des paroles et de la musique se renseignent séparément :

```markdown
<!-- auteur: Didier Rimaud -->
<!-- compositeur: Jacques Berthier -->
```

Ces métadonnées sont conservées lors de l’édition et restent masquées dans les
paroles et les exports. Les crédits du carnet ont été repris du tableau
`auteurs-compositeurs-chants.md`, y compris ses variantes et mentions à confirmer.

Installer les dépendances puis lancer l'application en local :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Pour la publier sur Streamlit Community Cloud, connecter le dépôt GitHub,
choisir la branche et indiquer `app.py` comme fichier principal. Régler les
droits d'accès de l'application selon les utilisateurs prévus.

L'option `--index` lit les lignes du tableau dans leur ordre, puis assemble
les chants liés dans la dernière colonne. Les chemins sont relatifs au fichier
index. Les refrains marqués sont répétés à l'intérieur de chaque chant.
Une diapositive vide sur fond noir sépare chaque entrée de la suivante,
sans diapositive vide au début ni à la fin du diaporama.
Une entrée sans lien produit une diapositive contenant seulement son titre ;
un lien vers un fichier absent provoque une erreur.

Dans VS Code, ouvrir le dossier du projet puis appuyer sur **Ctrl+Maj+B**
(ou choisir **Terminal → Exécuter la tâche → Messe : générer le diaporama**).
Saisir le chemin de l'index, relatif au projet ou absolu, sans guillemets,
par exemple `feuilles_de_chant/index_28eme_dimanche_a.md`.

La tâche utilise le Python de `.venv` installé ci-dessus et génère
`diaporamas/messe_28eme_dimanche_a.pptx` pour cet exemple. Le nom est déduit
de celui de l'index : le préfixe `index_` est remplacé par `messe_` ; sans
préfixe `index_`, `messe_` est ajouté. Une nouvelle exécution remplace le
diaporama du même nom. Le terminal affiche le résultat ou l'erreur.

L'option `--output-dir diaporamas` permet aussi de choisir ce dossier depuis
la ligne de commande, avec le même nom automatique.
