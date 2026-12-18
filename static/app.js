(() => {
'use strict';
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const O = NARX.options, REFRESH_SEC = 60;
const fmt = n => Math.round(n).toLocaleString('en-US').replace(/,/g, ' ');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const state = { kind: 'car', last: null, prev: 0, timer: null, left: REFRESH_SEC, busy: false };

/* ---------- toasts / theme ---------- */
function toast(msg, type = '') { const t = document.createElement('div'); t.className = 'toast ' + type; t.textContent = msg; $('#toasts').append(t); setTimeout(() => { t.style.opacity = 0; setTimeout(() => t.remove(), 300); }, 3600); }
$('#themeBtn').onclick = () => { const d = document.documentElement, n = d.dataset.theme === 'dark' ? 'light' : 'dark'; d.dataset.theme = n; try { localStorage.setItem('narx_theme', n); } catch (e) {} if (state.last) drawCharts(state.last); };

/* ---------- selects, chips, sliders ---------- */
function fill(id, vals, cur) { const s = $('#' + id); s.innerHTML = vals.map(v => `<option>${esc(v)}</option>`).join(''); if (cur && vals.includes(cur)) s.value = cur; }
fill('brand', Object.keys(O.brands), 'Chevrolet');
fill('region', O.regions, 'Toshkent'); fill('district', O.districts, 'Chilonzor');
fill('transmission', O.transmissions); fill('body', O.bodies); fill('paint_status', O.paints);
function models() { fill('model_name', O.brands[$('#brand').value] || [], $('#model_name').value); $('#model_name').dispatchEvent(new Event('change')); }
$('#brand').onchange = () => { $('#model_name').innerHTML = ''; models(); }; models();

$$('select[data-chips]').forEach(sel => {
  const box = document.createElement('div'); box.className = 'chips'; sel.after(box); sel.style.display = 'none';
  const draw = () => { box.innerHTML = [...sel.options].map(o => `<button type="button" class="chip ${o.value === sel.value ? 'on' : ''}" data-v="${esc(o.value)}">${esc(o.textContent)}</button>`).join(''); };
  box.onclick = e => { const b = e.target.closest('.chip'); if (!b) return; sel.value = b.dataset.v; sel.dispatchEvent(new Event('change')); };
  sel.addEventListener('change', draw); draw();
});
$$('input[type=range]').forEach(r => {
  const n = $('#' + r.dataset.for), paint = () => r.style.setProperty('--p', ((r.value - r.min) / (r.max - r.min) * 100) + '%');
  r.oninput = () => { n.value = r.value; paint(); }; n.oninput = () => { r.value = n.value; paint(); }; paint();
});

/* ---------- tabs ---------- */
function setKind(k) {
  state.kind = k; stopLive();
  $('#carFields').hidden = k !== 'car'; $('#houseFields').hidden = k !== 'house';
  $('#formTitle').textContent = k === 'car' ? 'Avtomobil parametrlari' : 'Kvartira parametrlari';
  $$('.tab[data-kind]').forEach(t => t.classList.toggle('active', t.dataset.kind === k)); moveInd();
  $('#result').innerHTML = '<div class="empty"><div class="orb"></div><h3>Natija shu yerda chiqadi</h3><p>Parametrlarni kiriting va “Narxni baholash” tugmasini bosing.</p></div>'; state.last = null; state.prev = 0;
}
function moveInd() { const a = $('.tab.active'), i = $('#tabInd'); i.style.width = a.offsetWidth + 'px'; i.style.transform = `translateX(${a.offsetLeft - 5}px)`; }
$$('.tab[data-kind]').forEach(t => t.onclick = () => setKind(t.dataset.kind));
addEventListener('resize', moveInd); document.fonts?.ready.then(moveInd); moveInd();

/* ---------- payload ---------- */
function payload() {
  const sec = $(state.kind === 'car' ? '#carFields' : '#houseFields'); let ok = true;
  const body = { kind: state.kind };
  $$('[name]', sec).forEach(el => { el.classList.remove('bad'); if (el.type === 'number' && (el.value === '' || el.validity.rangeUnderflow || el.validity.rangeOverflow)) { el.classList.add('bad'); ok = false; } body[el.name] = el.value; });
  if (state.kind === 'house' && +body.floor > +body.total_floors) { $('#floor').classList.add('bad'); ok = false; toast('Qavat jami qavatdan katta bo‘lishi mumkin emas', 'err'); }
  else if (!ok) toast('Qizil maydonlarni tekshiring', 'err');
  return ok ? body : null;
}

/* ---------- predict ---------- */
async function predict(refresh = false) {
  if (state.busy) return; const body = payload(); if (!body) return;
  body.refresh = refresh; body.live = $('#liveToggle').checked; state.busy = true;
  const btn = $('#submitBtn'); btn.classList.add('busy'); btn.disabled = true;
  if (!state.last) $('#result').innerHTML = '<div class="skel" style="width:40%"></div><div class="skel" style="height:56px;width:70%"></div><div class="skel"></div><div class="skel" style="height:90px"></div><div class="skel"></div>'; else $('#result').classList.add('dim');
  try {
    const r = await fetch('/api/predict', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const j = await r.json(); if (!j.ok) throw new Error(j.error || 'Xatolik');
    j._body = body; render(j); if (!refresh) saveHist(j); if (j.live) startLive(); else stopLive();
    const p = $('#livePill'); p.classList.add('flash'); setTimeout(() => p.classList.remove('flash'), 900);
  } catch (e) { toast(e.message, 'err'); if (!state.last) $('#result').innerHTML = `<div class="empty"><h3>Hisoblab bo‘lmadi</h3><p>${esc(e.message)}</p></div>`; }
  finally { state.busy = false; btn.classList.remove('busy'); btn.disabled = false; $('#result').classList.remove('dim'); }
}
$('#form').addEventListener('submit', e => { e.preventDefault(); predict(false); });
addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') predict(false); if (e.key === 'Escape') $('#drawer').classList.remove('open'); });

/* ---------- render ---------- */
function countUp(el, from, to, ms = 900) { const t0 = performance.now(); (function f(t) { const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3); el.firstChild.nodeValue = fmt(from + (to - from) * e); if (k < 1) requestAnimationFrame(f); })(t0); }
const BASIS = { 'ml+live': 'ML + JONLI BOZOR', ml: 'FAQAT ML', live: 'FAQAT JONLI BOZOR' }, CONF = { high: 'YUQORI ISHONCH', medium: 'O‘RTACHA ISHONCH', low: 'PAST ISHONCH' };
function render(j) {
  const e = j.estimate, lv = j.live, st = lv?.stats, prev = state.last ? state.prev : 0; state.last = j; state.prev = e.value;
  const body = j._body, title = j.kind === 'car' ? `${body.brand} ${body.model_name} · ${body.year}` : `${body.district} · ${body.rooms} xona · ${body.area} m²`;
  const delta = j.ml && st ? (st.median - j.ml.value) / j.ml.value * 100 : null;
  const vals = [e.low, e.high, e.value, j.ml?.value, st?.median].filter(v => v != null), lo = Math.min(...vals) * .94, hi = Math.max(...vals) * 1.06, pos = v => ((v - lo) / (hi - lo) * 100).toFixed(1);
  $('#result').innerHTML = `
  <div class="r-top"><span class="badge live">${BASIS[e.basis]}</span><span class="badge ${e.confidence}">${CONF[e.confidence]}</span></div>
  <div class="big"><span>0</span><small>USD</small></div>
  <div class="sub">${esc(title)}${delta != null ? ` · jonli bozor ML’dan <b class="delta ${delta >= 0 ? 'up' : 'dn'}">${delta >= 0 ? '+' : ''}${delta.toFixed(1)}%</b>` : ''}</div>
  <div class="rangebar"><div class="fill" style="left:${pos(e.low)}%;width:${pos(e.high) - pos(e.low)}%"></div>
    ${j.ml ? `<div class="mk ml" style="left:${pos(j.ml.value)}%"><em>ML</em></div>` : ''}${st ? `<div class="mk" style="left:${pos(st.median)}%;background:var(--ok)"><em>Bozor</em></div>` : ''}
    <span class="rl" style="left:${pos(e.low)}%;transform:translateX(-50%)">$${fmt(e.low)}</span><span class="rl" style="left:${pos(e.high)}%;transform:translateX(-50%)">$${fmt(e.high)}</span></div>
  <div class="kpis"><div class="kpi"><small>ML BASHORAT</small><b>${j.ml ? '$' + fmt(j.ml.value) : '—'}</b></div><div class="kpi"><small>JONLI MEDIAN</small><b>${st ? '$' + fmt(st.median) : '—'}</b></div><div class="kpi"><small>MOS E’LONLAR</small><b>${st ? st.n : 0}<span style="font-size:11px;color:var(--mut)"> / ${lv?.total_scanned ?? 0}</span></b></div></div>
  ${st ? `<div class="charts"><div class="chart"><small>JONLI NARX TAQSIMOTI</small><canvas id="hist"></canvas></div><div class="chart"><small>MEDIAN DINAMIKASI</small><svg class="spark" id="spark" viewBox="0 0 200 90" preserveAspectRatio="none"></svg></div></div>` : ''}
  ${lv?.items?.length ? `<div class="tbl"><table><thead><tr><th>MANBA</th><th>E’LON</th>${j.kind === 'car' ? '<th>YIL</th><th>KM</th>' : '<th>m²</th><th>$/m²</th>'}<th>NARX</th></tr></thead><tbody>${lv.items.map((x, i) => `<tr class="row" style="animation-delay:${i * 40}ms"><td>${esc(x.source)}</td><td>${x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc((x.title || 'E’lon').slice(0, 34))}</a>` : esc((x.title || '').slice(0, 34))}</td>${j.kind === 'car' ? `<td>${x.year ?? '—'}</td><td>${x.mileage ? fmt(x.mileage) : '—'}</td>` : `<td>${x.area ?? '—'}</td><td>${x.ppm2 ? fmt(x.ppm2) : '—'}</td>`}<td><b>$${fmt(x.price_usd)}</b></td></tr>`).join('')}</tbody></table></div>` : ''}
  ${lv ? `<div style="margin-top:16px">${lv.sources.map(s => `<span class="src-chip ${s.error ? 'err' : s.count ? '' : 'zero'}" title="${esc(s.error || '')}">${esc(s.name)} · ${s.error ? 'xato' : s.count + ' ta'} · ${s.ms} ms</span>`).join('')}</div>` : (NARX.live ? '<p class="disc">Jonli rejim o‘chirilgan — faqat ML natijasi.</p>' : '')}
  ${lv && !st ? '<p class="disc">⚠️ Jonli manbalardan mos e’lon topilmadi — natija faqat ML’ga asoslangan. Manbalar holatini yuqoridagi chiplardan ko‘ring.</p>' : ''}
  <div class="r-foot"><div class="meta">${lv ? `Yangilandi: ${new Date(lv.fetched_at).toLocaleTimeString('uz-UZ')} · 1 USD = ${fmt(lv.fx)} so‘m` : ''}</div>
    <div style="display:flex;gap:8px;align-items:center">${lv ? `<span class="ring"><svg viewBox="0 0 26 26"><circle class="bg-c" cx="13" cy="13" r="10"/><circle class="fg" id="ringFg" cx="13" cy="13" r="10" stroke-dasharray="62.8" stroke-dashoffset="0"/></svg><span id="ringTxt">${REFRESH_SEC}s</span></span><button class="mini" id="refBtn">⟳ Hozir</button>` : ''}<button class="mini" id="copyBtn">⧉ Nusxa</button></div></div>
  <p class="disc">${j.apt_mode === 'aggregate' && j.kind === 'house' ? 'ML qismi tuman/xona/bozor segmenti medianasiga asoslangan (qavat va ta’mir ML’ga kirmaydi). ' : ''}Narxlar e’lon narxi, yakuniy bitim narxi emas. Oraliq — jonli e’lonlarning 25–75% kvartillari (yoki ML xatosi).</p>`;
  countUp($('.big span'), prev, e.value); drawCharts(j);
  $('#refBtn')?.addEventListener('click', () => { state.left = REFRESH_SEC; predict(true); });
  $('#copyBtn')?.addEventListener('click', () => { navigator.clipboard?.writeText(`${title}: ~$${fmt(e.value)} (oraliq $${fmt(e.low)}–$${fmt(e.high)}) — NarxAI`).then(() => toast('Nusxalandi ✓')); });
  const lt = $('#liveText'); $('#livePill').classList.toggle('on', !!lv); lt.textContent = lv ? 'JONLI · ' + new Date(lv.fetched_at).toLocaleTimeString('uz-UZ') : 'Faqat ML rejimi';
}

function drawCharts(j) {
  const lv = j.live, st = lv?.stats; if (!st) return;
  const cs = getComputedStyle(document.documentElement), acc = cs.getPropertyValue('--acc').trim(), acc2 = cs.getPropertyValue('--acc2').trim(), line = cs.getPropertyValue('--line').trim();
  const cv = $('#hist'); if (cv) {
    const dpr = devicePixelRatio || 1, W = cv.clientWidth, H = cv.clientHeight; cv.width = W * dpr; cv.height = H * dpr; const c = cv.getContext('2d'); c.scale(dpr, dpr);
    const p = lv.prices, mn = Math.min(...p), mx = Math.max(...p, mn + 1), B = Math.min(14, Math.max(5, p.length)), bins = Array(B).fill(0);
    p.forEach(v => bins[Math.min(B - 1, Math.floor((v - mn) / (mx - mn) * B))]++); const mb = Math.max(...bins), bw = W / B, x = v => (v - mn) / (mx - mn) * W;
    const g = c.createLinearGradient(0, 0, 0, H); g.addColorStop(0, acc); g.addColorStop(1, acc2);
    bins.forEach((b, i) => { const h = Math.max(2, b / mb * (H - 12)); c.globalAlpha = .9; c.fillStyle = g; c.beginPath(); c.roundRect(i * bw + 2, H - h, bw - 4, h, 4); c.fill(); });
    c.globalAlpha = 1; c.lineWidth = 2; c.strokeStyle = '#14b37d'; c.beginPath(); c.moveTo(x(st.median), 0); c.lineTo(x(st.median), H); c.stroke();
    if (j.ml && j.ml.value >= mn && j.ml.value <= mx) { c.setLineDash([4, 3]); c.strokeStyle = acc2; c.beginPath(); c.moveTo(x(j.ml.value), 0); c.lineTo(x(j.ml.value), H); c.stroke(); c.setLineDash([]); }
  }
  const sp = $('#spark'); if (sp) {
    const h = lv.history.map(a => a[1]);
    if (h.length < 2) sp.innerHTML = '<text x="100" y="48" text-anchor="middle" fill="currentColor" opacity=".5" font-size="9">tarix to‘planmoqda…</text>';
    else { const mn = Math.min(...h), mx = Math.max(...h, mn + 1), pts = h.map((v, i) => `${(i / (h.length - 1) * 190 + 5).toFixed(1)},${(80 - (v - mn) / (mx - mn) * 66).toFixed(1)}`); sp.innerHTML = `<polyline points="${pts.join(' ')}"/><circle cx="${pts.at(-1).split(',')[0]}" cy="${pts.at(-1).split(',')[1]}" r="4"/>`; }
  }
}

/* ---------- live loop ---------- */
function startLive() { stopLive(); state.left = REFRESH_SEC;
  state.timer = setInterval(() => {
    if (document.hidden) return; state.left--; const fg = $('#ringFg'), tx = $('#ringTxt');
    if (fg) fg.style.strokeDashoffset = 62.8 * (1 - state.left / REFRESH_SEC); if (tx) tx.textContent = state.left + 's';
    if (state.left <= 0) { state.left = REFRESH_SEC; predict(true); }
  }, 1000); }
function stopLive() { clearInterval(state.timer); state.timer = null; $('#livePill').classList.remove('on'); }
$('#liveToggle').onchange = e => { if (!e.target.checked) { stopLive(); $('#liveText').textContent = 'Faqat ML rejimi'; } };

/* ---------- history ---------- */
const HK = 'narx_hist';
const loadHist = () => { try { return JSON.parse(localStorage.getItem(HK)) || []; } catch (e) { return []; } };
function saveHist(j) { const b = j._body, label = j.kind === 'car' ? `${b.brand} ${b.model_name} · ${b.year}` : `${b.district} · ${b.rooms} xona · ${b.area} m²`; try { localStorage.setItem(HK, JSON.stringify([{ t: Date.now(), kind: j.kind, label, value: j.estimate.value, body: b }, ...loadHist()].slice(0, 12))); } catch (e) {} }
function drawHist() {
  const h = loadHist(); $('#histList').innerHTML = h.length ? h.map((x, i) => `<button class="h-item" data-i="${i}"><b>$${fmt(x.value)}</b><span>${esc(x.label)}</span><br><small>${new Date(x.t).toLocaleString('uz-UZ')}</small></button>`).join('') : '<p class="note">Hali baholash yo‘q.</p>';
}
$('#histBtn').onclick = () => { drawHist(); $('#drawer').classList.add('open'); };
$('#drawerClose').onclick = () => $('#drawer').classList.remove('open');
$('#histClear').onclick = () => { try { localStorage.removeItem(HK); } catch (e) {} drawHist(); };
$('#histList').onclick = e => {
  const b = e.target.closest('.h-item'); if (!b) return; const x = loadHist()[+b.dataset.i]; if (!x) return;
  setKind(x.kind);
  if (x.kind === 'car') { $('#brand').value = x.body.brand; models(); }
  Object.entries(x.body).forEach(([k, v]) => { const el = $('#' + k); if (el && k !== 'kind') { el.value = v; el.dispatchEvent(new Event('input')); el.dispatchEvent(new Event('change')); } });
  $('#drawer').classList.remove('open'); predict(false);
};

/* ---------- cursor glow + reveal ---------- */
$$('.card').forEach(c => c.addEventListener('pointermove', e => { const r = c.getBoundingClientRect(); c.style.setProperty('--mx', e.clientX - r.left + 'px'); c.style.setProperty('--my', e.clientY - r.top + 'px'); }));
const io = new IntersectionObserver(es => es.forEach(x => x.isIntersecting && (x.target.classList.add('in'), io.unobserve(x.target))), { threshold: .08 });
$$('.reveal').forEach(el => io.observe(el));
})();
