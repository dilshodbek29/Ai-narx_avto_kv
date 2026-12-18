"""Train NarxAI models from real listing/market data only.

Car data: Avtoelon-derived public dataset on Hugging Face.
Apartment data: UyScan public Tashkent district/room/market aggregates.
For an individual-apartment model, provide data/tashkent_apartment_listings.csv
with the schema documented in data/README.md. The aggregate model is explicitly
labelled as a market-segment benchmark, not an individual-property model.
"""
from __future__ import annotations
import json, re, sys, time
from pathlib import Path
from datetime import datetime, timezone
import requests
import numpy as np
import pandas as pd
import joblib
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder
from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor, ExtraTreesRegressor, RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).parent
DATA = ROOT / 'data'; MODELS = ROOT / 'models'
DATA.mkdir(exist_ok=True); MODELS.mkdir(exist_ok=True)
CAR_URL = 'https://huggingface.co/datasets/Mehriddin1997/uzbekistan-car-prices/resolve/170a7372b72ad41fefeed908e3367c39a661b599/avtoelon-car-prices-raw.csv?download=true'
UYSCAN_PAGE = 'https://www.uyscan.uz/uz/malumotlar/'


def download(url: str, path: Path):
    r = requests.get(url, timeout=90, headers={'User-Agent':'NarxAI-Research/1.0'})
    r.raise_for_status()
    if len(r.content) < 100:
        raise RuntimeError(f'Download juda kichik: {url}')
    path.write_bytes(r.content)


def get_uyscan_csv() -> Path:
    dest = DATA / 'uyscan_districts_latest.csv'
    if dest.exists() and dest.stat().st_size > 1000:
        return dest
    from bs4 import BeautifulSoup
    page = requests.get(UYSCAN_PAGE, timeout=45, headers={'User-Agent':'Mozilla/5.0'})
    page.raise_for_status()
    soup = BeautifulSoup(page.text, 'html.parser')
    href = None
    for a in soup.find_all('a', href=True):
        if 'uyscan-districts-latest.csv' in a['href']:
            href = requests.compat.urljoin(UYSCAN_PAGE, a['href']); break
    if not href:
        raise RuntimeError('UyScan sahifasida CSV yuklab olish havolasi topilmadi.')
    download(href, dest)
    return dest


def parse_num(x):
    if pd.isna(x): return np.nan
    s = str(x).replace('\u00a0',' ').replace(' ', '').replace(',', '.')
    m = re.search(r'-?\d+(?:\.\d+)?', s)
    return float(m.group()) if m else np.nan


