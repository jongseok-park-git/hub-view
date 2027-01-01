# -*- coding: utf-8 -*-
"""업무 통합 런처 · 보기 전용 페이지(암호 잠금) 만들기

자료 저장소(웹 런처 자료)와 런처 코드 저장소(메뉴 목록·색·테마)를 읽어, 보는 사람 한 명이 권한을 받은 메뉴만
메뉴마다 gzip → AES-256-GCM 으로 잠가 _site/ 에 만든다. 공개되는 것은 잠긴 파일, 빈 틀(index.html·view.html), 테마 CSS, 글꼴뿐이다.

  열쇠    = PBKDF2-SHA256(비밀번호(영문 소문자·숫자만 남김), layout.json salt, 반복 횟수, 32바이트)
  파일    = b'CDV1' + iv(12) + 암호문(끝 16바이트 태그 포함), 평문 = gzip(원문, mtime 0)
  iv·이름 = HMAC(열쇠에서 따로 만든 키, 평문) → 같은 내용은 늘 같은 파일(이름으로는 내용을 짐작할 수 없음)
  참고    = 깃허브 페이지는 배포할 때마다 모든 파일 날짜(ETag)를 배포 시각으로 바꾼다 → 새 배포 뒤 처음 여는 메뉴는 다시 받는다(본문은 작게, 큰 하위 화면·그림은 볼 때만)
  메뉴 규칙 = 웹 런처와 같게(메뉴 목록·순서·하위 메뉴, PC 역할 → 웹 등록 → 개인 추가 메뉴). 권한 관리에서 이 사람에게 체크한 메뉴는
             모두 넣는다(관리자 전용 포함, 2026-12-19 사용자). 정적 화면이 없는 메뉴(이 PC 프로그램·서버 화면)는 안내 화면으로 보인다.
  큰 화면 = 웹 런처처럼 묶인 하위 화면(sf-files)과 큰 그림은 따로 잠가 두고 필요할 때 받는다.

  회사 PC 연결 = 사업성 검토·토지/건물처럼 회사 PC에서 도는 프로그램은 LINK_GATES 가 있으면 안내 화면 대신 그 프로그램을 보기 페이지 안에서
             원본 그대로 연다(2026-12-19 사용자). 연결 열쇠는 잠긴 메뉴 자료(menus.bin) 안에만 들어가고, 회사 PC 문지기는 그 열쇠의 해시만 안다.

  늘 빼는 메뉴 = NEVER_MENUS(업무일지, 2026-12-19 사용자 "업무일지는 열지마"). 없는 주소는 404.html 이 처음 화면으로 보낸다.

환경변수: SITE_PASSWORD, VIEWER_EMAIL (필수) / EXCLUDE_MENUS(쉼표) / LINK_GATES(JSON) / DATA_DIR, CODE_DIR, OUT_DIR / TEST_PLAIN=1(로컬 시험: 잠그지 않고 CDV0)
기록에는 개수·크기만 남긴다(공개 저장소의 실행 기록은 누구나 볼 수 있음).
"""
import ast
import base64
import datetime
import gzip
import hashlib
import hmac
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get('DATA_DIR') or os.path.join(HERE, '_data')
CODE = os.environ.get('CODE_DIR') or os.path.join(HERE, '_code')
OUT = os.environ.get('OUT_DIR') or os.path.join(HERE, '_site')
PLAIN = os.environ.get('TEST_PLAIN') == '1'
LAY = json.load(open(os.path.join(HERE, 'layout.json'), encoding='utf-8'))
SALT = bytes.fromhex(LAY['salt'])
ITER = int(LAY.get('iterations') or 600000)
TITLE = LAY.get('title') or '업무 통합 런처'
KST = datetime.timezone(datetime.timedelta(hours=9))
THEME = os.path.join(CODE, 'hub', 'theme')
FONTS = os.path.join(CODE, 'hub', 'fonts')
ID_RX = re.compile(r'^[a-z0-9_]{1,40}$')
SF_RX = re.compile(rb'<script type="application/json" id="sf-files">(.*?)</script>', re.S)
IMG_RX = re.compile(rb'(<img\b[^>]*?\bsrc=)(["\'])data:(image/(?:jpeg|jpg|png|webp|gif));base64,([A-Za-z0-9+/=\s]+)\2', re.I)
IMG_MIN = 6000
IMG_EXT = {'image/jpeg': 'jpg', 'image/jpg': 'jpg', 'image/png': 'png', 'image/webp': 'webp', 'image/gif': 'gif'}
PIXEL = b'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'
GOOGLE_FONT_RE = re.compile(rb'<link\b[^>]*\bhref=["\']https?://fonts\.(?:googleapis|gstatic)\.com[^>]*>\s*', re.I)
CSS_URL_RX = re.compile(r'''url\(\s*(['"]?)/hub/(fonts|theme)/([^)'"?#]+)([^)'"]*)\1\s*\)''')
# 보기 전용에서는 동작하지 않는 단추(런처 서버에 묻는 것)는 숨긴다 — 웹 런처 news_web.js 가 웹에서 숨기는 것과 같은 단추 + 갱신 단추·상태 줄
STATIC_CSS = {
    'news': '#chatBtn,#addBtn,#refreshBtn,#newsStatus{display:none!important}',
}
# 2026-12-19 사용자: "업무일지는 열지마" — 권한 관리에서 체크돼 있어도 보기 페이지에는 넣지 않는다(EXCLUDE_MENUS 와 별개로 늘 뺌)
NEVER_MENUS = {'worklog', 'duty', 'consult', 'cfcheck'}      # 2027-01-01 사용자: 셋을 더 뺌
# 2026-12-19: 링크 끝에 괄호·글자가 붙어 없는 주소(예: /hub-view/)를)로 열리면 깃허브 404 대신 처음 화면으로 보낸다(#k= 열쇠는 그대로 넘김)
NOT_FOUND_HTML = '''<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow,noarchive"><title>__TITLE__</title>
<script>(function () { var s = location.pathname.split('/')[1]; location.replace('/' + (s ? s + '/' : '') + location.hash); })();</script>
<style>body{margin:0;background:#F1F3F6;color:#161B22;font-family:'Pretendard','Malgun Gothic',system-ui,sans-serif}p{max-width:560px;margin:60px auto;padding:0 20px;font-size:15px;line-height:1.7}a{color:#1F3A5F}</style>
</head><body><p>처음 화면으로 이동합니다. 넘어가지 않으면 <a href="/" id="go">여기</a>를 눌러 주세요.</p>
<script>(function () { var s = location.pathname.split('/')[1]; document.getElementById('go').href = '/' + (s ? s + '/' : ''); })();</script>
</body></html>'''

