# Mise en ligne de Ludofric sur un VPS Apache + ISPConfig

Ce guide met en ligne la plateforme **Côte d'Ivoire**. La RDC se fera plus tard de la même façon (voir la fin).
Le domaine utilisé ici est `ludofric.com`. Si tu prends une autre extension, remplace partout `ludofric.com` par ton domaine :

```bash
sed -i 's/ludofric\.com/ludofric.ci/g' /srv/ludofric/ci/ludo_app/deploiement/*
```

## 0. Ce qu'on installe

| Adresse | Rôle | Service sur le serveur |
|---|---|---|
| `https://ci.ludofric.com` | Plateforme : comptes, portefeuille, parties, gestion | Django (gunicorn) sur 127.0.0.1:8001 |
| `https://jeu-ci.ludofric.com` | Écran de jeu et WebSocket | Node (Socket.IO) sur 127.0.0.1:8081 |
| `https://ludofric.com` | Redirection vers `ci.ludofric.com` (plus tard : choix du pays) | site ISPConfig avec redirection |

Apache (géré par ISPConfig) reçoit tout le trafic en HTTPS avec Let's Encrypt et le transmet aux deux services. Les ports 8001 et 8081 ne sont jamais ouverts sur Internet.

Le code a été testé derrière Apache 2.4 avec exactement les directives de ce dossier : HTTPS, passage en WebSocket (réponse 101), fichiers statiques servis par Apache et échanges signés entre le jeu et la plateforme.

## 1. Avant de commencer

