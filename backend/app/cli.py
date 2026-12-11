"""Comandos de administración.

    python -m app.cli create-admin --email ... --name ...   (pide la contraseña)
    python -m app.cli seed-materials
"""

from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy import select

from .db import SessionLocal
from .models import MaterialType, Role, User
from .security import hash_password

# Categorías iniciales pedidas por el departamento. Sin densidad ni mínimos: se configuran después.
DEFAULT_MATERIALS = [("PLA", "PLA"), ("PLA+", "PLA+"), ("PETG", "PETG"), ("ABS", "ABS"), ("ASA", "ASA"),
                     ("TPU", "TPU")]


def create_admin(email: str, name: str) -> None:
    pw = getpass.getpass("Contraseña (mínimo 12 caracteres): ")
    if len(pw) < 12 or pw != getpass.getpass("Repetir: "):
        sys.exit("Contraseña inválida o no coincide")
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == email.lower())):
            sys.exit("Ese usuario ya existe")
        db.add(User(email=email.lower(), full_name=name, password_hash=hash_password(pw), role=Role.admin))
        db.commit()
    print("Administrador creado")


def seed_materials() -> None:
    with SessionLocal() as db:
        have = set(db.scalars(select(MaterialType.code)).all())
        for code, name in DEFAULT_MATERIALS:
            if code not in have:
                db.add(MaterialType(code=code, name=name))
        db.commit()
    print("Materiales base listos")


def main() -> None:
    p = argparse.ArgumentParser(prog="hera")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("create-admin")
    a.add_argument("--email", required=True)
    a.add_argument("--name", required=True)
    sub.add_parser("seed-materials")
    args = p.parse_args()
    if args.cmd == "create-admin":
        create_admin(args.email, args.name)
    else:
        seed_materials()


if __name__ == "__main__":
    main()
