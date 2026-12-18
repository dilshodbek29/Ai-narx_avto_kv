"""NarxAI real-time listing layer.

Sources are adapters (OLX.uz, Avtoelon.uz, Uybor.uz). Each adapter is isolated:
if one fails, the others still work and the failure is reported to the UI.
Results are cached (LIVE_TTL) so we never hammer the sites. Only public pages /
public JSON are read; no personal data is stored. Respect each site's terms.
"""
from __future__ import annotations
import json, os, re, time, threading, logging
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urljoin
import numpy as np, requests
from bs4 import BeautifulSoup

log = logging.getLogger('narxai.live')
UA = {'User-Agent': 'Mozilla/5.0 (compatible; NarxAI-Research/2.0)', 'Accept-Language': 'uz,ru;q=0.8,en;q=0.6'}
TIMEOUT = float(os.getenv('LIVE_TIMEOUT', '8'))
TTL = int(os.getenv('LIVE_TTL', '120'))
ENABLED = os.getenv('LIVE_ENABLED', '1') != '0'
MIN_FORCE_GAP = 30  # seconds: "refresh" button cannot bypass the cache more often than this

_cache, _lock = {}, threading.Lock()
_hist = defaultdict(lambda: deque(maxlen=40))


def norm(s):
    return re.sub(r"[‘’`'ʻʼ´\-,.]", '', str(s or '').lower())


def cached(key, fn, ttl, force=False):
    now = time.time()
    with _lock:
        hit = _cache.get(key)
    if hit and (now - hit[0] < ttl) and not (force and now - hit[0] > MIN_FORCE_GAP):
        return hit[1]
    val = fn()
    with _lock:
        _cache[key] = (now, val)
    return val


def usd_uzs() -> float:
    def f():
        r = requests.get('https://cbu.uz/oz/arkhiv-kursov-valyut/json/USD/', timeout=6, headers=UA)
        r.raise_for_status(); return float(r.json()[0]['Rate'])
    try:
        return cached('fx', f, 3600)
    except Exception:
        return float(os.getenv('USD_UZS_FALLBACK', '12800'))


def to_usd(v, cur, fx):
    try: v = float(v)
    except (TypeError, ValueError): return None
    c = str(cur or '').upper().replace(' ', '')
    if c in ('USD', '$', 'У.Е', 'У.Е.', 'YE', 'Y.E', 'Y.E.'): return v
    if c in ('UZS', 'UYU', 'SUM', 'СУМ', "SO'M", 'SO‘M', 'СУМ.'): return v / fx
    return v if v < 300_000 else v / fx  # unknown currency: guess by magnitude


def flt(s):
    m = re.search(r'\d+(?:[.,]\d+)?', str(s).replace('\u00a0', '').replace(' ', ''))
    return float(m.group().replace(',', '.')) if m else None


def listing(source, title, url, price, **kw):
    d = dict(source=source, title=(title or '')[:140], url=url, price_usd=price, year=None, mileage=None,
             area=None, rooms=None, floor=None, total_floors=None, district='', needs_match=False)
    d.update(kw); return d


# ───────────────────────── adapters ─────────────────────────
def _pick(p, *subs, bad=()):
    for k, v in p.items():
        kk = k.lower()
        if any(s in kk for s in subs) and not any(b in kk for b in bad):
            return v.get('value', v.get('label')) if isinstance(v, dict) else v
    return None


