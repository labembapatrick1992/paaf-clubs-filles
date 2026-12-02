# PAAF S&E : système de suivi-évaluation propre au projet

Un système unique pour la saisie hors connexion, le stockage sécurisé et le tableau de bord des clubs des filles du Kasaï.
Il remplace SurveyCTO et la chaîne mensuelle « exports → script → chiffrement → GitHub ».
La note de conception (1er décembre 2026) décrit les choix ; ce dossier en est la réalisation.

## État d'avancement

| Partie | État |
|---|---|
| Base de données : 13 tables reprenant F1 à F8, référentiel écoles, clubs et personnes | Faite et testée |
| Droits d'accès par profil, appliqués par la base | Faits : 25 tests passent |
| Reprise des données SurveyCTO (`outils/import_surveycto.py`) | Faite et testée |
| Calcul du tableau de bord depuis la base (`outils/calculer_tableau.py`), toutes les heures | Fait et testé (voir plus bas) |
| Application de saisie hors connexion de l'animatrice (`app/src/main/assets/saisie/`) | Faite : parcours complet testé |
| Écrans du superviseur (`saisie/`) : écoles et alertes, fiche école, visite avec grille, validation des séances | Faits : parcours complet testé |
| Tableau de bord branché sur la base, avec connexion par compte | Fait : testé |
| Mise en ligne sur Supabase | À faire par l'équipe S&E (voir plus bas) |

## Architecture

- **Base** : PostgreSQL, hébergée par Supabase. Supabase fournit aussi les comptes de connexion et l'accès en ligne aux tables.
- **Droits** (`db/02_securite.sql`) : chaque table applique des règles par profil.
  - L'animatrice ne lit et n'écrit que ses deux clubs.
  - Le superviseur lit ses écoles et valide les séances, sans pouvoir en modifier le contenu.
  - La coordination ne voit que le tableau de bord agrégé.
  - Le module protection n'est lisible que par le point focal de l'école et l'administrateur.
- **Calcul** (`outils/calculer_tableau.py`) : il remet les lignes de la base dans la forme des formulaires et appelle la fonction `construire()` de `outils/scto_vers_tableau.py`, déjà vérifiée. Le résultat est le même `tableau_de_bord.json` qu'aujourd'hui, donc le tableau de bord, la carte et les rapports Word fonctionnent sans changement. La colonne `type_animatrice` est ajoutée pour la désagrégation validée.
- **Données des filles** : un code par fille, jamais de nom. Chaque saisie porte un identifiant créé sur le téléphone, donc un envoi répété après une coupure ne crée pas de doublon.

## Vérifications faites

1. **Calcul identique** : des exports SurveyCTO fictifs (16 écoles, 32 clubs, 800 filles, 504 séances, 124 visites, 216 questionnaires, 152 tests de formation) ont été importés dans la base. Le tableau de bord calculé depuis la base est identique, ligne par ligne, à celui de `scto_vers_tableau.py`. Seule différence voulue : chaque école a une seule animatrice pour ses deux clubs (modèle validé en décembre 2026).
2. **Droits** : `db/tests/test_droits.sql` couvre l'animatrice, le superviseur, la coordination, le point focal, un formateur et l'accès sans connexion. Les 25 vérifications passent, y compris les refus : écriture dans le club d'une autre école, inscription sans consentement, superviseur qui modifie une séance, séance validée modifiée.

## Application de saisie de l'animatrice

La page `saisie/index.html` s'ouvre dans l'application Android, depuis le lien « Saisie des animatrices » de l'écran d'accueil.

