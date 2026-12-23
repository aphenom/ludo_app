# BetLudo – plateforme (Django)

La plateforme gère les comptes, les portefeuilles, les mises, la création des parties et l'espace administrateur. Le jeu lui-même tourne sur le serveur de jeu (dépôt `mern-ludo`).

```
Joueur ──► Django (ce dépôt) ──── lien signé ────► Serveur de jeu Node + front React (mern-ludo)
             ▲                                              │
             └──────── résultat signé HMAC (POST) ──────────┘
```

- Django est la seule source de vérité pour l'argent : il débite les mises, crédite les gains et tient le grand livre.
- Le serveur de jeu est la seule source de vérité pour le jeu. Il tire le dé (aléatoire cryptographique), valide chaque coup, désigne le vainqueur et l'envoie à Django avec une signature HMAC.
- Le navigateur n'a aucune autorité. Il reçoit un jeton signé qui le lie à une partie et à une place.

## Modes et types de partie (Gestion › Configuration)

| Réglage | Effet |
|---|---|
| **Argent réel activé** | Désactivé (par défaut) : tout se joue en jetons virtuels non convertibles (bonus de bienvenue, bonus quotidien, parrainage). Activé : mises en FCFA, dépôts et retraits Mobile Money. **À n'activer qu'avec un agrément de l'autorité des jeux** (LONACI en Côte d'Ivoire). |
| Mode contre l'ordinateur | Gain = mise × multiplicateur (1,8 par défaut). Le dé est le même pour le bot et pour le joueur. |
| Parties privées / publiques | 2 à 4 joueurs, lien de partage, commission sur la cagnotte (10 % par défaut). |
| Création de parties ouverte | Coupe-circuit qui bloque toute nouvelle partie. |
| Paliers de mise, min/max, mise libre | Montants proposés aux joueurs. |
| Délai par tour, rejouer après un 6, délai d'attente | Règles de partie. |
| Sortir un pion avec un 1 | Activé (par défaut) : un pion sort de sa base sur un 6 ou un 1. Désactivé : uniquement sur un 6. |
| Barrages | Activé (par défaut) : deux pions d'une même couleur sur une case forment un barrage que les adversaires ne peuvent ni franchir ni capturer. |
| Dépôts/retraits, plafonds, frais, fournisseur | `manuel` (un administrateur valide) ou `cinetpay`. |

Quand on change de mode ou de règles, les parties déjà créées gardent leur devise et leurs règles. Les nouvelles parties utilisent le nouveau mode.

## Flux d'argent

