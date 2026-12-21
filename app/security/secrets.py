"""Secrets come only from environment variables (or a secret manager that sets them)."""
import os


class MissingCredential(RuntimeError):
    pass


def require(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise MissingCredential(f"{name} is not set. Add it to .env or your secret manager.")
    return value


def available(name: str) -> bool:
    return bool(os.getenv(name, "").strip())
