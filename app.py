"""NarxAI PRO v3 — ML baho + real-time bozor (OLX / Avtoelon / Uybor) aralash bashorati."""
from __future__ import annotations
import json, logging
from datetime import datetime
from pathlib import Path
import joblib, pandas as pd
from flask import Flask, render_template, request, jsonify
import live

app = Flask(__name__)
ROOT = Path(__file__).parent; MODELS = ROOT / 'models'; DATA = ROOT / 'data'
logging.basicConfig(level=logging.INFO)

def _load(p): return joblib.load(p) if p.exists() else None
car_model = _load(MODELS / 'car_price_model.joblib')
apt_individual = (MODELS / 'house_price_model.joblib').exists()
apt_model = _load(MODELS / ('house_price_model.joblib' if apt_individual else 'house_market_model.joblib'))
apt_mode = 'individual_listings' if apt_individual else 'market_segment_aggregate'
meta_path = MODELS / 'metrics.json'
metrics = json.loads(meta_path.read_text(encoding='utf-8')) if meta_path.exists() else {}

DEFAULTS = {
    'brands': {'Chevrolet': ['Cobalt', 'Gentra', 'Nexia 3', 'Onix', 'Tracker', 'Malibu', 'Equinox'],
               'Mercedes-Benz': ['E-Class', 'S-Class', 'C-Class', 'GLE', 'GLC', 'CLS'], 'BMW': ['3 Series', '5 Series', 'X5', 'X6'],
               'Toyota': ['Camry', 'Corolla', 'Land Cruiser', 'RAV4'], 'Kia': ['Sportage', 'K5', 'Sorento'],
               'Hyundai': ['Sonata', 'Tucson', 'Elantra'], 'Lexus': ['RX', 'ES', 'LX']},
    'regions': ['Toshkent', 'Samarqand', 'Buxoro', 'Andijon', 'Farg‘ona', 'Namangan', 'Qarshi', 'Nukus', 'Urganch'],
    'transmissions': ['Avtomat', 'Mexanika', 'Robot', 'Variator'], 'bodies': ['Sedan', 'Krossover', 'SUV', 'Hatchback', 'Universal', 'Kupe', 'Miniven'],
    'paints': ['Kraska toza', 'Kraskasi bor', 'Pyatno bor'],
    'districts': ['Chilonzor', 'Yunusobod', 'Mirzo Ulug‘bek', 'Yakkasaroy', 'Sergeli', 'Olmazor', 'Uchtepa', 'Yashnobod', 'Mirobod', 'Shayxontohur', 'Bektemir'],
}

def build_options():
    o = json.loads(json.dumps(DEFAULTS))
    p = DATA / 'real_cars_clean.csv'
    try:
        if p.exists():  # take real brands/models from the data the model was trained on
            df = pd.read_csv(p, usecols=['brand', 'model', 'region', 'transmission', 'body', 'paint_status'])
            df = df[df.brand != 'Noma’lum']
            o['brands'] = {b: df[df.brand == b].model.value_counts().head(30).index.tolist() for b in df.brand.value_counts().head(18).index}
            for col, key in (('region', 'regions'), ('transmission', 'transmissions'), ('body', 'bodies'), ('paint_status', 'paints')):
                vals = [v for v in df[col].value_counts().head(14).index if v != 'Noma’lum']
                if vals: o[key] = vals
        q = DATA / 'uyscan_market_clean.csv'
        if q.exists():
            d = pd.read_csv(q)['district'].dropna().unique().tolist()
            if d: o['districts'] = sorted(d)
    except Exception: app.logger.exception('options fallback')
    return o
OPTIONS = build_options()

def num(d, k, cast=float):
    try: return cast(float(str(d.get(k, '')).replace(' ', '')))
    except ValueError: raise ValueError(f'“{k}” maydoni noto‘g‘ri kiritilgan.')

def ml_car(d):
    year, mileage, engine = num(d, 'year', int), num(d, 'mileage'), num(d, 'engine')
    if not 1980 <= year <= datetime.now().year + 1 or mileage < 0 or not .5 <= engine <= 10:
        raise ValueError('Yil, yurgan masofa yoki dvigatel hajmi noto‘g‘ri.')
    if car_model is None: raise RuntimeError('Avtomobil ML modeli topilmadi (train_models.py bajarilmagan).')
    row = pd.DataFrame([{'year': year, 'mileage': mileage, 'engine': engine, 'brand': d.get('brand'), 'model': d.get('model_name'),
        'transmission': d.get('transmission', 'Noma’lum'), 'body': d.get('body', 'Noma’lum'), 'region': d.get('region', 'Toshkent'),
        'paint_status': d.get('paint_status', 'Noma’lum'), 'defect_status': d.get('defect_status', 'Noma’lum')}])
    return {'value': max(0., float(car_model.predict(row)[0])), 'mae': metrics.get('car', {}).get('mae'), 'mode': 'listing'}

def ml_house(d):
    rooms, area, floor, total = num(d, 'rooms', int), num(d, 'area'), num(d, 'floor', int), num(d, 'total_floors', int)
    if not 1 <= rooms <= 10 or not 15 <= area <= 1000 or not 1 <= floor <= total <= 100:
        raise ValueError('Xona, maydon yoki qavat qiymatlari noto‘g‘ri.')
    if apt_model is None: raise RuntimeError('Kvartira ML modeli topilmadi.')
    mae = metrics.get('apartment', {}).get('mae')
    if apt_mode == 'individual_listings':
        row = pd.DataFrame([{'rooms': rooms, 'area': area, 'floor': floor, 'total_floors': total, 'district': d.get('district'),
                             'condition': d.get('condition'), 'building_type': d.get('building_type')}])
        return {'value': max(0., float(apt_model.predict(row)[0])), 'mae': mae, 'mode': 'individual'}
    mk = {'all': 'all', 'new': 'Yangi qurilish', 'secondary': 'Ikkilamchi bozor'}.get(d.get('market', 'all'), 'all')
    row = pd.DataFrame([{'rooms_num': rooms, 'median_area_m2': area, 'district': d.get('district'), 'market': mk}])
    ppm = float(apt_model.predict(row)[0])
    return {'value': max(0., ppm * area), 'mae': mae * area if mae else None, 'mode': 'aggregate', 'usd_m2': ppm}

