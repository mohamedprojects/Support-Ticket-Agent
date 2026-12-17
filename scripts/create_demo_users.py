"""Create two demo customers and one staff user. Safe to run again.

    python -m scripts.create_demo_users
"""

import httpx
import psycopg

from worker.config import get_settings

DEMO_USERS = {
    "customer1@example.com": "customer",
    "customer2@example.com": "customer",
    "staff@example.com": "staff",
}


def create_users(url: str, secret_key: str, password: str) -> None:
    with httpx.Client(base_url=url, headers={"apikey": secret_key}, timeout=30) as client:
        for email in DEMO_USERS:
            response = client.post(
                "/auth/v1/admin/users",
                json={"email": email, "password": password, "email_confirm": True},
            )
            if response.is_success:
                print(f"{email}: created")
            elif response.json().get("error_code") == "email_exists":
                print(f"{email}: already exists, password not changed")
            else:
                raise SystemExit(f"{email}: error {response.status_code}: {response.text}")


def set_roles(database_url: str) -> None:
    """Roles can only be changed here, through the database: never by the user."""
    with psycopg.connect(database_url) as conn:
        for email, role in DEMO_USERS.items():
            updated = conn.execute(
                "UPDATE public.profile SET role = %s"
                " WHERE id = (SELECT id FROM auth.users WHERE email = %s)",
                (role, email),
            ).rowcount
            if updated != 1:
                raise SystemExit(
                    f"{email}: no profile found. Are SUPABASE_URL and DATABASE_URL the same project?"
                )
            print(f"{email}: {role}")


def main() -> None:
    settings = get_settings()
    if not settings.supabase_secret_key or not settings.demo_password:
        raise SystemExit("Fill in SUPABASE_SECRET_KEY and DEMO_PASSWORD in .env first.")
    create_users(settings.supabase_url, settings.supabase_secret_key, settings.demo_password)
    set_roles(settings.database_url)


if __name__ == "__main__":
    main()
