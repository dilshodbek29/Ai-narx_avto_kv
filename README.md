# NarxAI PRO v3 — ML + real-time bozor

Avtomobil (butun O‘zbekiston) va Toshkent kvartiralari uchun narx bashorati. Natija **USD**da.

## Yangi nima?
- **Jonli rejim** (`live.py`): OLX.uz, Avtoelon.uz va Uybor.uz’dan bugungi e’lonlar olinadi, mos keladiganlari filtrlanadi (yil/yurgan masofa, tuman/xona/maydon), chetga chiqqan narxlar IQR bilan tashlanadi.
- **Aralash bashorat**: `baho = (1-w)·ML + w·jonli_median`, `w = min(0.7, n/(n+12))` — e’lon qancha ko‘p topilsa, jonli bozorga shuncha ko‘proq ishonadi. Jonli ma’lumot yo‘q bo‘lsa — faqat ML (va buni interfeys aniq yozadi).
- **Ishonch darajasi** (yuqori/o‘rta/past), narx oralig‘i (jonli e’lonlarning 25–75% kvartillari yoki ML xatosi).
- Har manba mustaqil: biri ishlamasa, qolganlari ishlayveradi; holati interfeysda ko‘rinadi.
- Kesh (`LIVE_TTL`, 120 s), "Hozir yangilash" 30 s dan tez bo‘lmaydi — saytlarga ortiqcha yuk tushmaydi.
- Kurs: CBU (cbu.uz) dan olinadi, ishlamasa `USD_UZS_FALLBACK`.
- **Yangi interfeys** (`static/app.js`, `style.css`): qorong‘i/yorug‘ mavzu, slayderlar, chip-tanlovlar, animatsiyali natija, narx taqsimoti grafigi (canvas), median dinamikasi, har 60 s avtoyangilanish, tarix paneli, Ctrl+Enter.
- Marka/model/hudud ro‘yxati endi o‘qitish datasetidan olinadi.
- `collect_listings.py`: jonli e’lonlardan **individual kvartira datasetini** yig‘adi → 100+ bo‘lgach `train_models.py` qavat/ta’mir/bino turini hisobga oladigan modelni o‘zi o‘qitadi.

## Ishga tushirish (Windows PowerShell)
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python train_models.py
python app.py
```
http://127.0.0.1:5000

## Manbalarni tekshirish (MUHIM)
Saytlar o‘z tuzilishini o‘zgartirishi mumkin. Tekshirish:
```
http://127.0.0.1:5000/api/health?probe=1
```
Har manba uchun nechta e’lon topilgani yoki xato sababi chiqadi. Sozlash (env):
| O‘zgaruvchi | Vazifa |
|---|---|
| `OLX_CAR_CATEGORY`, `OLX_HOUSE_CATEGORY` | OLX kategoriya ID (aniqroq natija; brauzer Network oynasidan toping) |
| `OLX_API`, `UYBOR_URL` | endpoint o‘zgarsa |
| `LIVE_ENABLED=0` | jonli rejimni o‘chirish |
| `LIVE_TTL`, `LIVE_TIMEOUT`, `USD_UZS_FALLBACK` | kesh, timeout, zaxira kurs |

Yangi sayt (masalan Uzum Avto) qo‘shish: `live.py`da `.name` va `.fetch(kind, q, fx)` metodli klass yozib, `SOURCES` ro‘yxatiga qo‘shing — `listing(...)` ro‘yxatini qaytarsa bo‘ldi.

## Individual kvartira modeli
```powershell
python collect_listings.py   # kuniga 1–2 marta; data/tashkent_apartment_listings.csv ga qo‘shadi
python train_models.py       # 100+ qator bo‘lsa individual model o‘qitiladi
```

## Cheklovlar va huquqiy eslatma
- E’lon narxlari — taklif narxi, yakuniy bitim narxi emas.
- Faqat ommaviy sahifalar o‘qiladi; har saytning foydalanish shartlari va `robots.txt` qoidalariga rioya qiling, so‘rovlarni sekin va kam yuboring. Shaxsiy ma’lumot (telefon, ism) olinmaydi/saqlanmaydi.
- Aggregat rejimda qavat va ta’mir ML’ga kirmaydi (interfeys buni yozib turadi).

## Testlar
`python -m pytest -q tests`

## Render
Build: `pip install -r requirements.txt && python train_models.py` · Start: `gunicorn app:app --threads 4 --timeout 60`