# 정적 화면이 없는 메뉴(이 PC 프로그램·서버 화면)의 안내 화면 — 업무 화면 표준(회색 바탕·흰 카드·남색 글자, 이모지 없음), 색은 테마 변수
GUIDE_NOTE = {
    'pc': ('회사 PC에서 실행',
           '이 메뉴는 회사 PC의 업무 런처에서 실행하는 프로그램입니다. 입력·실행·저장이 회사 PC에서 이루어져 이 페이지에서는 열리지 않습니다.'),
    'web': ('웹 업무 런처에서 입력',
            '이 메뉴는 웹 업무 런처(로그인 필요)에서 입력·관리하는 화면입니다. 이 페이지에서는 열리지 않습니다.'),
}
GUIDE_HTML = '''<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__NAME__</title>
<style>
body{margin:0;background:var(--hub-bg,#F1F3F6);color:var(--hub-ink,#161B22);font-family:var(--hub-font,'Pretendard','Malgun Gothic',system-ui,sans-serif)}
.wrap{max-width:720px;margin:40px auto;padding:0 20px}
.box{background:var(--hub-card,#fff);border:1px solid var(--hub-line,#D9DEE5);border-radius:8px;padding:26px 28px}
.tag{display:inline-block;font-size:12px;font-weight:700;color:var(--hub-primary-text,#1F3A5F);border:1px solid var(--hub-line,#D9DEE5);border-radius:4px;padding:2px 8px;margin-bottom:12px}
h1{font-size:21px;margin:0 0 6px}
.d{color:var(--hub-ink3,#5B6470);margin:0 0 18px;font-size:14.5px;line-height:1.6}
.note{border-top:1px solid var(--hub-line,#E3E7ED);padding-top:16px;font-size:14px;line-height:1.7}
</style></head>
<body><div class="wrap"><div class="box">
<div class="tag">__TAG__</div>
<h1>__NAME__</h1>
<p class="d">__DESC__</p>
<div class="note">__NOTE__</div>
</div></div></body></html>'''


