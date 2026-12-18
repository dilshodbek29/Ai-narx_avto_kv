"""Jonli e'lonlardan individual kvartira datasetini yig'adi (data/tashkent_apartment_listings.csv).

Har ishga tushirishda yangi e'lonlar qo'shiladi (listing_url bo'yicha takrorlar olib tashlanadi).
100+ qator yig'ilgach `python train_models.py` individual-kvartira modelini (qavat, ta'mir, bino turi
bilan) avtomatik o'qitadi. Faqat ommaviy ma'lumot olinadi; shaxsiy ma'lumot saqlanmaydi.
Foydalanish: python collect_listings.py            (har kuni 1-2 marta yetarli)
"""
import time, sys
from pathlib import Path
import pandas as pd
import live

OUT = Path(__file__).parent / 'data' / 'tashkent_apartment_listings.csv'
DISTRICTS = ['Chilonzor', 'Yunusobod', 'Mirzo Ulug‘bek', 'Yakkasaroy', 'Sergeli', 'Olmazor', 'Uchtepa', 'Yashnobod', 'Mirobod', 'Shayxontohur', 'Bektemir']
COLS = ['district', 'rooms', 'area', 'floor', 'total_floors', 'condition', 'building_type', 'price_usd', 'market_type', 'source', 'listing_url', 'observed_at']

def main():
    old = pd.read_csv(OUT) if OUT.exists() and OUT.stat().st_size > 50 else pd.DataFrame(columns=COLS)
    rows, fx = [], live.usd_uzs()
    for d in DISTRICTS:
        for rooms in (1, 2, 3, 4):
            q = {'district': d, 'rooms': rooms, 'query': f'{d} {rooms} xonali kvartira'}
            res = live.collect('house', q, fx, force=True)
            for r in live.analyze_house(res['listings'], d, rooms, 70) + live.analyze_house(res['listings'], d, rooms, 100):
                rows.append({'district': d, 'rooms': rooms, 'area': r['area'], 'floor': r.get('floor'), 'total_floors': r.get('total_floors'),
                             'condition': 'Noma’lum', 'building_type': 'Noma’lum', 'price_usd': round(r['price_usd']), 'market_type': 'all',
                             'source': r['source'], 'listing_url': r['url'], 'observed_at': res['fetched_at']})
            print(f'{d} / {rooms} xona: {sum(s["count"] for s in res["sources"])} e’lon ko‘rildi', flush=True); time.sleep(1.5)  # odob: sekin so'rov
    df = pd.concat([old, pd.DataFrame(rows, columns=COLS)]).drop_duplicates(subset=['listing_url'], keep='last')
    df.to_csv(OUT, index=False); print(f'Jami: {len(df)} ta e’lon → {OUT}. (Modelni o‘qitish uchun kamida 100 kerak.)')

if __name__ == '__main__': sys.exit(main())
