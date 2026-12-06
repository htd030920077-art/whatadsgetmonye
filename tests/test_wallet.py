import concurrent.futures
import http.cookiejar
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

spec = importlib.util.spec_from_file_location('app', Path(__file__).resolve().parents[1] / 'server.py')
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class WalletTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        app.DB = str(Path(cls.temp.name) / 'test.sqlite3')
        app.initialize()
        cls.server = app.ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'
        app.ORIGIN = cls.base
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.temp.cleanup()

    def setUp(self):
        with app.database(write=True) as conn:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='attempts'").fetchone():
                conn.execute('DELETE FROM attempts')
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.email = app.secrets.token_hex(6) + '@example.com'
        self.assertEqual(self.request('/api/register', {'email': self.email, 'name': 'Tester', 'password': 'long-test-password'})[0], 200)

    def request(self, path, data=None, opener=None, origin=None):
        request = urllib.request.Request(self.base + path, data=None if data is None else json.dumps(data).encode(), headers={'Origin': origin or self.base, 'Content-Type': 'application/json'})
        try:
            response = (opener or self.opener).open(request)
            return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def credit(self):
        for offer in app.OFFERS:
            self.assertEqual(self.request('/api/demo/claim', {'offerId': offer['id']})[0], 200)

    def withdrawal(self, key='unique-request-0001', amount='5', method='vnd', destination='Bank / 0123456789 / TEST USER'):
        return dict(requestKey=key, amount=amount, method=method, destination=destination)

    def test_concurrent_claims_credit_once(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(lambda _: self.request('/api/demo/claim', {'offerId': 'game'}), range(12)))
        profile = self.request('/api/me')[1]
        self.assertEqual(profile['balance'], 500)
        self.assertEqual(len(profile['ledger']), 1)

    def test_withdraw_retry_and_insufficient_balance(self):
        self.credit()
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.request('/api/withdraw', self.withdrawal()), range(4)))
        self.assertTrue(all(code == 200 for code, _ in results))
        self.assertEqual(len({result['id'] for _, result in results}), 1)
        profile = self.request('/api/me')[1]
        self.assertEqual(profile['balance'], 100)
        self.assertEqual(len(profile['withdrawals']), 1)
        self.assertEqual(self.request('/api/withdraw', self.withdrawal(amount='5.50'))[0], 409)
        self.assertEqual(self.request('/api/withdraw', self.withdrawal(key='unique-request-0002'))[0], 400)

    def test_admin_refund_once(self):
        self.credit()
        wid = self.request('/api/withdraw', self.withdrawal())[1]['id']
        body = {'id': wid, 'action': 'rejected'}
        self.assertEqual(self.request('/api/admin/resolve', body)[0], 403)
        with app.database(write=True) as conn:
            conn.execute('UPDATE users SET admin=1 WHERE email=?', (self.email,))
        self.assertEqual(self.request('/api/admin/resolve', body)[0], 200)
        self.assertEqual(self.request('/api/admin/resolve', body)[0], 409)
        self.assertEqual(self.request('/api/me')[1]['balance'], 600)

    def test_competing_withdrawals_cannot_overdraw(self):
        self.credit()
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda index: self.request('/api/withdraw', self.withdrawal(key=f'concurrent-request-{index:04}')), range(4)))
        self.assertEqual(sum(code == 200 for code, _ in results), 1)
        self.assertEqual(self.request('/api/me')[1]['balance'], 100)

    def test_admin_paid_requires_reference_and_cannot_refund(self):
        self.credit()
        wid = self.request('/api/withdraw', self.withdrawal())[1]['id']
        with app.database(write=True) as conn:
            conn.execute('UPDATE users SET admin=1 WHERE email=?', (self.email,))
        self.assertEqual(self.request('/api/admin/resolve', {'id': wid, 'action': 'paid'})[0], 400)
        self.assertEqual(self.request('/api/admin/resolve', {'id': wid, 'action': 'paid', 'reference': 'demo-0001'})[0], 200)
        self.assertEqual(self.request('/api/admin/resolve', {'id': wid, 'action': 'rejected'})[0], 409)
        self.assertEqual(self.request('/api/me')[1]['balance'], 100)

    def test_invalid_amounts_and_usdt(self):
        self.credit()
        for amount in ['NaN', 'Infinity', '-1', '4.99', '5.001']:
            self.assertEqual(self.request('/api/withdraw', self.withdrawal(amount=amount))[0], 400)
        self.assertEqual(self.request('/api/withdraw', self.withdrawal(method='usdt', destination='bad-wallet'))[0], 400)
        self.assertEqual(self.request('/api/withdraw', self.withdrawal(method='usdt', destination='0x' + 'a' * 40))[0], 200)

    def test_origin_and_permissions(self):
        self.assertEqual(self.request('/api/demo/claim', {'offerId': 'game'}, origin='https://other.example')[0], 403)
        self.assertEqual(self.request('/api/me', opener=urllib.request.build_opener())[0], 401)
        self.assertEqual(self.request('/api/admin/withdrawals')[0], 404)

    def test_live_mode_rejects_demo_database(self):
        try:
            app.MODE = 'live'
            with self.assertRaises(ValueError):
                app.initialize()
            self.assertEqual(self.request('/api/demo/claim', {'offerId': 'game'})[0], 403)
        finally:
            app.MODE = 'demo'

    def test_login_logout_and_throttle(self):
        self.request('/api/logout', {})
        for _ in range(30):
            self.request('/api/login', {'email': self.email, 'password': 'wrong-password'})
        self.assertEqual(self.request('/api/login', {'email': self.email, 'password': 'long-test-password'})[0], 429)
        with app.database(write=True) as conn:
            conn.execute('DELETE FROM attempts')
        self.assertTrue(self.request('/api/login', {'email': self.email, 'password': 'long-test-password'})[1]['ok'])
        self.request('/api/logout', {})
        self.assertEqual(self.request('/api/me')[0], 401)