class OLX:
    """OLX.uz public offers JSON (same endpoint the site's frontend uses)."""
    name = 'OLX.uz'
    def fetch(self, kind, q, fx):
        params = {'offset': 0, 'limit': 50, 'query': q['query'], 'sort_by': 'created_at:desc'}
        cat = os.getenv('OLX_CAR_CATEGORY' if kind == 'car' else 'OLX_HOUSE_CATEGORY')
        if cat: params['category_id'] = cat
        r = requests.get(os.getenv('OLX_API', 'https://www.olx.uz/api/v1/offers/'), params=params, headers=UA, timeout=TIMEOUT)
        r.raise_for_status()
        out = []
        for o in r.json().get('data', []):
            p = {x.get('key', ''): (x.get('value') or {}) for x in o.get('params', [])}
            pr = p.get('price') or {}
            price = to_usd(pr.get('value'), pr.get('currency'), fx)
            title = o.get('title', '')
            loc = o.get('location') or {}
            district = ((loc.get('district') or {}).get('name') or '')
            ym = re.search(r'\b(19[89]\d|20[0-2]\d)\b', title)
            rm = re.search(r'(\d{1,2})\s*[-]?\s*(?:xona|комн|ком|x\b)', title.lower())
            out.append(listing(self.name, title, o.get('url'), price,
                year=flt(_pick(p, 'year', 'yili')) or (float(ym.group()) if ym else None),
                mileage=flt(_pick(p, 'mileage', 'run', 'probeg', 'yurgan')),
                area=flt(_pick(p, 'total_area', 'area', 'square')),
                rooms=flt(_pick(p, 'rooms')) or (float(rm.group(1)) if rm else None),
                floor=flt(_pick(p, 'floor', bad=('total', 'floors'))),
                total_floors=flt(_pick(p, 'total_floors', 'floors_total', 'floors')),
                district=district, needs_match=(kind == 'car')))
        return out


PRICE = re.compile(r'(\d{1,3}(?:[\s\u00a0]\d{3})+|\d{3,7})\s*(\$|у\.?\s?е\.?|y\.?\s?e\.?|usd|so.?m|сум)', re.I)


def _card(a, marker):
    node = a
    for _ in range(8):
        par = node.parent
        if par is None: break
        if len({x['href'].split('?')[0] for x in par.select(f'a[href*="{marker}"]')}) > 1: break
        node = par
    return node


class Avtoelon:
    """Avtoelon.uz brand/model listing page. Selector-agnostic: finds listing links and reads text around them."""
    name = 'Avtoelon.uz'
    def fetch(self, kind, q, fx):
        if kind != 'car': return []
        slug = lambda s: re.sub(r'[^a-z0-9]+', '-', re.sub(r"[‘’`'ʻʼ´]", '', str(s).lower())).strip('-')
        url = f"https://avtoelon.uz/uz/avto/{slug(q['brand'])}/{slug(q['model'])}/"
        r = requests.get(url, headers=UA, timeout=TIMEOUT); r.raise_for_status()
        soup, seen, out = BeautifulSoup(r.text, 'html.parser'), set(), []
        for a in soup.select('a[href*="/a/show/"]'):
            href = urljoin(url, a['href']).split('?')[0]
            if href in seen: continue
            seen.add(href)
            txt = _card(a, '/a/show/').get_text(' ', strip=True)
            m = PRICE.search(txt)
            if not m: continue
            price = to_usd(flt(m.group(1)), m.group(2).replace(' ', '').upper(), fx)
            ym = re.search(r'\b(19[89]\d|20[0-2]\d)\b', txt)
            km = re.search(r'(\d{1,3}(?:[\s\u00a0]\d{3})+|\d{1,7})\s*(?:km|км)\b', txt, re.I)
            out.append(listing(self.name, a.get_text(' ', strip=True) or f"{q['brand']} {q['model']}", href, price,
                               year=float(ym.group()) if ym else None, mileage=flt(km.group(1)) if km else None, raw=txt[:200]))
        return out


def _walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values(): yield from _walk(v)
    elif isinstance(o, list):
        for v in o: yield from _walk(v)


class Uybor:
    """Uybor.uz: reads the page's embedded __NEXT_DATA__ JSON and picks dicts that look like apartment listings."""
    name = 'Uybor.uz'
    def fetch(self, kind, q, fx):
        if kind != 'house': return []
        url = os.getenv('UYBOR_URL', 'https://uybor.uz/listings?operationType=sale&category=apartment')
        r = requests.get(url, headers=UA, timeout=TIMEOUT); r.raise_for_status()
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', r.text, re.S)
        if not m: raise RuntimeError('__NEXT_DATA__ topilmadi (sayt tuzilishi o‘zgargan bo‘lishi mumkin)')
        out, seen = [], set()
        for d in _walk(json.loads(m.group(1))):
            if 'price' in d and 'rooms' in d and ('area' in d or 'square' in d):
                lid = d.get('id')
                if lid in seen: continue
                seen.add(lid)
                dist = d.get('district'); dist = dist.get('name') if isinstance(dist, dict) else (dist or '')
                out.append(listing(self.name, d.get('title') or f"{d.get('rooms')} xonali", f'https://uybor.uz/listings/{lid}',
                    to_usd(d.get('price'), d.get('currency') or d.get('priceCurrency'), fx),
                    area=flt(d.get('area') or d.get('square')), rooms=flt(d.get('rooms')), floor=flt(d.get('floor')),
                    total_floors=flt(d.get('floors') or d.get('floorsTotal')), district=str(dist)))
        return out


