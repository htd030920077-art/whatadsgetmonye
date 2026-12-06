"""Bin Rewards — Python 3.12+, SQLite, same-origin JSON API."""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
DB = os.environ.get('DATABASE_PATH', str(ROOT / 'data' / 'rewards.sqlite3'))
MODE = os.environ.get('APP_MODE', 'demo')
ORIGIN = os.environ.get('APP_ORIGIN', 'http://localhost:8000').rstrip('/')
RATE = int(os.environ.get('VND_PER_USD', '25000'))
OFFERS = [
    {'id': 'explore', 'name': 'Khám phá Bin Rewards', 'description': 'Thử luồng nhận thưởng và xem giao dịch trong ví.', 'cents': 25, 'category': 'Khám phá', 'minutes': '1 phút', 'icon': '✦'},
    {'id': 'survey', 'name': 'Khảo sát trải nghiệm', 'description': 'Chạy thử một nhiệm vụ khảo sát có thưởng.', 'cents': 75, 'category': 'Khảo sát', 'minutes': '3 phút', 'icon': '▤'},
    {'id': 'game', 'name': 'Hành trình đầu tiên', 'description': 'Mô phỏng phần thưởng khi đạt một mốc trong game.', 'cents': 500, 'category': 'Trò chơi', 'minutes': '5 phút', 'icon': '◈'},
]


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 300000).hex()
    return salt + ':' + digest


def password_matches(password, encoded):
    return hmac.compare_digest(password_hash(password, encoded.split(':')[0]), encoded)