| Moment | Écriture au grand livre |
|---|---|
| Création ou inscription à une partie | `MISE` (débit du joueur) |
| Sortie avant le démarrage, expiration, annulation par l'admin | `REMBOURSEMENT` |
| Fin de partie multijoueur | `GAIN` au vainqueur (cagnotte − commission), `COMMISSION` (plateforme) |
| Fin de partie contre l'ordinateur | `GAIN` si le joueur gagne, `RESULTAT_BOT` (plateforme, positif ou négatif) |
| Dépôt validé / retrait demandé / retrait refusé | `DEPOT` / `RETRAIT` (montant retenu dès la demande) / `RETRAIT_ANNULE` |
| Bonus, ajustement admin | `BONUS` / `AJUSTEMENT` (avec le nom de l'administrateur) |

Toutes les opérations passent par `player/services.py` dans une transaction avec verrou de ligne : pas de double crédit ni de solde négatif. Le règlement d'une partie est idempotent.

## Espace administrateur (`/gestion/`, comptes « staff »)

- **Tableau de bord** (24 h, 7 j, 30 j, 90 j, 1 an) :
  - argent : mises, résultat et marge de la plateforme, commissions, résultat contre l'ordinateur et taux de victoire du bot, gains versés, dépôts et retraits, soldes dus aux joueurs, mises immobilisées ;
  - joueurs : inscrits, actifs 1/7/30 j, rétention J7, conversion, parrainages ;
  - parties : par type, taux de remplissage, durée moyenne, heures de pointe ;
  - plus gros joueurs ;
  - alertes : groupes de joueurs qui jouent souvent ensemble avec le même gagnant (collusion), joueurs souvent absents.
- **Parties** : recherche, détail, mouvements, journal complet des coups (dé, pion, case de départ, case d'arrivée). Actions : annuler et rembourser, déclarer un vainqueur, marquer « à vérifier ».
- **Joueurs** : soldes, historique, blocage avec motif, levée de pause, ajustement de solde.
- **Dépôts et retraits** : validation ou rejet avec la référence de l'opérateur.
- **Grand livre** : filtres et export CSV.
- **Configuration** : tous les réglages ci-dessus, contenus (FAQ, CGU…) et paliers de mise.
- `/admin/` reste disponible pour les opérations techniques (mots de passe, comptes Facebook…).

## Installation

```bash
cd ludo
python3 -m venv env && . env/bin/activate
pip install -r requirements.txt
cp .env.example .env          # puis remplir les valeurs
python manage.py migrate      # crée aussi la configuration et les paliers par défaut
python manage.py createsuperuser
python manage.py collectstatic --noinput
python manage.py test         # 95 tests : argent, parties, pages, connexion SMS, Jèko, notifications
```

En développement, mettre `DB_ENGINE=sqlite` et `DEBUG=True` dans `.env`, puis lancer `python manage.py runserver`.

### Tâche périodique (obligatoire)

```cron
*/5 * * * * cd /chemin/ludo_app/ludo && env/bin/python manage.py verifier_parties
*/5 * * * * cd /chemin/ludo_app/ludo && env/bin/python manage.py envoyer_rappels
*/10 * * * * cd /chemin/ludo_app/ludo && env/bin/python manage.py jeko_verifier
```

Cette tâche :
- rembourse les parties restées incomplètes au-delà du délai d'attente ;
- passe en « à vérifier » les parties démarrées sans résultat après 3 h, par exemple après une panne du serveur de jeu.

`envoyer_rappels` envoie au plus un rappel par joueur et par jour, entre 9 h et 21 h (voir « Notifications »). `jeko_verifier` met à jour les dépôts Jèko restés en attente (utile seulement avec Jèko).

### Production (exemple)

- `gunicorn ludo.wsgi -b 127.0.0.1:8000 -w 3` derrière Nginx (HTTPS).
- Le serveur de jeu sur un sous-domaine, par exemple `jeu.ludo.benepub.com`. Nginx doit relayer les WebSocket :

```nginx
location / {
    proxy_pass http://127.0.0.1:8080;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
}
```

- `GAME_SHARED_SECRET` doit être identique dans les deux `.env`.
- L'URL `https://<plateforme>/api/jeu/evenement/` doit être joignable depuis le serveur de jeu.

### Connexion des joueurs (code SMS, repris de MaxQuiz)

- `/connexion/` : le joueur saisit son numéro et reçoit un **code à 6 chiffres par SMS**. Pas de mot de passe. Le numéro est normalisé : `07 01 02 03 04` devient `2250701020304`.
- Premier passage : on lui demande seulement son pseudo, son pays, un éventuel code de parrainage et la confirmation d'âge. Le lien de parrainage est `/connexion/?ref=CODE` (les anciens liens `/accounts/signup/?ref=` y redirigent).
- Sécurité : code valable 10 minutes, 5 essais, 3 codes par numéro toutes les 15 minutes, 10 codes par adresse IP et par heure.
- Envoi par l'API SMS d'Orange (`SMS_PROVIDER=orange` et clés dans `.env`). Sans réglage, le code est écrit dans les journaux du serveur. `OTP_NUMEROS_TEST` donne des numéros à code fixe, sans SMS.
- L'équipe se connecte toujours avec identifiant et mot de passe sur `/accounts/login/`. Facebook reste possible (« Social application » dans `/admin/`).

### Mise en ligne

Guide complet pour un VPS Apache + ISPConfig : `deploiement/GUIDE-MISE-EN-LIGNE.md`. Le dossier `deploiement/` contient les directives Apache, les services systemd, les tâches planifiées, et les scripts de mise à jour et de sauvegarde.

### Identité visuelle

Tout se règle dans Gestion › Configuration › Identité visuelle :
- le nom de la plateforme ;
- le logo et l'icône : les tailles pour le site, l'application installée et les notifications sont créées automatiquement ;
- l'image d'accueil ;
- trois couleurs (fond, couleur principale, boutons), appliquées aussi à l'écran de jeu ;
- le nom de l'ordinateur.

La police Poppins est hébergée avec le site : aucune requête vers Google.

### Une plateforme par pays (Côte d'Ivoire, RDC…)

Chaque pays a **sa propre plateforme**, avec la même version du code mais sa base, ses comptes, son argent, son serveur de jeu et sa licence. Rien ne circule entre les pays. Le pays se choisit avec la variable `PAYS` du fichier `.env` :

| | `PAYS=CI` (Côte d'Ivoire) | `PAYS=CD` (RDC) |
|---|---|---|
| Monnaie | franc CFA (XOF), sans centimes | dollar (USD), avec centimes |
| Numéros | +225, 10 chiffres (07 00 00 00 00) | +243, 9 chiffres (081 234 5678) |
| Opérateurs | Wave, Orange, MTN, Moov | M-Pesa (Vodacom), Orange, Airtel, Africell |
| Fuseau | Africa/Abidjan | Africa/Kinshasa |
| Paiement en ligne | manuel, Jèko, CinetPay | manuel (connecteur à ajouter) |
| Mises proposées | 200 F à 25 000 F | 0,50 $ à 25,00 $ |

- Tout ce qui dépend du pays se trouve dans `core/pays.py`. Ajouter un pays revient à ajouter une fiche.
- Les montants sont toujours des **entiers dans la plus petite unité** de la monnaie : 1 franc ou 1 centime de dollar. Les joueurs et l'équipe saisissent « 12,50 », et la plateforme enregistre 1250. Il n'y a jamais de conversion entre monnaies.
- **Installation d'un nouveau pays** :
  1. Créer une base vide.
  2. Mettre `PAYS=CD` dans `.env`.
  3. Lancer `python manage.py migrate`.
  4. Lancer `python manage.py appliquer_fiche_pays`. Cette commande règle les mises, les paliers, les minimums et le plafond de dépôt dans la monnaie du pays.
- **Garde-fou** : si la base a été réglée pour un autre pays que `PAYS`, la commande refuse et `manage.py check` affiche un avertissement.
- **Serveur de jeu** : la plateforme lui transmet le symbole de la monnaie et le nombre de décimales. Il affiche donc « 1,80 $ » ou « 1 800 F » sans réglage de son côté.

### Défi du jour, série 🔥 et mission du jour

Tout se règle dans Gestion › Configuration › « Défi du jour, série et missions ». Le suivi est dans Gestion › Défi & fidélité.

- **Défi du jour** : parties **gratuites** contre l'ordinateur (3 essais par défaut), de 12 h à 22 h par défaut. Chaque partie est notée :
  - victoire : 1 000 points ;
  - pion arrivé : 150 points ;
  - capture : 100 points ;
  - rapidité, en cas de victoire : jusqu'à 400 points.

  Les coups joués automatiquement pendant l'absence du joueur retirent des points. C'est le meilleur essai qui compte. Le classement est en direct sur `/defi/` et sur l'accueil.

  Le défi est clôturé 20 minutes après l'heure de fin par la tâche `envoyer_rappels`. Les jetons sont alors versés aux premiers (réglage « jetons gagnés par rang ») et chaque participant reçoit son rang en notification. L'ouverture est annoncée, et cette annonce compte comme le rappel du jour.
- **Série de jours** : un jour compte dès qu'une partie est terminée. Un jour manqué est toléré par semaine. Des jetons sont donnés aux paliers (3, 7, 14 et 30 jours par défaut).
- **Mission du jour** : une mission par joueur et par jour, par exemple terminer 2 parties, capturer 3 pions, ramener 6 pions, gagner contre l'ordinateur, jouer le défi ou jouer avec des amis. Elle rapporte des jetons une fois réussie.
- **Jeu responsable** :
  - la série et les missions n'existent qu'en mode jetons ;
  - en argent réel, le défi reste gratuit mais ne verse aucun jeton. Seul un lot de sponsor (texte) peut être annoncé, et l'équipe le remet ;
  - un joueur en pause de jeu ne peut pas jouer le défi.
- Le serveur de jeu envoie désormais, en fin de partie, les captures, les pions arrivés et les coups de chaque joueur. Il faut donc mettre à jour mern-ludo en même temps.

### Connexion par WhatsApp

Le bouton « Continuer avec WhatsApp » apparaît dès que `WHATSAPP_NUMERO` et `WHATSAPP_APP_SECRET` sont remplis.

1. WhatsApp s'ouvre avec un message déjà écrit, par exemple « Code de connexion BetLudo : BL-7K3Q9P », adressé au numéro de la plateforme.
2. Le joueur appuie sur Envoyer.
3. Meta transmet le message au webhook `/whatsapp/webhook/`, avec le numéro de l'expéditeur garanti par WhatsApp. La page d'attente connecte alors le joueur, ou l'envoie s'inscrire s'il est nouveau.

Les messages reçus ne sont pas facturés par Meta. La réponse « tu es connecté » (`WHATSAPP_REPONSE`) est un message de service : chaque numéro en a 1 000 gratuits par mois, les suivants sont payants. Mettre `WHATSAPP_REPONSE=False` pour ne rien payer du tout.

Le code n'est valable que 10 minutes et sert une seule fois. Chaque adresse IP est limitée à 20 demandes par heure.

Mise en place chez Meta :
- créer une application de type Business sur developers.facebook.com, ajouter le produit WhatsApp et un numéro dédié ;
- déclarer le webhook `https://<plateforme>/whatsapp/webhook/` avec le jeton `WHATSAPP_VERIFY_TOKEN`, puis s'abonner au champ `messages` ;
- copier la clé secrète de l'application dans `WHATSAPP_APP_SECRET` ; pour la réponse, renseigner aussi `WHATSAPP_TOKEN` (jeton permanent d'un utilisateur système) et `WHATSAPP_PHONE_NUMBER_ID`.

Variante payante : `CONNEXION_CODE_PAR=whatsapp` envoie le code à 6 chiffres dans un modèle « authentification » approuvé par Meta (`WHATSAPP_MODELE_CODE`), facturé par message. Si l'envoi échoue, le SMS prend le relais, et le joueur peut toujours demander « Par SMS ».

### Paiement Jèko (repris de MaxQuiz)

1. Mettre les clés `JEKO_*` dans `.env`, puis choisir « Jèko » dans Gestion › Configuration › Fournisseur de paiement.
2. Côté Jèko, déclarer le webhook `https://<plateforme>/paiement/jeko/webhook/` (événement `TRANSACTION_COMPLETED`) et copier son secret dans `JEKO_WEBHOOK_SECRET`.
3. Le joueur choisit montant et opérateur (Wave, Orange Money, MTN, Moov), paie sur la page Jèko et revient sur `/paiement/jeko/retour/`.

Le webhook signé (HMAC-SHA256) est la source de vérité ; le retour du joueur et `jeko_verifier` interrogent aussi Jèko, car un paiement échoué n'envoie pas de webhook. Le solde n'est crédité qu'une fois, et seulement si le montant reçu est exactement le montant demandé (Jèko compte en centimes) ; sinon la demande reste dans Gestion › Dépôts avec une remarque. À valider avec un compte Jèko de test avant la mise en production.

### Notifications et application installable (repris de MaxQuiz)

- **Centre de notifications** (cloche en haut à droite) : partie qui démarre, joueur qui rejoint, victoire ou défaite, partie annulée et mise rendue, dépôt reçu, retrait envoyé ou refusé, bonus de parrainage.
- **Push sur le téléphone** (Web Push, sans service payant) : `python manage.py generer_cles_vapid` une seule fois, puis copier les clés dans `.env`. Le joueur accepte depuis la carte « Activer » ou sa page Notifications. Test : `python manage.py tester_push 0701020304`.
- **Application installable** : manifeste, icônes et service worker (page hors connexion). Une APK TWA peut l'emballer : renseigner `ANDROID_PACKAGE_NAME` et `ANDROID_SHA256_FINGERPRINTS` pour `/.well-known/assetlinks.json`. Une APK WebView peut transmettre son jeton Firebase avec `window.betludoJetonFcm(jeton)`.
- **Rappels** : au plus un par jour, entre 9 h et 21 h. Ils concernent la partie créée qui attend encore des joueurs, et le bonus du jour en mode jetons. Ils s'arrêtent après 3 rappels ignorés et le joueur peut les couper. Il n'y a aucune relance en mode argent réel ni pendant une pause de jeu.
- **Gestion › Notifications** : état des canaux (push, SMS, Jèko) et envoi d'une annonce à un groupe de joueurs. Les joueurs en pause sont exclus, et la relance des inactifs est refusée en argent réel.

### CinetPay (facultatif, remplacé de préférence par Jèko)

Renseigner l'ID du site et la clé API CinetPay dans la configuration, puis choisir le fournisseur « CinetPay ». Côté CinetPay, l'URL de notification est `https://<plateforme>/paiement/cinetpay/notification/`. Chaque notification est revérifiée auprès de l'API CinetPay avant de créditer le joueur.

À valider en environnement de test CinetPay avant la mise en production.

Les retraits restent payés à la main par un administrateur, puis marqués « payés ».