SOURCES = [OLX(), Avtoelon(), Uybor()]  # add a new adapter here: class with .name and .fetch(kind, q, fx)


def collect(kind, q, fx=None, force=False):
    fx = fx or usd_uzs()
    def run_all():
        def one(src):
            t = time.time()
            try: return src.name, src.fetch(kind, q, fx), None, int((time.time() - t) * 1000)
            except Exception as e:
                log.warning('source %s failed: %s', src.name, e)
                return src.name, [], f'{type(e).__name__}: {str(e)[:110]}', int((time.time() - t) * 1000)
        with ThreadPoolExecutor(max_workers=len(SOURCES)) as ex:
            res = list(ex.map(one, SOURCES))
        rows = [r for _, rs, _, _ in res for r in rs]
        return {'listings': rows, 'fetched_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                'sources': [{'name': n, 'count': len(rs), 'error': e, 'ms': ms} for n, rs, e, ms in res]}
    return cached(('collect', kind, json.dumps(q, sort_keys=True, ensure_ascii=False)), run_all, TTL, force)


# ───────────────────────── analysis ─────────────────────────
def stats(vals):
    a = np.array(sorted(vals), float)
    if len(a) >= 4:
        q1, q3 = np.percentile(a, [25, 75]); iqr = q3 - q1
        a = a[(a >= q1 - 1.5 * iqr) & (a <= q3 + 1.5 * iqr)]
    if len(a) == 0: return None, []
    p25, p75 = np.percentile(a, [25, 75])
    return {'n': int(len(a)), 'median': float(np.median(a)), 'mean': float(a.mean()), 'p25': float(p25),
            'p75': float(p75), 'min': float(a.min()), 'max': float(a.max())}, [round(float(x)) for x in a]


def analyze_car(rows, year, mileage, model):
    nm = norm(model).split()[0] if model else ''
    cand = [r for r in rows if r.get('price_usd') and 500 <= r['price_usd'] <= 1_000_000 and r.get('year')
            and (not r['needs_match'] or nm in norm(r['title']))]
    sel = []
    for dy, mk in ((1, .5), (2, .6), (3, None)):
        sel = [r for r in cand if abs(r['year'] - year) <= dy and (mk is None or not r.get('mileage') or abs(r['mileage'] - mileage) <= max(30000, mileage * mk))]
        if len(sel) >= 5: break
    for r in sel: r['adj'] = r['price_usd']
    sel.sort(key=lambda r: (abs(r['year'] - year), abs((r.get('mileage') or mileage) - mileage)))
    return sel


def analyze_house(rows, district, rooms, area):
    nd = norm(district)[:6]
    sel = []
    for lo, hi in ((.75, 1.25), (.6, 1.4)):
        sel = []
        for r in rows:
            if not (r.get('price_usd') and r.get('area') and r['price_usd'] >= 8000): continue
            ppm = r['price_usd'] / r['area']
            if not 300 <= ppm <= 9000 or not lo * area <= r['area'] <= hi * area: continue
            if r.get('rooms') and int(r['rooms']) != rooms: continue
            if nd and nd not in norm(f"{r.get('district', '')} {r['title']}"): continue
            r['ppm2'] = round(ppm); r['adj'] = ppm * area; sel.append(r)
        if len(sel) >= 5: break
    sel.sort(key=lambda r: abs(r['area'] - area))
    return sel


def record(key, median):
    h = _hist[key]
    if not h or time.time() - h[-1][0] > 20: h.append((int(time.time()), round(median)))
    return list(h)