- **Serveur** : Debian 11/12 ou Ubuntu 22.04/24.04, accès root en SSH, 2 Go de mémoire conseillés (la compilation de l'écran de jeu en demande environ 1 Go).
- **DNS** : chez le vendeur du domaine, crée des enregistrements **A** vers l'adresse IP du VPS pour `ludofric.com`, `www`, `ci` et `jeu-ci`. Attends qu'ils répondent avant de demander les certificats :

```bash
dig +short ci.ludofric.com jeu-ci.ludofric.com
```

## 2. Logiciels nécessaires (une fois, en root)

```bash
apt update
apt install -y git python3-venv python3-dev build-essential pkg-config \
               default-libmysqlclient-dev mariadb-client curl
python3 --version          # 3.10 ou plus

# Node 20
curl -fsSL https://deb.nodesource.com/setup_20.x | bash -
apt install -y nodejs
node --version             # v20.x

# Modules Apache utilisés par les directives
a2enmod proxy proxy_http proxy_wstunnel headers rewrite expires
systemctl restart apache2
```

## 3. Le code sur ton GitHub

Les patchs livrés s'appliquent sur tes dépôts `aphenom/ludo_app` et `aphenom/mern-ludo`. Sur ton ordinateur :

```bash
git clone https://github.com/aphenom/ludo_app && cd ludo_app
git checkout -b refonte-betludo
git am /chemin/ludo_app-refonte-betludo.patch
git push -u origin refonte-betludo      # puis fusionne dans la branche principale

# idem pour mern-ludo avec mern-ludo-refonte-betludo.patch
```

## 4. Utilisateur et dossiers

```bash
adduser --system --group --home /srv/ludofric --shell /bin/bash ludofric
mkdir -p /srv/ludofric/ci/{static,media,data,logs,sauvegardes}
chown -R ludofric:ludofric /srv/ludofric
chmod 755 /srv/ludofric /srv/ludofric/ci      # Apache doit pouvoir lire static et media

sudo -u ludofric -H bash -c '
  cd /srv/ludofric/ci &&
  git clone https://github.com/aphenom/ludo_app &&
  git clone https://github.com/aphenom/mern-ludo'
```

Si tes dépôts sont privés, ajoute une **clé de déploiement** en lecture seule (GitHub > dépôt > Settings > Deploy keys) pour l'utilisateur `ludofric`.

## 5. Base de données (dans ISPConfig)

1. **Sites > Database Users > Add** : un utilisateur, par exemple `c1_ludofric`, avec un mot de passe fort.
2. **Sites > Databases > Add** : la base `c1_ludofric_ci`, de type MySQL, avec l'utilisateur ci-dessus et le jeu de caractères **utf8mb4**.

ISPConfig ajoute un préfixe aux noms (`c1_`…). Note les noms exacts.

## 6. La plateforme (Django)

```bash
sudo -u ludofric -H bash
cd /srv/ludofric/ci
python3 -m venv venv
venv/bin/pip install -r ludo_app/ludo/requirements.txt

cp ludo_app/deploiement/env-plateforme.exemple ludo_app/ludo/.env
chmod 600 ludo_app/ludo/.env
# Deux secrets différents :
python3 -c "import secrets; print(secrets.token_urlsafe(50))"   # -> SECRET_KEY
python3 -c "import secrets; print(secrets.token_urlsafe(40))"   # -> GAME_SHARED_SECRET (aussi pour le jeu)
nano ludo_app/ludo/.env      # SECRET_KEY, GAME_SHARED_SECRET, DB_NAME, DB_USER, DB_PASSWORD

cd ludo_app/ludo
../../venv/bin/python manage.py migrate
../../venv/bin/python manage.py appliquer_fiche_pays      # mises, paliers et minimums de la Côte d'Ivoire
../../venv/bin/python manage.py collectstatic --noinput
../../venv/bin/python manage.py createsuperuser           # compte de l'équipe pour /gestion/
../../venv/bin/python manage.py generer_cles_vapid        # copier les 2 clés dans .env (notifications)
../../venv/bin/python manage.py check --deploy
exit
```

## 7. Le serveur de jeu (Node)

```bash
sudo -u ludofric -H bash
cd /srv/ludofric/ci/mern-ludo
npm ci && npm run build                 # écran de jeu compilé dans build/
cd backend && npm ci --omit=dev
cp ../../ludo_app/deploiement/env-jeu.exemple .env
chmod 600 .env
nano .env                               # GAME_SHARED_SECRET identique à la plateforme
exit
```

## 8. Les deux services

```bash
cp /srv/ludofric/ci/ludo_app/deploiement/ludofric-ci-*.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now ludofric-ci-web ludofric-ci-jeu
systemctl status ludofric-ci-web ludofric-ci-jeu --no-pager

curl -sI -H 'Host: ci.ludofric.com' http://127.0.0.1:8001/ | head -1   # Django répond (301 vers https : normal)
curl -s http://127.0.0.1:8081/health                # {"ok":true,...}
```

## 9. Les sites dans ISPConfig

Pour **ci.ludofric.com**, puis **jeu-ci.ludofric.com** : **Sites > Website > Add new website**

- **Domain** : `ci.ludofric.com` (puis `jeu-ci.ludofric.com`) ; **Auto-Subdomain** : None.
- **SSL** et **Let's Encrypt SSL** : cochés.
- **PHP** : Disabled ; CGI et SSI : décochés.
- Onglet **Redirect** : cocher **Rewrite HTTP to HTTPS**.
- Onglet **Options** > **Apache Directives** : coller tout le contenu de
  - `deploiement/apache-plateforme.conf` pour `ci.ludofric.com` ;
  - `deploiement/apache-jeu.conf` pour `jeu-ci.ludofric.com`.

Enregistre, puis attends environ une minute qu'ISPConfig applique la configuration et obtienne le certificat. Si Let's Encrypt échoue, vérifie le DNS (étape 1) puis décoche et recoche la case.

Pour **ludofric.com** (et `www`) : crée un site avec SSL et Let's Encrypt. Dans l'onglet **Redirect**, choisis le type `R=301` et la cible `https://ci.ludofric.com/`.

## 10. Tâches planifiées

```bash
crontab -u ludofric /srv/ludofric/ci/ludo_app/deploiement/crontab.txt
chmod +x /srv/ludofric/ci/ludo_app/deploiement/*.sh
```

Les tâches sont les suivantes :
- vérification des parties toutes les 5 minutes ;
- rappels et défi du jour toutes les 5 minutes ;
- vérification des dépôts Jèko toutes les 10 minutes ;
- sauvegarde chaque nuit à 3 h.

## 11. Personnaliser la plateforme

Connecte-toi sur `https://ci.ludofric.com/accounts/login/` avec le compte de l'étape 6, puis va dans **Gestion > Configuration**.

- **Identité et contact** : nom, slogan, email, téléphone, adresse. Renseigne aussi la société et les textes légaux.
- **Identité visuelle** :
  - le logo avec le nom (PNG transparent) ;
  - l'icône carrée de 512 × 512 px ou plus : favicon, application installée et notifications ;
  - l'image d'accueil ;
  - les trois couleurs : elles s'appliquent aussi à l'écran de jeu ;
  - le nom de l'ordinateur.
- **Mode** : garde l'argent réel **désactivé** (mode jetons) tant que l'agrément n'est pas obtenu.

## 12. Vérifications avant d'ouvrir au public

- [ ] `https://ci.ludofric.com` affiche le cadenas, et `http://` redirige vers `https://`.
- [ ] Connexion par code :
  - tant que les SMS ou WhatsApp ne sont pas branchés (`SMS_PROVIDER=console`), le code n'apparaît que dans les journaux : `journalctl -u ludofric-ci-web | grep -i code` ;
  - pour l'équipe, utilise les numéros de test `OTP_NUMEROS_TEST` ;
  - **branche WhatsApp ou Orange avant d'ouvrir au public.**
- [ ] Une partie contre l'ordinateur jusqu'au bout. Le résultat et les jetons doivent apparaître dans le portefeuille.
- [ ] Une partie à deux, sur deux téléphones, avec le lien de partage.
- [ ] Le défi du jour s'ouvre, et le classement se met à jour.
- [ ] Sur Android, « Ajouter à l'écran d'accueil » affiche ton icône. Les notifications arrivent après avoir accepté.
- [ ] Une sauvegarde manuelle fonctionne : `/srv/ludofric/ci/ludo_app/deploiement/sauvegarde.sh ci`.

## 13. Mettre à jour

Après avoir poussé une nouvelle version sur GitHub :

```bash
/srv/ludofric/ci/ludo_app/deploiement/mettre-a-jour.sh ci
```

Le script commence par une sauvegarde. Il met ensuite à jour la plateforme (migrations et fichiers statiques), puis recompile l'écran de jeu. Il redémarre enfin les deux services. Les parties en cours sont enregistrées sur disque et reprennent au redémarrage.

## 14. Sauvegardes et surveillance

- Les sauvegardes sont faites chaque nuit dans `/srv/ludofric/ci/sauvegardes` et gardées 14 jours. **Copie-les aussi hors du serveur**, avec la fonction de sauvegarde d'ISPConfig ou `rsync` vers un autre stockage.
- Crée une alerte gratuite (UptimeRobot ou équivalent) sur `https://ci.ludofric.com/` et `https://jeu-ci.ludofric.com/health`.
- Journaux :

```bash
journalctl -u ludofric-ci-web -f
journalctl -u ludofric-ci-jeu -f
tail -f /srv/ludofric/ci/logs/cron.log
```

- Au bout d'une semaine sans problème de certificat, passe `SECURE_HSTS_SECONDS=31536000` dans `.env`, puis lance `systemctl restart ludofric-ci-web`.

## 15. Dépannage

| Symptôme | Cause probable | Solution |
|---|---|---|
| Erreur 502 / 503 | service arrêté | `systemctl status ludofric-ci-web` (ou `-jeu`), puis `journalctl -u … -n 50` |
| La partie reste sur « connexion… » | WebSocket non transmis | `a2enmod proxy_wstunnel rewrite`, directives du site `jeu-ci` collées en entier |
| Erreur 403 au formulaire | adresse absente de `CSRF_TRUSTED_ORIGINS` | `CSRF_TRUSTED_ORIGINS=https://ci.ludofric.com` puis redémarrer |
| Page sans mise en forme | fichiers statiques absents ou illisibles | `collectstatic`, `chmod 755 /srv/ludofric /srv/ludofric/ci` |
| Résultat de partie non crédité | secret différent ou mauvaise adresse | même `GAME_SHARED_SECRET` des deux côtés, `PLATFORM_EVENT_URL` en https. Les résultats non transmis restent dans `DATA_DIR` et repartent seuls |
| Let's Encrypt échoue | DNS pas encore propagé | `dig +short`, puis décocher et recocher Let's Encrypt |

## 16. Plus tard : la RDC

Même procédure, avec les différences suivantes :
- le dossier `/srv/ludofric/cd` ;
- `PAYS=CD` dans `.env` ;
- une base séparée ;
- les ports 8002 (plateforme) et 8082 (jeu) ;
- les sites `cd.ludofric.com` et `jeu-cd.ludofric.com` ;
- les fichiers `.service` et `crontab` copiés en remplaçant `ci` par `cd` et les ports.

Le site `ludofric.com` pourra alors proposer le choix du pays.