- **Connexion** : identifiant (par exemple `ANI-0104`, qui devient le compte `ani-0104@paaf.local`) et code d'accès. La première connexion se fait avec du réseau ; ensuite, l'application s'ouvre sans réseau avec le même code, vérifié sur le téléphone.
- **Écrans** :
  - mes deux clubs (filles actives, participation du mois, séances du curriculum faites) ;
  - nouvelle séance (séance du curriculum proposée, présence fille par fille par code, méthodes, difficultés, gratuité, collation, protocole d'orientation) ;
  - inscription (code attribué automatiquement, consentement et accord obligatoires) ;
  - sortie du club (point focal demandé en cas de mariage ou de grossesse) ;
  - mes saisies (en attente, refusées, validées ou renvoyées) ;
  - correction d'une séance renvoyée par le superviseur.
- **Hors connexion** : chaque saisie part dans une file d'envoi gardée sur le téléphone (IndexedDB), envoyée automatiquement au retour du réseau, sans doublon. Une saisie refusée par la base reste visible avec le motif du refus.
- **Configuration** : l'adresse du projet Supabase et sa clé publique « anon » sont écrites dans `saisie/config-se.js` à la compilation, à partir des variables GitHub `SUPABASE_URL` et `SUPABASE_ANON_KEY`.

**Testé de bout en bout** dans un navigateur, sur la base de test, avec `tests/mini_supabase.py`. Ce serveur de test imite les échanges de Supabase et applique les vraies règles d'accès. Les 14 vérifications passent :
- refus d'un mauvais code ;
- inscription refusée sans consentement, puis reçue avec son auteur fixé par le serveur ;
- séance saisie sans réseau et gardée sur le téléphone ;
- réouverture de l'application sans réseau ;
- envoi automatique au retour du réseau, sans doublon ;
- séance renvoyée par le superviseur, corrigée, qui repart en validation ;
- sortie pour mariage reçue, et fille retirée des listes de présence ;
- tableau de bord recalculé avec la nouvelle sortie.

## Écrans du superviseur

Même page `saisie/index.html` : le contenu s'adapte au profil du compte connecté.

- **Mes écoles** :
  - écoles visitées ce mois et clubs observés sur deux mois (définitions validées en décembre 2026) ;
  - nombre de séances à valider ;
  - alertes : aucune séance ce mois, contribution demandée, participation sous 60 %, consentements incomplets, école pas encore visitée ;
  - liste des écoles avec leur état de visite.
- **Fiche école** : animatrice et son type, puis pour chaque club la participation du mois, les séances, le curriculum, la dernière observation avec son score, et les actions décidées à la dernière visite.
- **Visite**, possible sans réseau :
  - visite sur place ou appel ;
  - comptage des présentes comparé au registre ;
  - grille de 10 critères avec le score calculé en direct ;
  - consentements et registre de protection ;
  - actions de la dernière visite réglées ;
  - jusqu'à 3 nouvelles actions correctives.
- **Validation** : chaque séance soumise s'affiche avec ses points à vérifier (participation faible, séance courte, contribution demandée, protocole non appliqué). Le superviseur la **valide** ou la **renvoie** avec un commentaire ; l'animatrice voit ce commentaire et corrige.

**Testé de bout en bout** : 15 vérifications passent.
- Les chiffres de l'accueil sont les mêmes que ceux de la base.
- Une séance validée enregistre le superviseur comme valideur ; une séance renvoyée garde son commentaire, et son contenu n'est pas modifié.
- La fiche école affiche l'animatrice et son type.
- Une visite saisie sans réseau est envoyée au retour du réseau, avec sa grille, ses comptages, son action corrective et son auteur.
- Dans le tableau de bord recalculé, l'action corrective est comptée, et la séance renvoyée ne l'est pas tant qu'elle n'est pas corrigée.
- L'animatrice voit sa séance validée.

## Tableau de bord branché sur la base

Dès que l'adresse Supabase est configurée (`saisie/config-se.js`), le tableau de bord passe en **mode compte**.

- Connexion avec l'identifiant et le code du compte, à la place du mot de passe d'équipe.
- Les données affichées sont le dernier tableau calculé dans la base (table `tableau_de_bord`, recalculée chaque heure) : plus de fichier `donnees.enc` à déposer.
- **Qui y a accès** : la coordination, les superviseurs, les formateurs et l'équipe S&E. Une animatrice reçoit un message clair et passe par la saisie.
- **Sans réseau** : la dernière copie reste sur l'appareil et s'affiche marquée « hors ligne ». Le cadenas efface la session et cette copie.
- **Sans configuration**, l'ancien mode (mot de passe d'équipe et `donnees.enc`) fonctionne comme avant : l'application en service ne change pas tant que la base n'est pas en ligne.
- **Rapports Word** : `PAAF_DB_URL=… python outils/calculer_tableau.py --sans-enregistrer --fichier export_tableau/tableau_de_bord.json` produit le fichier que lisent `rapport_mensuel.py` et `rapport_trimestriel.py`.

**Testé** (11 vérifications) :
- refus d'un mauvais code ;
- affichage des chiffres calculés depuis la base pour la coordination, avec tous les onglets ouverts sans erreur ;
- copie hors ligne ;
- session retenue à la réouverture ;
- verrou qui efface la session et la copie ;
- refus pour l'animatrice, accès pour le superviseur ;
- ancien mode intact.

## Mise en ligne (équipe S&E)

1. Créer un projet sur supabase.com : région la plus proche, mot de passe de base conservé hors du dépôt. L'offre gratuite suffit pour l'essai ; l'offre payante (environ 25 $ par mois) évite la mise en veille et inclut les sauvegardes.
2. Dans **SQL Editor**, exécuter `db/01_tables.sql`, puis `db/02_securite.sql`. Ne pas exécuter `db/local/`, qui sert uniquement aux tests.
3. Sur l'ordinateur S&E : `pip install "psycopg[binary]"`, puis reprendre les données existantes avec `PAAF_DB_URL=… python outils/import_surveycto.py dossier_des_exports`.
4. Sur GitHub, ajouter le secret `PAAF_DB_URL` et la variable `PAAF_SE_ACTIF = oui` : le tableau de bord est alors recalculé chaque heure (`.github/workflows/tableau-de-bord.yml`).
5. Créer les comptes des personnes (Authentication › Users, adresse `code@paaf.local`, par exemple `ani-0104@paaf.local`, et code d'accès d'au moins 6 chiffres ; désactiver la confirmation par e-mail). Relier ensuite chaque compte à sa ligne de la table `personnes` (colonne `user_id`), puis affecter les écoles (`ecoles.animatrice_id`, `superviseur_id`, `point_focal_id`).
6. Sur GitHub, ajouter les variables `SUPABASE_URL` et `SUPABASE_ANON_KEY` (Project Settings › API) : l'application compilée ensuite saura où envoyer les saisies.

## Tests en local

Les tests nécessitent PostgreSQL 15 ou plus récent.

```
psql -f db/local/00_supabase_local.sql -f db/01_tables.sql -f db/02_securite.sql   # base de test vide
PAAF_DB_URL=… python outils/import_surveycto.py exports_surveycto                  # données fictives
PAAF_DB_URL=… python outils/calculer_tableau.py --sans-enregistrer --fichier tdb.json
psql -f db/tests/test_droits.sql
```