def live_block(kind, d, force):
    fx = live.usd_uzs()
    if kind == 'car':
        year, mileage = num(d, 'year', int), num(d, 'mileage')
        mdl = d['model_name'].strip(' ,')
        q = {'brand': d['brand'], 'model': mdl, 'query': f"{d['brand']} {mdl}"}
        rows = live.collect('car', q, fx, force)
        sel = live.analyze_car(rows['listings'], year, mileage, mdl)
        hkey = ('car', d['brand'], mdl, year)
    else:
        rooms, area = num(d, 'rooms', int), num(d, 'area')
        q = {'district': d['district'], 'rooms': rooms, 'query': f"{d['district']} {rooms} xonali kvartira"}
        rows = live.collect('house', q, fx, force)
        sel = live.analyze_house(rows['listings'], d['district'], rooms, area)
        hkey = ('house', d['district'], rooms, round(area / 10))
    st, clean = live.stats([r['adj'] for r in sel])
    items = [{k: r.get(k) for k in ('source', 'title', 'url', 'price_usd', 'year', 'mileage', 'area', 'rooms', 'floor', 'total_floors', 'ppm2', 'district')} for r in sel[:12]]
    hist = live.record(hkey, st['median']) if st else []
    return {'stats': st, 'prices': clean, 'items': items, 'sources': rows['sources'], 'fx': round(fx), 'fetched_at': rows['fetched_at'],
            'total_scanned': len(rows['listings']), 'history': hist}

def confidence(st):
    if not st: return 'low'
    spread = (st['p75'] - st['p25']) / st['median'] if st['median'] else 1
    return 'high' if st['n'] >= 15 and spread < .35 else 'medium' if st['n'] >= 6 else 'low'

@app.get('/')
def index():
    return render_template('index.html', options=OPTIONS, metrics=metrics, apt_mode=apt_mode, live_enabled=live.ENABLED)

@app.post('/api/predict')
def api_predict():
    d = request.get_json(silent=True) or {}
    kind = d.get('kind') if d.get('kind') in ('car', 'house') else 'car'
    try:
        ml, ml_err = None, None
        try: ml = ml_car(d) if kind == 'car' else ml_house(d)
        except RuntimeError as e: ml_err = str(e)
        lv = live_block(kind, d, bool(d.get('refresh'))) if live.ENABLED and d.get('live', True) else None
        st = lv['stats'] if lv else None
        mlv = ml['value'] if ml else None
        if st and st['n'] >= 3:
            w = min(.7, st['n'] / (st['n'] + 12)) if mlv else 1.0
            val = (1 - w) * mlv + w * st['median'] if mlv else st['median']
            low, high, basis = st['p25'], st['p75'], ('ml+live' if mlv else 'live')
        elif mlv:
            w, val, basis = 0., mlv, 'ml'
            m = (ml.get('mae') or val * .1); low, high = val - m, val + m
        else:
            raise RuntimeError(ml_err or 'Hisoblash uchun ML modeli ham, jonli e’lonlar ham mavjud emas.')
        low, high = max(0, min(low, val * .96)), max(high, val * 1.04)
        return jsonify(ok=True, kind=kind, ml=ml, ml_error=ml_err, live=lv, apt_mode=apt_mode,
                       estimate={'value': round(val), 'low': round(low), 'high': round(high), 'w_live': round(w, 2),
                                 'basis': basis, 'confidence': confidence(st) if basis != 'ml' else 'low'})
    except ValueError as e: return jsonify(ok=False, error=str(e)), 400
    except Exception as e:
        app.logger.exception('predict failed'); return jsonify(ok=False, error=str(e) or 'Hisoblashda xatolik.'), 500

@app.get('/api/health')
def health():
    out = {'car_model': car_model is not None, 'apt_model': apt_model is not None, 'apt_mode': apt_mode,
           'live_enabled': live.ENABLED, 'usd_uzs': round(live.usd_uzs())}
    probes = (('car', {'brand': 'Chevrolet', 'model': 'Cobalt', 'query': 'Chevrolet Cobalt'}),
              ('house', {'district': 'Chilonzor', 'rooms': 3, 'query': 'Chilonzor 3 xonali kvartira'}))
    if request.args.get('probe'):
        for kind, q in probes:
            r = live.collect(kind, q, force=True)
            out[f'probe_{kind}'] = {'listings': len(r['listings']), 'sources': r['sources']}
    if request.args.get('debug'):
        keys = ('title', 'price_usd', 'year', 'mileage', 'area', 'rooms', 'floor', 'total_floors', 'district', 'raw')
        for kind, q in probes:
            r = live.collect(kind, q)
            kept = live.analyze_car(r['listings'], 2022, 50000, 'Cobalt') if kind == 'car' else live.analyze_house(r['listings'], 'Chilonzor', 3, 75)
            out[f'debug_{kind}'] = {'after_filter': len(kept), 'samples': {
                s: [{k: x.get(k) for k in keys} for x in r['listings'] if x['source'] == s][:3]
                for s in {x['source'] for x in r['listings']}}}
    return jsonify(out)


if __name__ == '__main__': app.run(debug=False)