def normalize_cars(path: Path) -> pd.DataFrame:
    raw = pd.read_csv(path, low_memory=False)
    # Dataset contains mixed schema fragments; retain the Avtoelon raw listing schema.
    if 'price_value' not in raw.columns:
        raise RuntimeError('Avtoelon datasetida price_value ustuni yo‘q.')
    df = pd.DataFrame()
    df['price_usd'] = pd.to_numeric(raw['price_value'], errors='coerce')
    cur = raw.get('price_currency', pd.Series('USD', index=raw.index)).astype(str).str.upper()
    df = df[cur.str.contains(r'USD|У\.Е|УЕ|\$', regex=True, na=False)].copy()
    df['price_usd'] = pd.to_numeric(raw.loc[df.index, 'price_value'], errors='coerce')
    df['scraped_at'] = raw.loc[df.index].get('scraped_at', pd.Series(index=df.index,dtype=object))
    df['year'] = pd.to_numeric(raw.loc[df.index].get('param_yili', raw.loc[df.index].get('year')), errors='coerce')
    if 'year' in raw.columns:
        df['year'] = df['year'].fillna(pd.to_numeric(raw.loc[df.index,'year'],errors='coerce'))
    df['mileage'] = raw.loc[df.index].get('param_yurgani', pd.Series(index=df.index,dtype=object)).map(parse_num)
    df['engine'] = raw.loc[df.index].get('param_dvigatel_hajmi_l', pd.Series(index=df.index,dtype=object)).map(parse_num)
    df['brand'] = raw.loc[df.index].get('brand', pd.Series('Noma’lum',index=df.index)).fillna('Noma’lum').astype(str).str.strip()
    df['model'] = raw.loc[df.index].get('model', pd.Series('Noma’lum',index=df.index)).fillna('Noma’lum').astype(str).str.strip()
    df['transmission'] = raw.loc[df.index].get('param_uzatish_qutisi', pd.Series('Noma’lum',index=df.index)).fillna('Noma’lum').astype(str)
    df['body'] = raw.loc[df.index].get('param_kuzov', pd.Series('Noma’lum',index=df.index)).fillna('Noma’lum').astype(str)
    df['region'] = raw.loc[df.index].get('param_shahar', pd.Series('Noma’lum',index=df.index)).fillna('Noma’lum').astype(str)
    df['paint_status'] = raw.loc[df.index].get('param_kraska_holati', pd.Series('Noma’lum',index=df.index)).fillna('Noma’lum').astype(str)
    defect_raw = raw.loc[df.index].get('param_kami_bor', pd.Series('Noma’lum',index=df.index)).fillna('Noma’lum').astype(str).str.lower()
    df['defect_status'] = defect_raw.map({'ha':'Kamchiligi bor','yo‘q':'Kamchiligi yo‘q',"yo'q":'Kamchiligi yo‘q','нет':'Kamchiligi yo‘q','да':'Kamchiligi bor'}).fillna('Noma’lum')
    df = df.replace([np.inf,-np.inf],np.nan)
    df = df.dropna(subset=['price_usd','year','mileage'])
    df = df[(df.price_usd.between(500,1_000_000)) & (df.year.between(1980,2026)) & (df.mileage.between(0,1_500_000))]
    df = df.drop_duplicates(subset=['brand','model','year','mileage','price_usd'])
    if len(df) < 100:
        raise RuntimeError(f'Avtoelon datasetidan yetarli toza yozuv chiqmadi: {len(df)}')
    return df


def train_regressor(df, target, numeric, categorical, outpath, model_type='car'):
    X = df[numeric + categorical].copy(); y = df[target].astype(float)
    X_train, X_test, y_train, y_test = train_test_split(X,y,test_size=.2,random_state=42)
    num_pipe = Pipeline([('imputer',SimpleImputer(strategy='median'))])
    cat_pipe = Pipeline([('imputer',SimpleImputer(strategy='most_frequent')),('onehot',OneHotEncoder(handle_unknown='ignore'))])
    prep = ColumnTransformer([('num',num_pipe,numeric),('cat',cat_pipe,categorical)])
    model = ExtraTreesRegressor(n_estimators=350,min_samples_leaf=2,max_features=0.9,n_jobs=-1,random_state=42)
    pipe = Pipeline([('prep',prep),('model',model)])
    pipe.fit(X_train,y_train)
    pred = pipe.predict(X_test)
    metrics = {'r2':float(r2_score(y_test,pred)),'mae':float(mean_absolute_error(y_test,pred)),
               'rmse':float(mean_squared_error(y_test,pred)**.5),'train_rows':int(len(X_train)),
               'test_rows':int(len(X_test)),'features':numeric+categorical}
    joblib.dump(pipe,outpath)
    return metrics


