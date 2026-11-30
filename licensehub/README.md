# LicenseHub

Panel web Flask pour créer et gérer des licences de logiciel.

## Inclus
- Dashboard administrateur avec statistiques.
- Création de 1 à 100 clés par lot.
- Formules Lifetime, 30 jours, 14 jours, 7 jours et 1 jour.
- Statuts inutilisée / active / révoquée.
- Activation sur un seul appareil (première activation).
- API d'activation et de validation pour le logiciel client.
- Envoi email SMTP facultatif lors de la création d'une seule licence avec adresse email.

## Installation locale (Windows)

1. Installe Python 3.10 ou plus récent.
2. Ouvre un terminal dans ce dossier.
3. Crée un environnement virtuel :
   ```powershell
   py -m venv .venv
   .venv\Scripts\activate
   ```
4. Installe les dépendances :
   ```powershell
   pip install -r requirements.txt
   ```
5. Définis les variables d'environnement dans PowerShell (choisis tes propres valeurs) :
   ```powershell
   $env:FLASK_SECRET_KEY = [Convert]::ToBase64String((1..48 | ForEach-Object { Get-Random -Maximum 256 }))
   $env:ADMIN_USERNAME = "ton_identifiant"
   $env:ADMIN_PASSWORD = "un_mot_de_passe_unique_de_12_caracteres_minimum"
   ```
6. Initialise la base et crée le compte admin :
   ```powershell
   python -c "from app import init_db; init_db()"
   python init_admin.py
   ```
7. Lance le site :
   ```powershell
   python app.py
   ```
8. Ouvre http://127.0.0.1:5000/login

## API à intégrer dans le .exe

Activation (à faire une fois, après saisie de la clé) :
```http
POST /api/activate
Content-Type: application/json

{"key":"ABCD-EFGH-1234-WXYZ","device_id":"identifiant-stable-de-cet-appareil"}
```

Validation (au lancement du logiciel et périodiquement) :
```http
POST /api/validate
Content-Type: application/json

{"key":"ABCD-EFGH-1234-WXYZ","device_id":"identifiant-stable-de-cet-appareil"}
```

Réponse positive :
```json
{"ok":true,"plan":"Lifetime","expires_at":null}
```

## Email
L'envoi email est facultatif. Configure SMTP_HOST, SMTP_PORT, SMTP_USER,
SMTP_PASSWORD et SMTP_FROM dans l'environnement du serveur. Pour un fournisseur
comme Gmail, utilise un mot de passe d'application si ton compte le permet,
pas ton mot de passe principal.

## Mise en ligne
Pour un vrai site public, déploie sur un hébergeur Python avec HTTPS, configure
les variables d'environnement sur l'hébergeur et utilise un serveur WSGI
(comme Waitress ou Gunicorn selon l'hébergement). Ne publie jamais les secrets.
SQLite convient au prototype et à un faible volume ; PostgreSQL est préférable
pour une boutique en production.

## Important
Ce projet est un socle fonctionnel, pas une protection anti-piratage absolue.
Le client `.exe` doit appeler l'API HTTPS et ne doit pas contenir de secret
administrateur. Pour une intégration réelle, il faut adapter le code client
à la technologie utilisée pour compiler ton `.exe`.