def link_gates():
    """회사 PC 프로그램을 보기 페이지 안에서 원본처럼 여는 연결(2026-12-19).
    비밀값 LINK_GATES = {"token": 연결 열쇠, "apps": {메뉴 id: 회사 PC 문지기 주소(https)}}. 없거나 형식이 틀리면 지금처럼 안내 화면."""
    raw = (os.environ.get('LINK_GATES') or '').strip()
    if not raw:
        return {}
    try:
        d = json.loads(raw)
        tk = str(d.get('token') or '')
        if len(tk) < 32 or not re.fullmatch(r'[A-Za-z0-9_-]+', tk):
            raise ValueError('token')
        out = {str(k): {'url': str(v).rstrip('/'), 'tk': tk} for k, v in (d.get('apps') or {}).items()
               if ID_RX.match(str(k)) and re.fullmatch(r'https://[A-Za-z0-9.-]+(:\d+)?/?', str(v))}
    except Exception as e:
        say(f'[참고] LINK_GATES 형식이 맞지 않아 회사 PC 연결 없이 만듭니다({type(e).__name__})')
        return {}
    for k, v in mount_gates(tk, {x['url'] for x in out.values()}).items():
        out.setdefault(k, v)
    return out


def mount_gates(tk, known):
    """2026-12-19 사용자: "지점 요양원의 대쉬보드 등의 기능들이 모두 제대로 작동하게".
    회사 PC 공개 포트는 세 개뿐이라 다른 PC 프로그램(케어포 현황·근무 등)은 문지기 하나에 /__a/<메뉴 id>/ 로 덧붙여 연다.
    런처 access.json 의 proxies.<키>.mount 목록과 public_urls.<키>(LINK_GATES 에 있는 문지기 주소만)로 만든다."""
    acc = jload(os.path.join(CODE, 'access.json'), {}) or {}
    pu = acc.get('public_urls') or {}
    out = {}
    for k, sp in (acc.get('proxies') or {}).items():
        if str(k).startswith('_') or not isinstance(sp, dict):
            continue
        base = str(pu.get(k) or '').rstrip('/')
        if base not in known:
            continue
        for mid in sp.get('mount') or []:
            if isinstance(mid, str) and ID_RX.match(mid):
                out.setdefault(mid, {'url': base, 'tk': tk, 'to': '/__a/' + mid + '/', 'a': mid})
    return out


def guide_html(m, kind):
    import html as H
    tag, note = GUIDE_NOTE.get(kind) or GUIDE_NOTE['pc']
    out = GUIDE_HTML
    for k, v in (('__TAG__', tag), ('__NAME__', m.get('name') or m['id']), ('__DESC__', m.get('desc') or ''), ('__NOTE__', note)):
        out = out.replace(k, H.escape(str(v)))
    return out

