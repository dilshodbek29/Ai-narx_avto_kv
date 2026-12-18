import json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import live, app as A

class FakeCar:
    name = 'Fake'
    def fetch(self, kind, q, fx):
        if kind != 'car': return []
        return [live.listing('Fake', 'Chevrolet Cobalt', f'http://x/{i}', 10500 + i * 150, year=2022, mileage=40000 + i * 2000) for i in range(12)] + \
               [live.listing('Fake', 'Cobalt чехол', 'http://x/bad', 900, year=2022, needs_match=True)]
class FakeHouse:
    name = 'FakeH'
    def fetch(self, kind, q, fx):
        if kind != 'house': return []
        return [live.listing('FakeH', 'Chilonzor 3 xona', f'http://h/{i}', 70000 + i * 1500, area=72 + i % 5, rooms=3, district='Chilonzor') for i in range(10)] + \
               [live.listing('FakeH', 'Chilonzor ijara', 'http://h/rent', 300, area=70, rooms=3, district='Chilonzor')]
class Boom:
    name = 'Boom'
    def fetch(self, *a): raise RuntimeError('403')

def setup_module(_):
    live.SOURCES[:] = [FakeCar(), FakeHouse(), Boom()]; live._cache.clear(); A.car_model = None

def test_car_live_only_and_source_failure_isolated():
    c = A.app.test_client()
    j = c.post('/api/predict', json={'kind': 'car', 'brand': 'Chevrolet', 'model_name': 'Cobalt', 'year': 2022, 'mileage': 50000, 'engine': 1.5}).get_json()
    assert j['ok'] and j['estimate']['basis'] == 'live' and j['live']['stats']['n'] == 12
    assert 10000 < j['estimate']['value'] < 13000
    assert any(s['name'] == 'Boom' and s['error'] for s in j['live']['sources'])

def test_house_filters_rent_and_scales_to_area():
    c = A.app.test_client()
    j = c.post('/api/predict', json={'kind': 'house', 'district': 'Chilonzor', 'rooms': 3, 'area': 75, 'floor': 3, 'total_floors': 9}).get_json()
    assert j['ok'] and j['live']['stats']['n'] == 10 and 60000 < j['estimate']['value'] < 95000

def test_validation_errors():
    c = A.app.test_client()
    r = c.post('/api/predict', json={'kind': 'house', 'district': 'Chilonzor', 'rooms': 3, 'area': 75, 'floor': 12, 'total_floors': 9})
    assert r.status_code == 400

def test_index_renders():
    assert A.app.test_client().get('/').status_code == 200
