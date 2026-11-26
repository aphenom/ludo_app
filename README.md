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
python manage.py test         # 20 tests : argent, parties, pages, inscription
```

En développement, mettre `DB_ENGINE=sqlite` et `DEBUG=True` dans `.env`, puis lancer `python manage.py runserver`.

### Tâche périodique (obligatoire)

```cron
*/5 * * * * cd /chemin/ludo_app/ludo && env/bin/python manage.py verifier_parties
```

Cette tâche :
- rembourse les parties restées incomplètes au-delà du délai d'attente ;
- passe en « à vérifier » les parties démarrées sans résultat après 3 h, par exemple après une panne du serveur de jeu.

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

### Connexion des joueurs

- Inscription et connexion par **numéro de téléphone** et mot de passe. Le numéro est normalisé : `07 01 02 03 04` devient `2250701020304`.
- Connexion Facebook possible : créer une « Social application » Facebook dans `/admin/`.
- Mot de passe oublié : il n'y a pas d'e-mail, c'est le support qui réinitialise depuis `/admin/`.

### CinetPay (facultatif)

Renseigner l'ID du site et la clé API dans la configuration, puis choisir le fournisseur « CinetPay ». Côté CinetPay, l'URL de notification est `https://<plateforme>/paiement/cinetpay/notification/`. Chaque notification est revérifiée auprès de l'API CinetPay avant de créditer le joueur.

À valider en environnement de test CinetPay avant la mise en production.

Les retraits restent payés à la main par un administrateur, puis marqués « payés ».
