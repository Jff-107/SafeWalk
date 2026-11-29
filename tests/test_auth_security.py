"""Comprueba la migración de cuentas y el acceso sin tocar la base real."""
import json
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from werkzeug.security import generate_password_hash

import app as web
from src import auth


class AuthSecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.patches = [
            patch.object(auth, 'DB_PATH', root / 'test.db'),
            patch.object(auth, 'AUTH_PATH', root / 'admin.json'),
            patch.dict(web.app.config, LOGIN_REQUIRED=True),
        ]
        for item in self.patches:
            item.start()
        self.client = web.app.test_client()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_migration_preserves_hash_and_removes_old_file(self):
        old_hash = generate_password_hash('clave-de-prueba-123')
        auth.AUTH_PATH.write_text(json.dumps({'username': 'jaref', 'password_hash': old_hash}), encoding='utf-8')
        auth.initialize()
        auth.initialize()
        self.assertFalse(auth.AUTH_PATH.exists())
        self.assertEqual(auth.account()['password_hash'], old_hash)
        self.assertTrue(auth.verify('jaref', 'clave-de-prueba-123'))
        with closing(sqlite3.connect(auth.DB_PATH)) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM usuarios').fetchone()[0], 1)

    def test_login_logout_history_and_csrf(self):
        auth.setup('admin', 'clave-de-prueba-123')
        self.assertEqual(self.client.get('/').status_code, 302)
        self.assertEqual(self.client.get('/api/dashboard').status_code, 401)
        self.assertIn(b'error', self.client.post('/login', data={
            'username': 'admin', 'password': 'incorrecta'
        }, follow_redirects=True).data.lower())
        self.assertEqual(self.client.post('/login', data={
            'username': 'admin', 'password': 'clave-de-prueba-123'
        }).status_code, 302)
        with self.client.session_transaction() as session:
            token = session['csrf_token']
        page = self.client.get('/')
        self.assertEqual(page.status_code, 200)
        self.assertIn('no-store', page.headers['Cache-Control'])
        self.assertIn(b'security.js', page.data)
        self.assertEqual(self.client.post('/api/accident-simulation', json={'enabled': True}).status_code, 403)
        old_cookie = self.client.get_cookie('session').value
        self.assertEqual(self.client.post('/logout').status_code, 403)
        self.assertEqual(self.client.post('/logout', data={'csrf_token': token}).status_code, 302)
        self.assertEqual(self.client.get('/').status_code, 302)
        self.assertEqual(self.client.get('/api/dashboard').status_code, 401)
        replay = web.app.test_client()
        replay.set_cookie('session', old_cookie)
        self.assertEqual(replay.get('/').status_code, 302)

    def test_password_reset_invalidates_previous_session(self):
        auth.setup('admin', 'clave-de-prueba-123')
        self.client.post('/login', data={'username': 'admin', 'password': 'clave-de-prueba-123'})
        self.assertEqual(self.client.get('/').status_code, 200)
        auth.setup('admin', 'nueva-clave-12345', reset=True)
        self.assertEqual(self.client.get('/').status_code, 302)
        self.assertFalse(auth.verify('admin', 'clave-de-prueba-123'))
        self.assertTrue(auth.verify('admin', 'nueva-clave-12345'))

    def test_each_teammate_has_own_account_and_reset_only_rejects_theirs(self):
        auth.setup('jaref', 'clave-de-jaref-123')
        auth.setup('maria', 'clave-de-maria-123')
        self.assertNotEqual(auth.account('jaref')['id'], auth.account('maria')['id'])
        self.assertTrue(auth.verify('maria', 'clave-de-maria-123'))
        self.assertFalse(auth.verify('maria', 'clave-de-jaref-123'))
        with self.assertRaises(ValueError):
            auth.setup('maria', 'otra-clave-12345')
        with self.assertRaises(ValueError):
            auth.setup('ausente', 'otra-clave-12345', reset=True)

        jaref = web.app.test_client()
        maria = web.app.test_client()
        for client, username, password in (
            (jaref, 'jaref', 'clave-de-jaref-123'),
            (maria, 'maria', 'clave-de-maria-123'),
        ):
            self.assertEqual(client.post('/login', data={
                'username': username, 'password': password
            }).status_code, 302)
            self.assertEqual(client.get('/').status_code, 200)

        auth.setup('maria', 'nueva-clave-maria-123', reset=True)
        self.assertEqual(maria.get('/').status_code, 302)
        self.assertEqual(jaref.get('/').status_code, 200)
        self.assertFalse(auth.verify('maria', 'clave-de-maria-123'))
        self.assertTrue(auth.verify('maria', 'nueva-clave-maria-123'))


if __name__ == '__main__':
    unittest.main()