# 하위 화면·그림을 필요할 때 받아 푸는 도우미(웹 런처 SF_LOADER 와 같은 약속, 받는 곳만 잠긴 파일)
LOADER = r'''<script>/* 잠긴 하위 화면·그림은 필요할 때 받아 연다 */
(function () {
  'use strict';
  var ID = __ID__, MAP = __MAP__, cache = {}, keyP = null;
  var BASE = new URL('m/' + ID + '/', location.href).href;
  var TYPES = { jpg: 'image/jpeg', png: 'image/png', webp: 'image/webp', gif: 'image/gif' };
  var nativeFetch = window.fetch.bind(window), nativeOpen = window.open;
  function b64d(s) { s = String(s).replace(/-/g, '+').replace(/_/g, '/'); while (s.length % 4) s += '='; var b = atob(s), u = new Uint8Array(b.length); for (var i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u; }
  function key() {
    if (!keyP) {
      var k = null; try { k = localStorage.getItem('cdv.k'); } catch (e) {}
      keyP = k ? crypto.subtle.importKey('raw', b64d(k), 'AES-GCM', false, ['decrypt']) : Promise.reject(new Error('잠겨 있습니다'));
    }
    return keyP;
  }
  function load(rel) {
    return Promise.all([key(), nativeFetch(BASE + rel, { cache: 'no-cache' }).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.arrayBuffer(); })])
      .then(function (a) {
        var b = new Uint8Array(a[1]);
        if (b.length < 33 || b[0] !== 67 || b[1] !== 68 || b[2] !== 86 || b[3] !== 49) throw new Error('파일 형식');
        return crypto.subtle.decrypt({ name: 'AES-GCM', iv: b.subarray(4, 16) }, a[0], b.subarray(16));
      })
      .then(function (pt) { return new Response(new Blob([pt]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer(); });
  }
  function norm(u) { u = String(u || '').split('#')[0].split('?')[0]; try { u = decodeURIComponent(u); } catch (e) {} return u.replace(/^\.\//, ''); }
  function has(u) { return typeof u === 'string' && Object.prototype.hasOwnProperty.call(MAP, norm(u)); }
  function get(p) {
    if (!cache[p]) cache[p] = load('s/' + MAP[p] + '.bin').then(function (buf) { return new TextDecoder().decode(buf); })
      .catch(function (e) { delete cache[p]; throw e; });
    return cache[p];
  }
  function frag(u) { var i = String(u).indexOf('#'); return i < 0 ? '' : String(u).slice(i); }
  function openEmbedded(u, target) {
    var w = (target === '_self') ? window : nativeOpen.call(window, 'about:blank', target || '_blank');
    get(norm(u)).then(function (t) {
      var url = URL.createObjectURL(new Blob([t], { type: 'text/html;charset=utf-8' })) + frag(u);
      if (w) w.location.href = url; else location.href = url;
    }, function (e) { if (w && w !== window) { try { w.close(); } catch (x) {} } alert('화면을 받지 못했습니다. 잠시 뒤 다시 눌러 주세요. (' + e.message + ')'); });
    return w;
  }
  if (Object.keys(MAP).length) {
    window.fetch = function (u, o) {
      if (has(u)) return get(norm(u)).then(function (t) { return new Response(t, { headers: { 'Content-Type': 'text/html; charset=utf-8' } }); });
      return nativeFetch(u, o);
    };
    window.open = function (u, t, f) { if (has(u)) return openEmbedded(u, t); return nativeOpen.apply(window, arguments); };
    document.addEventListener('click', function (e) {
      var a = e.target && e.target.closest ? e.target.closest('a[href]') : null; if (!a) return;
      var h = a.getAttribute('href'); if (!has(h) || a.hasAttribute('download')) return;
      e.preventDefault(); openEmbedded(h, a.getAttribute('target') === '_self' || !a.getAttribute('target') ? '_self' : '_blank');
    }, true);
    window.__singleFile = { files: Object.keys(MAP).length, lazy: true };
  }
  var imgs = {};
  function showImg(el) {
    var n = el.getAttribute('data-cdv-img'); if (!n) return;
    el.removeAttribute('data-cdv-img');
    if (!imgs[n]) imgs[n] = load('i/' + n + '.bin').then(function (buf) { return URL.createObjectURL(new Blob([buf], { type: TYPES[n.split('.').pop()] || '' })); })
      .catch(function (e) { delete imgs[n]; throw e; });
    imgs[n].then(function (url) { el.src = url; }, function () { el.setAttribute('data-cdv-img', n); });
  }
  var io = window.IntersectionObserver ? new IntersectionObserver(function (es) {
    es.forEach(function (e) { if (e.isIntersecting) { io.unobserve(e.target); showImg(e.target); } });
  }, { rootMargin: '1200px 0px' }) : null;
  function watch(root) {
    if (!root || !root.querySelectorAll) return;
    var list = root.matches && root.matches('img[data-cdv-img]') ? [root] : [];
    list = list.concat(Array.prototype.slice.call(root.querySelectorAll('img[data-cdv-img]')));
    list.forEach(function (el) { if (io) io.observe(el); else showImg(el); });
  }
  function start() {
    watch(document);
    new MutationObserver(function (ms) { ms.forEach(function (m) { m.addedNodes.forEach(function (n) { if (n.nodeType === 1) watch(n); }); }); })
      .observe(document.documentElement, { childList: true, subtree: true });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  window.addEventListener('beforeprint', function () { document.querySelectorAll('img[data-cdv-img]').forEach(showImg); });
})();</script>'''


