# NarxAI data provenance and schemas

## Automobile listings
`avtoelon-car-prices-raw.csv` is downloaded by `train_models.py` from the public Hugging Face dataset `Mehriddin1997/uzbekistan-car-prices`, sourced from Avtoelon.uz. It contains asking prices, not confirmed transaction prices. `real_cars_clean.csv` is generated during training and includes USD price, year, mileage, engine capacity, brand, model, transmission, body, region and paint condition.

Dataset page: https://huggingface.co/datasets/Mehriddin1997/uzbekistan-car-prices
Source marketplace: https://avtoelon.uz

## Tashkent apartment market aggregates
`uyscan_districts_latest.csv` is downloaded from the public UyScan open-data page. It aggregates listing asking prices from OLX.uz and uybor.uz by district, room count and market type. The published data is aggregate-only, not individual apartment records. The aggregate model predicts a segment median USD/m² and must not be described as a full individual-apartment valuation model.

UyScan data page: https://www.uyscan.uz/uz/malumotlar/
Licence: CC BY 4.0. Attribution: UyScan, uyscan.uz. Always show the data snapshot date.

## Optional individual apartment training data
To train the true individual-apartment model, place `tashkent_apartment_listings.csv` here with at least 100 deduplicated Tashkent sale listings and columns:

`district,rooms,area,floor,total_floors,condition,building_type,price_usd`

Optional columns may include `market_type,latitude,longitude,building_year,source,listing_url,observed_at`.
Only use listings collected under the source website's terms, with personal data excluded. Do not invent or synthetically fill prices/features. The trainer switches to the individual model only when this file is present and valid.
