"""Credenciales locales de SafeWalk; nunca se guarda la contraseña en texto."""
import argparse
from getpass import getpass
import json
import os
from pathlib import Path
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib

from werkzeug.security import check_password_hash, generate_password_hash

ROOT = Path(__file__).resolve().parents[1]
AUTH_PATH = ROOT / 'outputs' / 'admin.json'
SECRET_PATH = ROOT / 'outputs' / 'session.key'
DB_PATH = ROOT / 'outputs' / 'safewalk.db'


def initialize():
    """Crea la tabla de cuentas y migra una cuenta JSON existente una sola vez."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB_PATH, timeout=10)) as conn, conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS sesiones_usuario (
            token_hash TEXT PRIMARY KEY,
            usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
            expires_at TEXT NOT NULL
        )''')
        if AUTH_PATH.exists():
            saved = json.loads(AUTH_PATH.read_text(encoding='utf-8'))
            if not saved.get('username') or not saved.get('password_hash'):
                raise ValueError('La cuenta anterior no tiene datos válidos.')
            if not conn.execute('SELECT 1 FROM usuarios WHERE username=?',
                                (saved['username'],)).fetchone():
                conn.execute('INSERT INTO usuarios (username, password_hash) VALUES (?, ?)',
                             (saved['username'], saved['password_hash']))
    # Solo retirar el archivo después de confirmar que la cuenta ya está en SQLite.
    if AUTH_PATH.exists():
        saved = json.loads(AUTH_PATH.read_text(encoding='utf-8'))
        current = account(saved.get('username'))
        if current and (current['username'], current['password_hash']) == (
                saved.get('username'), saved.get('password_hash')):
            AUTH_PATH.unlink()


def secret_key():
    """Mantiene las sesiones válidas después de reiniciar Flask."""
    if os.environ.get('SAFEWALK_SECRET_KEY'):
        return os.environ['SAFEWALK_SECRET_KEY']
    SECRET_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        with SECRET_PATH.open('x', encoding='utf-8') as file:
            file.write(secrets.token_urlsafe(48))
    except FileExistsError:
        pass
    return SECRET_PATH.read_text(encoding='utf-8').strip()


def account(username=None, *, user_id=None):
    """Busca una cuenta por usuario o ID; sin filtro comprueba si hay alguna."""
    with closing(sqlite3.connect(DB_PATH, timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        if user_id is not None:
            row = conn.execute('SELECT id, username, password_hash FROM usuarios WHERE id=?',
                               (user_id,)).fetchone()
        elif username is not None:
            row = conn.execute('SELECT id, username, password_hash FROM usuarios WHERE username=?',
                               (username,)).fetchone()
        else:
            row = conn.execute('SELECT id, username, password_hash FROM usuarios LIMIT 1').fetchone()
        return dict(row) if row else None


def verify(username, password):
    saved = account(username)
    return bool(saved and check_password_hash(saved['password_hash'], password))


def create_session(user_id):
    """Guarda un identificador aleatorio revocable; la cookie solo lleva el token."""
    token = secrets.token_urlsafe(32)
    expiration = (datetime.now(timezone.utc) + timedelta(hours=8)).isoformat()
    with closing(sqlite3.connect(DB_PATH, timeout=10)) as conn, conn:
        conn.execute('DELETE FROM sesiones_usuario WHERE expires_at <= ?',
                     (datetime.now(timezone.utc).isoformat(),))
        conn.execute('INSERT INTO sesiones_usuario (token_hash, usuario_id, expires_at) VALUES (?, ?, ?)',
                     (hashlib.sha256(token.encode()).hexdigest(), user_id, expiration))
    return token


def session_valid(user_id, token):
    if not token:
        return False
    with closing(sqlite3.connect(DB_PATH, timeout=10)) as conn:
        return conn.execute('''SELECT 1 FROM sesiones_usuario
            WHERE token_hash=? AND usuario_id=? AND expires_at>?''',
            (hashlib.sha256(token.encode()).hexdigest(), user_id,
             datetime.now(timezone.utc).isoformat())).fetchone() is not None


def revoke_session(token):
    if token:
        with closing(sqlite3.connect(DB_PATH, timeout=10)) as conn, conn:
            conn.execute('DELETE FROM sesiones_usuario WHERE token_hash=?',
                         (hashlib.sha256(token.encode()).hexdigest(),))


def setup(username, password, reset=False):
    """Crea una cuenta o cambia solo su contraseña desde la terminal local."""
    initialize()
    username = username.strip()
    if not username or len(username) > 64 or len(password) < 12:
        raise ValueError('Escribe un usuario y una contraseña de al menos 12 caracteres.')
    with closing(sqlite3.connect(DB_PATH, timeout=10)) as conn, conn:
        existing = conn.execute('SELECT id FROM usuarios WHERE username=?', (username,)).fetchone()
        if reset:
            if not existing:
                raise ValueError('Ese usuario no existe. Usa "setup" para crear su cuenta.')
            conn.execute('UPDATE usuarios SET password_hash=? WHERE id=?',
                         (generate_password_hash(password), existing[0]))
            conn.execute('DELETE FROM sesiones_usuario WHERE usuario_id=?', (existing[0],))
            return
        if existing:
            raise ValueError('Ese nombre de usuario ya existe. Elige otro.')
        conn.execute('INSERT INTO usuarios (username, password_hash) VALUES (?, ?)',
                     (username, generate_password_hash(password)))


def main():
    parser = argparse.ArgumentParser(description='Crear o cambiar una cuenta del panel SafeWalk')
    parser.add_argument('action', choices=['setup', 'reset'])
    args = parser.parse_args()
    username = input('Nombre de usuario: ').strip()
    password = getpass('Contraseña (mínimo 12 caracteres): ')
    confirmation = getpass('Repite la contraseña: ')
    if password != confirmation:
        parser.error('Las contraseñas no coinciden.')
    try:
        setup(username, password, reset=args.action == 'reset')
    except ValueError as error:
        parser.error(str(error))
    print(f'Usuario {username} preparado. Abre /login en SafeWalk.')


if __name__ == '__main__':
    main()