def say(*a):
    print(*a, flush=True)


def jload(path, default=None):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def norm_pw(pw):
    """비밀번호는 영문 소문자·숫자만 본다(대문자·띄어쓰기·- 는 무시) — 화면(index.html)과 같은 규칙."""
    return re.sub(r'[^a-z0-9]', '', (pw or '').lower())


class Sealer:
    def __init__(self):
        pw = norm_pw(os.environ.get('SITE_PASSWORD'))
        if len(pw) < 16:
            raise SystemExit('SITE_PASSWORD 가 없거나 너무 짧습니다(영문·숫자 16자 이상)')
        self.key = hashlib.pbkdf2_hmac('sha256', pw.encode('utf-8'), SALT, ITER, 32)
        self.mac = hmac.new(self.key, b'cdv.iv.v1', hashlib.sha256).digest()
        self.aes = None
        if not PLAIN:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            self.aes = AESGCM(self.key)
        self.count = self.bytes = 0

    def name(self, raw):
        """파일 이름(내용이 같으면 같은 이름, 열쇠 없이는 내용을 짐작할 수 없음)."""
        return hmac.new(self.mac, b'name' + raw, hashlib.sha256).hexdigest()[:20]

    def seal(self, raw):
        z = gzip.compress(raw, compresslevel=9, mtime=0)
        if PLAIN:
            out = b'CDV0' + z
        else:
            iv = hmac.new(self.mac, b'iv' + z, hashlib.sha256).digest()[:12]
            out = b'CDV1' + iv + self.aes.encrypt(iv, z, None)
            if self.count == 0:                                   # 처음 한 번 되풀어 확인
                assert gzip.decompress(self.aes.decrypt(out[4:16], out[16:], None)) == raw, '잠금 확인 실패'
        self.count += 1
        self.bytes += len(out)
        return out


HASHES = {}


