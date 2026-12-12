# CIVICSHIELD

CIVICSHIELD is a local, full-stack police complaint management prototype built with Flask, SQLite, SQLAlchemy, Bootstrap, local AI rules, and an Ethereum-compatible smart contract. The tagline is **Secure Records. Transparent Justice.**

> **Prototype disclaimer:** CIVICSHIELD is not an officially integrated police system, FIR channel, government service, or emergency-response service. It is for academic and hackathon demonstration only.

## Features

- Citizen, police officer and administrator roles
- Complaint submission, tracking, timeline, evidence and feedback
- Local AI category, summary, duplicate and priority assistance
- Local complaint assistant with transparent fallback responses
- Secure uploads with restricted download access and SHA-256 integrity checks
- Ganache/Web3.py complaint, evidence and audit blockchain integration
- Solidity verification contract with authorized writes and overwrite protection
- Public QR-safe verification page
- PDF acknowledgements
- Notifications, station data, escalations and Chart.js analytics
- CSRF protection, password hashing and role-based access checks

## Folder structure

```text
app.py
config.py
models.py
routes/
services/
database/
templates/
static/
uploads/evidence/
blockchain/contracts/
blockchain/scripts/
tests/
```

## Windows setup

Open PowerShell in the project folder.

```powershell
py -3.14 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
copy .env.example .env
```

Initialize the database and create a secure administrator:

```powershell
python -c "from app import create_app; create_app()"
python -m database.create_admin
```

For local development only, create three isolated demo accounts with randomly generated passwords:

```powershell
$env:CIVICSHIELD_ENABLE_DEMO_SEEDING="true"
python -m database.seed_demo_accounts
Remove-Item Env:CIVICSHIELD_ENABLE_DEMO_SEEDING
```

Save the credentials printed by the command. Rerunning the script preserves the reserved `.test` demo accounts and resets their development passwords. Public registration creates citizen accounts only; police and administrator accounts are created through the administrator or this explicit local seeding command.

When demo seeding is enabled, these development-only passwords are assigned idempotently:

| Role | Email | Password |
|---|---|---|
| Citizen | `citizen.demo@civicshield.test` | `Citizen@12345` |
| Police | `police.demo@civicshield.test` | `Police@12345` |
| Admin | `admin.demo@civicshield.test` | `Admin@12345` |

These credentials are for local demonstration only. Never use them in production.

Run the app:

```powershell
$env:FLASK_APP="app.py"
$env:FLASK_DEBUG="true"
python app.py
```

Open `http://127.0.0.1:5000`.

## Test instructions

```powershell
pytest -q
```

## Blockchain setup

1. Install Node.js.
2. Install dependencies:

```powershell
npm install
npm run compile
```

3. Start Ganache GUI or CLI on `127.0.0.1:7545`.
4. Deploy:

```powershell
python blockchain\scripts\deploy.py
```

5. Add the printed contract address to `.env`:

```text
BLOCKCHAIN_CONTRACT_ADDRESS=0x...
BLOCKCHAIN_ACCOUNT=0x...
GANACHE_URL=http://127.0.0.1:7545
```

Restart Flask. Blockchain pages and complaint/evidence submissions will report actual Ganache transaction results. If Ganache or configuration is unavailable, the database operation succeeds and records an explicit blockchain failure rather than fabricating success.

## Demo workflow

1. Create/register a citizen account.
2. Submit a complaint.
3. Review the local AI category and priority suggestions.
4. Upload evidence.
5. Open the blockchain verification page.
6. Create an administrator account using `database/create_admin.py`.
7. Sign in as administrator and assign the complaint to an officer.
8. Sign in as the officer and update investigation status.
9. Citizen receives an in-app notification and views the timeline.
10. Administrator opens analytics and escalation management.

## Environment and security

Never commit `.env`, private keys or passwords. Set a strong `SECRET_KEY`, use a proper secret outside demonstration mode, and keep `SESSION_COOKIE_SECURE=true` behind HTTPS. All evidence remains outside the blockchain; only hashes and minimum audit metadata are anchored.