def normalize_uyscan(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    needed = {'district_uz','rooms','market','median_usd_per_m2','median_area_m2'}
    if not needed.issubset(df.columns):
        raise RuntimeError(f'UyScan CSV ustunlari mos emas: {sorted(needed-set(df.columns))}')
    df = df[(df['scope'] != 'city') & (df['rooms'].astype(str) != 'all')].copy()
    df['district'] = df['district_uz'].fillna('Noma’lum').astype(str)
    df['rooms_num'] = df['rooms'].astype(str).str.replace('+','',regex=False).map(parse_num)
    df['market'] = df['market'].map({'new':'Yangi qurilish','secondary':'Ikkilamchi bozor'}).fillna(df['market'].astype(str))
    df['median_usd_per_m2'] = pd.to_numeric(df['median_usd_per_m2'],errors='coerce')
    df['median_area_m2'] = pd.to_numeric(df['median_area_m2'],errors='coerce')
    df = df.dropna(subset=['median_usd_per_m2','median_area_m2','rooms_num'])
    df = df[(df.median_usd_per_m2>100)&(df.median_usd_per_m2<15000)&(df.median_area_m2>10)]
    if len(df)<30: raise RuntimeError(f'UyScan agregat ma’lumotlari yetarli emas: {len(df)}')
    return df


def main():
    car_path = DATA/'avtoelon-car-prices-raw.csv'
    if not car_path.exists(): download(CAR_URL,car_path)
    cars = normalize_cars(car_path)
    cars.to_csv(DATA/'real_cars_clean.csv',index=False)
    car_metrics = train_regressor(cars,'price_usd',['year','mileage','engine'],
      ['brand','model','transmission','body','region','paint_status','defect_status'],MODELS/'car_price_model.joblib')

    apt_file = DATA/'tashkent_apartment_listings.csv'
    if apt_file.exists() and len(pd.read_csv(apt_file)) >= 100:
        apt = pd.read_csv(apt_file)
        required={'district','rooms','area','floor','total_floors','condition','building_type','price_usd'}
        if not required.issubset(apt.columns): raise RuntimeError(f'Individual kvartira CSV sxemasi noto‘g‘ri: {sorted(required-set(apt.columns))}')
        apt['usd_per_m2']=pd.to_numeric(apt.price_usd,errors='coerce')/pd.to_numeric(apt.area,errors='coerce')
        apt=apt[(apt.district.notna()) & apt.usd_per_m2.between(100,15000) & pd.to_numeric(apt.area,errors='coerce').between(15,1000)]
        if len(apt) >= 100:
            apt_metrics=train_regressor(apt,'price_usd',['rooms','area','floor','total_floors'],
              ['district','condition','building_type'],MODELS/'house_price_model.joblib')
            apt_mode='individual_listings'
            apt.to_csv(DATA/'real_tashkent_apartments_clean.csv',index=False)
        else:
            apt_path=get_uyscan_csv(); apt=normalize_uyscan(apt_path)
            apt.to_csv(DATA/'uyscan_market_clean.csv',index=False)
            apt_metrics=train_regressor(apt,'median_usd_per_m2',['rooms_num','median_area_m2'],
              ['district','market'],MODELS/'house_market_model.joblib')
            apt_mode='market_segment_aggregate'
    else:
        apt_path=get_uyscan_csv(); apt=normalize_uyscan(apt_path)
        apt.to_csv(DATA/'uyscan_market_clean.csv',index=False)
        apt_metrics=train_regressor(apt,'median_usd_per_m2',['rooms_num','median_area_m2'],
          ['district','market'],MODELS/'house_market_model.joblib')
        apt_mode='market_segment_aggregate'

    meta={'trained_at_utc':datetime.now(timezone.utc).isoformat(),'currency':'USD',
      'car':{'algorithm':'ExtraTreesRegressor','source':'Avtoelon.uz dataset via Hugging Face','rows':int(len(cars)),'data_through':str(pd.to_datetime(cars['scraped_at'],errors='coerce').max().date()) if cars['scraped_at'].notna().any() else 'unknown',**car_metrics},
      'apartment':{'algorithm':'ExtraTreesRegressor','source':'UyScan (OLX.uz + uybor.uz asking-price aggregates)','mode':apt_mode,'rows':int(len(apt)),'data_through':str(pd.to_datetime(apt['date'],errors='coerce').max().date()) if 'date' in apt.columns else 'provided listing file',**apt_metrics,
        'limitations':('Individual listing model: floor/condition/building features included.' if apt_mode=='individual_listings' else 'Aggregate district/rooms/market model only. It predicts segment median USD/m²; floor and repair condition are not represented in the source data and are not used by the model.')}}
    (MODELS/'metrics.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(meta,ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