@contextmanager
def database(write=False):
    conn = sqlite3.connect(DB, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    try:
        if write:
            conn.execute('BEGIN IMMEDIATE')
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize():
    if MODE not in ('demo', 'live') or RATE <= 0:
        raise ValueError('Invalid APP_MODE or VND_PER_USD')
    Path(DB).parent.mkdir(parents=True, exist_ok=True)
    with database() as conn:
        conn.execute('PRAGMA journal_mode=WAL')
        conn.executescript('''
        CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS users(
            id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
            password TEXT NOT NULL, admin INTEGER NOT NULL DEFAULT 0,
            balance INTEGER NOT NULL DEFAULT 0 CHECK(balance>=0));
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS claims(user_id TEXT NOT NULL REFERENCES users(id), offer_id TEXT NOT NULL, PRIMARY KEY(user_id,offer_id));
        CREATE TABLE IF NOT EXISTS ledger(id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), title TEXT NOT NULL, cents INTEGER NOT NULL, created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS withdrawals(
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), cents INTEGER NOT NULL,
            method TEXT NOT NULL, destination TEXT NOT NULL, receive TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', reference TEXT NOT NULL DEFAULT '',
            request_key TEXT NOT NULL, created INTEGER NOT NULL, UNIQUE(user_id,request_key));
        ''')
        previous = conn.execute("SELECT value FROM metadata WHERE key='mode'").fetchone()
        if previous and previous['value'] != MODE:
            raise ValueError('Use a separate DATABASE_PATH when switching APP_MODE. Demo balances cannot become live balances.')
        conn.execute("INSERT OR IGNORE INTO metadata VALUES('mode',?)", (MODE,))
        email = os.environ.get('ADMIN_EMAIL', '').strip().lower()
        password = os.environ.get('ADMIN_PASSWORD', '')
        if email and password:
            if len(password) < 12:
                raise ValueError('ADMIN_PASSWORD must have at least 12 characters')
            existing = conn.execute('SELECT id FROM users WHERE email=?', (email,)).fetchone()
            if existing:
                conn.execute('UPDATE users SET admin=1,password=? WHERE email=?', (password_hash(password), email))
            else:
                conn.execute('INSERT INTO users(id,email,name,password,admin) VALUES(?,?,?,?,1)', (secrets.token_hex(16), email, 'Quản trị viên', password_hash(password)))


class APIError(Exception):
    def __init__(self, message, status=400):
        self.message, self.status = message, status


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / 'public'), **kwargs)

    def end_headers(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def log_message(self, fmt, *args):
        # Keep credentials and request bodies out of logs.
        super().log_message(fmt, *args)

    def respond(self, data, status=200, cookie=None):
        content = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(content)))
        if cookie:
            self.send_header('Set-Cookie', cookie)
        self.end_headers()
        self.wfile.write(content)

    def session_token(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get('Cookie', ''))
        except Exception:
            return ''
        raw = cookie['session'].value if 'session' in cookie else ''
        return hashlib.sha256(raw.encode()).hexdigest()

    def user(self, conn):
        row = conn.execute('SELECT u.* FROM users u JOIN sessions s ON s.user_id=u.id WHERE s.token=? AND s.expires>?', (self.session_token(), int(time.time()))).fetchone()
        if not row:
            raise APIError('Bạn cần đăng nhập để tiếp tục.', 401)
        return row

    def do_GET(self):
        path = urlparse(self.path).path
        if not path.startswith('/api/'):
            return super().do_GET()
        try:
            with database() as conn:
                if path == '/api/config':
                    return self.respond({'mode': MODE, 'rate': RATE, 'minimumCents': 500, 'offers': OFFERS if MODE == 'demo' else []})
                user = self.user(conn)
                if path == '/api/me':
                    profile = {key: user[key] for key in ('id', 'email', 'name', 'admin', 'balance')}
                    profile['claims'] = [r[0] for r in conn.execute('SELECT offer_id FROM claims WHERE user_id=?', (user['id'],))]
                    profile['ledger'] = [dict(r) for r in conn.execute('SELECT * FROM ledger WHERE user_id=? ORDER BY created DESC,rowid DESC LIMIT 50', (user['id'],))]
                    profile['withdrawals'] = [dict(r) for r in conn.execute('SELECT * FROM withdrawals WHERE user_id=? ORDER BY created DESC,rowid DESC LIMIT 50', (user['id'],))]
                    return self.respond(profile)
                if path == '/api/admin/withdrawals' and user['admin']:
                    return self.respond([dict(r) for r in conn.execute('SELECT w.*,u.email FROM withdrawals w JOIN users u ON u.id=w.user_id ORDER BY w.created DESC LIMIT 100')])
                raise APIError('Không tìm thấy nội dung.', 404)
        except APIError as error:
            self.respond({'error': error.message}, error.status)

    def do_POST(self):
        try:
            if self.headers.get('Origin', '') != ORIGIN:
                raise APIError('Nguồn yêu cầu không hợp lệ.', 403)
            if self.headers.get_content_type() != 'application/json':
                raise APIError('Yêu cầu phải có định dạng JSON.', 415)
            length = int(self.headers.get('Content-Length', '0'))
            if length < 2 or length > 16384:
                raise APIError('Kích thước yêu cầu không hợp lệ.')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise APIError('Dữ liệu không hợp lệ.')
            with database(write=True) as conn:
                result, cookie = self.mutate(conn, urlparse(self.path).path, data)
            self.respond(result, cookie=cookie)
        except APIError as error:
            self.respond({'error': error.message}, error.status)
        except (ValueError, TypeError, InvalidOperation, UnicodeDecodeError):
            self.respond({'error': 'Dữ liệu không hợp lệ.'}, 400)
        except sqlite3.Error:
            self.respond({'error': 'Máy chủ đang bận. Vui lòng thử lại.'}, 503)

    def mutate(self, conn, path, data):
        now = int(time.time())
        if path in ('/api/register', '/api/login'):
            email = str(data.get('email', '')).strip().lower()
            password = str(data.get('password', ''))
            if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email) or len(email) > 254 or not 10 <= len(password) <= 256:
                raise APIError('Nhập email hợp lệ và mật khẩu từ 10 đến 256 ký tự.')
            # Persistent per-IP window, serialized with account writes.
            conn.execute('CREATE TABLE IF NOT EXISTS attempts(ip TEXT PRIMARY KEY, started INTEGER, count INTEGER)')
            ip = self.client_address[0]
            attempt = conn.execute('SELECT * FROM attempts WHERE ip=?', (ip,)).fetchone()
            if attempt and now - attempt['started'] < 600 and attempt['count'] >= 30:
                raise APIError('Bạn thử quá nhiều lần. Vui lòng chờ 10 phút.', 429)
            if not attempt or now - attempt['started'] >= 600:
                conn.execute('INSERT OR REPLACE INTO attempts VALUES(?,?,1)', (ip, now))
            else:
                conn.execute('UPDATE attempts SET count=count+1 WHERE ip=?', (ip,))
            user = conn.execute('SELECT * FROM users WHERE email=?', (email,)).fetchone()
            if path == '/api/register':
                if user:
                    # Return normally so failed attempts remain counted.
                    return {'error': 'Email này đã được đăng ký.'}, None
                name = str(data.get('name', '')).strip()[:60]
                if not name:
                    raise APIError('Nhập tên hiển thị.')
                uid = secrets.token_hex(16)
                conn.execute('INSERT INTO users(id,email,name,password) VALUES(?,?,?,?)', (uid, email, name, password_hash(password)))
            else:
                if not user or not password_matches(password, user['password']):
                    return {'error': 'Email hoặc mật khẩu chưa đúng.'}, None
                uid = user['id']
            token = secrets.token_urlsafe(32)
            conn.execute('DELETE FROM sessions WHERE expires<?', (now,))
            conn.execute('INSERT INTO sessions VALUES(?,?,?)', (hashlib.sha256(token.encode()).hexdigest(), uid, now + 604800))
            secure = '; Secure' if ORIGIN.startswith('https://') else ''
            return {'ok': True}, f'session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=604800{secure}'
        user = self.user(conn)
        if path == '/api/logout':
            conn.execute('DELETE FROM sessions WHERE token=?', (self.session_token(),))
            return {'ok': True}, 'session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0'
        if path == '/api/demo/claim':
            if MODE != 'demo':
                raise APIError('Nhiệm vụ mẫu chỉ dùng trong chế độ thử nghiệm.', 403)
            offer = next((o for o in OFFERS if o['id'] == data.get('offerId')), None)
            if not offer:
                raise APIError('Nhiệm vụ không tồn tại.')
            if conn.execute('SELECT 1 FROM claims WHERE user_id=? AND offer_id=?', (user['id'], offer['id'])).fetchone():
                return {'ok': True}, None
            conn.execute('INSERT INTO claims VALUES(?,?)', (user['id'], offer['id']))
            conn.execute('UPDATE users SET balance=balance+? WHERE id=?', (offer['cents'], user['id']))
            self.entry(conn, user['id'], 'Thưởng mẫu · ' + offer['name'], offer['cents'], now)
            return {'ok': True}, None
        if path == '/api/withdraw':
            amount = Decimal(str(data.get('amount', '')))
            if not amount.is_finite() or amount != amount.quantize(Decimal('.01')) or not Decimal('5') <= amount <= Decimal('100000'):
                raise APIError('Số tiền rút tối thiểu 5 USD, tối đa hai số thập phân.')
            cents = int(amount * 100)
            method = data.get('method')
            destination = str(data.get('destination', '')).strip()
            key = str(data.get('requestKey', ''))
            if not re.fullmatch(r'[a-zA-Z0-9-]{16,80}', key):
                raise APIError('Mã yêu cầu không hợp lệ.')
            old = conn.execute('SELECT * FROM withdrawals WHERE user_id=? AND request_key=?', (user['id'], key)).fetchone()
            if old:
                if (old['cents'], old['method'], old['destination']) != (cents, method, destination):
                    raise APIError('Mã yêu cầu đã được dùng cho một giao dịch khác.', 409)
                return {'ok': True, 'id': old['id']}, None
            if MODE != 'demo':
                raise APIError('Kênh chi trả thật đang chờ cấu hình.', 503)
            if method == 'usdt':
                if not re.fullmatch(r'0x[a-fA-F0-9]{40}', destination):
                    raise APIError('Nhập địa chỉ ví BEP20 gồm 0x và 40 ký tự hex.')
                receive = f'{amount:.2f} USDT · BEP20 · mô phỏng'
            elif method == 'vnd':
                if not 12 <= len(destination) <= 200:
                    raise APIError('Nhập ngân hàng, số tài khoản và tên chủ tài khoản.')
                receive = f'{cents * RATE // 100:,} VND · tỷ giá mẫu'
            else:
                raise APIError('Phương thức rút không hợp lệ.')
            if user['balance'] < cents:
                raise APIError('Số dư khả dụng chưa đủ.')
            wid = secrets.token_hex(16)
            conn.execute('UPDATE users SET balance=balance-? WHERE id=?', (cents, user['id']))
            conn.execute('INSERT INTO withdrawals(id,user_id,cents,method,destination,receive,request_key,created) VALUES(?,?,?,?,?,?,?,?)', (wid,user['id'],cents,method,destination,receive,key,now))
            self.entry(conn, user['id'], 'Giữ tiền cho lệnh rút ' + wid[:8], -cents, now)
            return {'ok': True, 'id': wid}, None
        if path == '/api/admin/resolve':
            if not user['admin']:
                raise APIError('Bạn chưa có quyền quản trị.', 403)
            if MODE != 'demo':
                raise APIError('Xử lý thanh toán thật đang chờ tích hợp.', 503)
            withdrawal = conn.execute('SELECT * FROM withdrawals WHERE id=?', (str(data.get('id', '')),)).fetchone()
            action = data.get('action')
            if not withdrawal or action not in ('paid', 'rejected'):
                raise APIError('Lệnh hoặc thao tác không hợp lệ.')
            if withdrawal['status'] != 'pending':
                raise APIError('Lệnh này đã được xử lý.', 409)
            reference = str(data.get('reference', '')).strip()[:200]
            if action == 'paid' and len(reference) < 4:
                raise APIError('Nhập mã tham chiếu thử nghiệm.')
            conn.execute('UPDATE withdrawals SET status=?,reference=? WHERE id=?', (action, reference, withdrawal['id']))
            if action == 'rejected':
                conn.execute('UPDATE users SET balance=balance+? WHERE id=?', (withdrawal['cents'], withdrawal['user_id']))
                self.entry(conn, withdrawal['user_id'], 'Hoàn tiền lệnh rút ' + withdrawal['id'][:8], withdrawal['cents'], now)
            return {'ok': True}, None
        raise APIError('Không tìm thấy thao tác.', 404)

    def entry(self, conn, uid, title, cents, now):
        conn.execute('INSERT INTO ledger VALUES(?,?,?,?,?)', (secrets.token_hex(16), uid, title, cents, now))


if __name__ == '__main__':
    initialize()
    port = int(os.environ.get('PORT', '8000'))
    print(f'Bin Rewards listening on port {port} ({MODE})', flush=True)
    ThreadingHTTPServer((os.environ.get('HOST', '127.0.0.1'), port), Handler).serve_forever()