def write(path, data):
    """파일 쓰기 + 내용 해시 기록(화면의 '새 자료' 알림용 ver 계산)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if isinstance(data, str):
        data = data.encode('utf-8')
    with open(path, 'wb') as f:
        f.write(data)
    HASHES[os.path.relpath(path, OUT).replace(os.sep, '/')] = hashlib.sha256(data).hexdigest()


def default_menus():
    """웹 런처 메뉴 목록(web/web_server.py DEFAULT_MENUS) — 이름·아이콘·설명·순서·하위 메뉴 기준."""
    src = open(os.path.join(CODE, 'web', 'web_server.py'), encoding='utf-8').read()
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'DEFAULT_MENUS' for t in node.targets):
            return ast.literal_eval(node.value)
    raise SystemExit('메뉴 목록을 찾지 못했습니다')


def viewer_apps(email, ids):
    """웹 런처 perm() 과 같은 순서: PC 역할(사람 → 도메인 → 기본) → 웹 등록 → 개인 추가 메뉴."""
    a = jload(os.path.join(DATA, 'access.json'), {}) or {}
    p = jload(os.path.join(DATA, 'pc_access.json'), {}) or {}
    roles = p.get('roles') or {}
    pusers = {k.strip().lower(): v for k, v in (p.get('users') or {}).items() if '@' in k and not k.startswith('예시')}
    droles = {k.strip().lower(): v for k, v in (p.get('domain_roles') or {}).items() if v}
    role = pusers.get(email)
    if not role:
        dom = '@' + email.split('@', 1)[-1]
        role = droles.get(dom) or droles.get(dom.lstrip('@'))
    if not role:
        role = p.get('default_role') or None
    spec = roles.get(role) if role and role in roles else None
    users = {k.strip().lower(): v for k, v in (a.get('users') or {}).items()}
    u = users.get(email) if isinstance(users.get(email), dict) else None
    owners = {x.strip().lower() for x in (p.get('owner_emails') or [])}
    admins = {x.strip().lower() for x in (a.get('admins') or [])}
    if email in owners or (spec and spec.get('admin')) or (not spec and email in admins):
        apps = list(ids)
    elif spec is not None:
        sa = spec.get('apps') or []
        apps = list(ids) if sa == '*' else [x for x in sa if x in ids]
    elif u:
        apps = [x for x in (u.get('apps') or []) if x in ids]
    else:
        raise SystemExit('보는 사람의 메뉴 권한을 찾지 못했습니다(권한 관리 등록 확인)')
    for x in ((a.get('extra') or {}).get(email) or []):
        if x in ids and x not in apps:
            apps.append(x)
    return apps, str((u or {}).get('memo') or '')


def head_end(html, limit=3000000):
    """진짜 </head> 위치(<script>·<style> 안의 '</head>' 글자는 건너뜀). 없으면 -1 (웹 런처와 같은 규칙)."""
    low = html[:limit].lower()
    i = 0
    while True:
        h = low.find(b'</head', i)
        if h < 0:
            return -1
        for o, c in ((b'<script', b'</script'), (b'<style', b'</style')):
            if low.rfind(o, 0, h) > low.rfind(c, 0, h):
                j = low.find(c, h)
                if j < 0:
                    return -1
                i = j + len(c)
                break
        else:
            return h


def main():
    email = (os.environ.get('VIEWER_EMAIL') or '').strip().lower()
    if '@' not in email:
        raise SystemExit('VIEWER_EMAIL 이 없습니다')
    sys.path.insert(0, os.path.join(CODE, 'web'))
    import recolor
    S = Sealer()
    dm = [dict(m) for m in default_menus() if isinstance(m, dict) and ID_RX.match(str(m.get('id') or ''))]
    ids = [m['id'] for m in dm]
    apps, _memo = viewer_apps(email, ids)          # 2026-12-19 사용자: 화면에 보는 사람 이름(메모)은 넣지 않는다
    exclude = {x.strip() for x in (os.environ.get('EXCLUDE_MENUS') or '').split(',') if x.strip()} | NEVER_MENUS
    gates = link_gates()
    mdir = os.path.join(DATA, 'menus')
    have = lambda i: os.path.isfile(os.path.join(mdir, i + '.html'))
    data_menus = jload(os.path.join(DATA, 'menus.json'), {}) or {}
    upd = {x.get('id'): x for x in (data_menus.get('menus') or []) if isinstance(x, dict)}

    # 2026-12-19 사용자: "브랜드제휴와 기타 체크한 내용들은 모두 보여지게" → 권한 관리에서 체크한 메뉴는 모두 넣는다(관리자 전용 포함).
    # 정적 화면이 있으면 그 화면, 없으면(이 PC 프로그램 = pc, 웹 런처 서버 화면 = web) 안내 화면. 빼는 것은 EXCLUDE_MENUS 로만.
    granted = {m['id'] for m in dm if m['id'] in apps and m['id'] not in exclude}
    usable = {i for i in granted if have(i)}
    guide = {}
    menus = []
    for m in dm:
        if m['id'] not in granted:
            continue
        item = {k: m[k] for k in ('id', 'name', 'icon', 'desc', 'parent', 'hidden') if m.get(k) not in (None, '')}
        item['updated'] = str((upd.get(m['id']) or {}).get('updated') or '')
        if m.get('sub'):
            subs = [[s[0], s[1]] for s in m['sub'] if s[0] in usable]
            if not subs:
                continue
            item['sub'] = subs
        elif m['id'] in gates:                    # 2026-12-19 사용자: 회사 PC 프로그램(사업성 검토·토지/건물)도 원본처럼 실행
            item['live'] = gates[m['id']]
            item['updated'] = ''
        elif m['id'] not in usable:
            guide[m['id']] = item['pc'] = 'pc' if m.get('local') else 'web'
            item['updated'] = ''
        menus.append(item)
    files = []
    for it in menus:
        for x in [it['id']] + [s[0] for s in it.get('sub', [])]:
            if (x in usable or x in guide) and x not in files:
                files.append(x)
    by_id = {m['id']: m for m in dm}
    if not files:
        raise SystemExit('보여 줄 메뉴가 없습니다')

    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)

    fonts = set()
    css_ver = {}

    def css(name):
        """테마 CSS 를 t/ 로 복사(/hub/fonts/… → ../f/…). 있으면 ?v= 버전 글자를 돌려준다."""
        if name in css_ver:
            return css_ver[name]
        src = os.path.join(THEME, name)
        if not os.path.isfile(src):
            css_ver[name] = None
            return None

        def rep(mm):
            q, kind, rel, tail = mm.group(1), mm.group(2), mm.group(3), mm.group(4)
            if kind == 'fonts':
                fonts.add(rel)
                return f'url({q}../f/{rel}{tail}{q})'
            return f'url({q}{rel}{tail}{q})'
        body = CSS_URL_RX.sub(rep, open(src, encoding='utf-8').read())
        write(os.path.join(OUT, 't', name), body)
        css_ver[name] = hashlib.sha256(body.encode('utf-8')).hexdigest()[:10]
        return css_ver[name]

    base_v = css('base.css')
    shell_v = css('shell.css')
    raw_total = parts_n = imgs_n = 0
    for mid in files:
        if mid in guide:
            raw = guide_html(by_id[mid], guide[mid]).encode('utf-8')
        else:
            with open(os.path.join(mdir, mid + '.html'), 'rb') as f:
                raw = f.read()
        raw_total += len(raw)
        html, smap = raw, {}
        sm = SF_RX.search(html)
        if sm:
            try:
                mp = json.loads(sm.group(1).decode('utf-8'))
                out = {}
                for k, v in mp.items():
                    part = base64.b64decode(v)
                    if part[:2] == b'\x1f\x8b':
                        part = gzip.decompress(part)
                    part = recolor.recolor(part)
                    n = S.name(part)
                    write(os.path.join(OUT, 'm', mid, 's', n + '.bin'), S.seal(part))
                    out[k] = n
                smap = out
                html = html[:sm.start()] + html[sm.end():]
                parts_n += len(out)
            except Exception as e:
                say(f'[참고] 하위 화면 나누기 실패 — 통째로 잠금 ({type(e).__name__})')
                html, smap = raw, {}

        def img(mm):
            nonlocal imgs_n
            b64 = re.sub(rb'\s+', b'', mm.group(4))
            if len(b64) < IMG_MIN:
                return mm.group(0)
            try:
                data = base64.b64decode(b64, validate=True)
            except Exception:
                return mm.group(0)
            n = S.name(data) + '.' + IMG_EXT[mm.group(3).decode('ascii').lower()]
            p = os.path.join(OUT, 'm', mid, 'i', n + '.bin')
            if not os.path.isfile(p):
                write(p, S.seal(data))
                imgs_n += 1
            q = mm.group(2)
            return mm.group(1) + q + PIXEL + q + b' data-cdv-img=' + q + n.encode('ascii') + q

        if b'data:image/' in html:
            html = IMG_RX.sub(img, html)
        html = recolor.recolor(GOOGLE_FONT_RE.sub(b'', html))
        tag = '<meta name="robots" content="noindex,nofollow,noarchive">'
        if STATIC_CSS.get(mid):
            tag += f'<style>{STATIC_CSS[mid]}</style>'
        if base_v:
            tag += f'<link rel="stylesheet" href="t/base.css?v={base_v}" data-hub-theme>'
        av = css(f'app-{mid}.css')
        if av:
            tag += f'<link rel="stylesheet" href="t/app-{mid}.css?v={av}" data-hub-theme>'
        if smap or b'data-cdv-img=' in html:
            tag += (LOADER.replace('__ID__', json.dumps(mid))
                    .replace('__MAP__', json.dumps(smap, ensure_ascii=False).replace('</', '<\\/')))
        tb = tag.encode('utf-8')
        i = head_end(html)
        if i < 0:
            i = html[:600000].lower().find(b'<body')
        html = html[:i] + tb + html[i:] if i >= 0 else tb + html
        write(os.path.join(OUT, 'm', mid + '.bin'), S.seal(html))

    for rel in sorted(fonts):
        src = os.path.join(FONTS, *rel.split('/'))
        if os.path.isfile(src):
            with open(src, 'rb') as f:
                write(os.path.join(OUT, 'f', *rel.split('/')), f.read())
    rep = {'__SALT__': LAY['salt'], '__ITER__': str(ITER), '__TITLE__': TITLE,
           '__BASEV__': base_v or '0', '__SHELLV__': shell_v or '0'}
    for name, dst in (('shell.html', 'index.html'), ('view.html', 'view.html')):
        with open(os.path.join(HERE, name), encoding='utf-8') as f:
            s = f.read()
        for k, v in rep.items():
            s = s.replace(k, v)
        write(os.path.join(OUT, dst), s)
    write(os.path.join(OUT, 'robots.txt'), 'User-agent: *\nDisallow: /\n')
    write(os.path.join(OUT, '404.html'), NOT_FOUND_HTML.replace('__TITLE__', TITLE))
    write(os.path.join(OUT, '.nojekyll'), b'')
    # ver = 메뉴 목록·화면 파일 내용이 같으면 같은 값(화면의 '새 자료' 알림은 이것이 바뀔 때만)
    ver = hashlib.sha256(json.dumps([sorted(HASHES.items()), menus], ensure_ascii=False).encode('utf-8')).hexdigest()[:16]
    built = datetime.datetime.now(KST).strftime('%Y-%m-%d %H:%M')
    info = {'title': TITLE, 'built': built, 'ver': ver, 'published': str(data_menus.get('published') or ''), 'menus': menus}
    write(os.path.join(OUT, 'menus.bin'), S.seal(json.dumps(info, ensure_ascii=False).encode('utf-8')))
    say(f'메뉴 화면 {len(files)}개(안내 화면 {len(guide)}개 · 회사 PC 연결 {sum(1 for x in menus if x.get("live"))}개) · 하위 화면 {parts_n}개 · 그림 {imgs_n}개 잠금 · 원본 {raw_total / 1048576:.1f}MB → '
        f'잠긴 파일 {S.bytes / 1048576:.1f}MB · 글꼴 {len(fonts)}개 · {built}')


if __name__ == '__main__':
    main()
