# Nyuma Backend

Real estate marketplace API for Nyuma (DRC). Modular Django + DRF backend serving **both** a React web dashboard and a React Native mobile app from a single API.

**Two user roles:**
- **Owners** — list properties, manage transactions, view their own stats. Self-register (pending approval), then admin-approved.
- **Admins** — approve/reject/suspend owners, moderate properties, confirm/complete transactions, track commissions, view platform dashboard.

**Clients have no accounts.** They browse anonymously, contact owners via WhatsApp, and their identity is captured per-transaction (name + phone, no password). This is a marketplace, not a SaaS — clients don't need accounts.

---

## Stack

| Layer | Technology |
|---|---|
| Framework | Django 6.1 + Django REST Framework |
| Auth | SimpleJWT (access + refresh + blacklist) |
| Database | PostgreSQL 14+ |
| Docs | drf-spectacular (OpenAPI 3 + Swagger UI + ReDoc) |
| Static files | WhiteNoise (production) |
| Edge | Cloudflare (WAF + rate limiting + bot protection) |
| Testing | Django TestCase + pytest + factory_boy |

---

## Quickstart

### Prerequisites

- Python 3.10+
- PostgreSQL 14+ running on port **5433** (adjust `DB_PORT` if yours differs — the default is 5432)
- Windows PowerShell (all commands below)

### Steps

```powershell
# 1. Clone and enter the project
cd D:\Carriere\Nyuma_App\nyuma-backend

# 2. Create the virtual environment
py -m venv venv
.\venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install -r requirements.txt

# 4. Create the PostgreSQL database
psql -U postgres -h localhost -p 5433 -c "CREATE DATABASE nyuma_db;"

# 5. Copy .env.example to .env and fill in values
Copy-Item .env.example .env
# Edit .env — set SECRET_KEY (generate with the command below) and DB_PASSWORD

# Generate a fresh SECRET_KEY:
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"

# 6. Apply migrations
python manage.py migrate

# 7. Seed demo data (8 categories, 10 amenities, 24 properties, 5 transactions)
python manage.py seed_demo

# 8. Create a superuser (or use the seeded admin@nyuma.cd / Passw0rd!23)
python manage.py createsuperuser

# 9. Run the dev server
python manage.py runserver