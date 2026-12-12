
const $ = id => document.getElementById(id);
bindLabels();
const token = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const map = L.map('map', { crs:trackMapCRS, zoomControl:false, minZoom:1, maxZoom:19, zoomSnap:.25,
  zoomDelta:.75, wheelDebounceTime:32, wheelPxPerZoomLevel:60, inertiaMaxSpeed:1400 });
map.setView(amapProjection ? [39.9042,116.4074] : [22,0], amapProjection ? 12 : 2);
map.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');
L.control.zoom({ position:'bottomright' }).addTo(map);
initTiles(map);
const segmentLayer = L.layerGroup().addTo(map);
let trackLine = null, marker = null, startMarker = null, endMarker = null;
let curState = 'idle', hasTrack = false, restoring = false, detecting = false;
let drawing = false, drawnPts = [], drawnLine = null, drawnDots = [];
let mode = 'speed', cfgDefaults = { speed:3, scale:2 };
let scriptOn = false, legs = [], sourceM = 0, picking = false;
let sourceBusy = false, fitPreview = true, scriptReady = false, pickSeq = 0, pickPending = false;
let libId = null, librarySeq = 0, library = [];

const LOG_MAX = 500; let logBuf = [], logRaf = 0;
function classify(line){
  if (/^error/i.test(line)) return 'l-err';
  if (/^warning/i.test(line)) return 'l-warn';
  if (/set location to/i.test(line)) return 'l-coord';
  return '';
}
function log(line){
  logBuf.push(line);
  if (logRaf) return;
  logRaf = requestAnimationFrame(() => {
    logRaf = 0;
    const el = $('log');
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
    const frag = document.createDocumentFragment();
    for (const l of logBuf){
      const d = document.createElement('div'), c = classify(l);
      if (c) d.className = c;
      d.dataset.line=l; d.textContent=logText(l); frag.appendChild(d);
    }
    logBuf = [];
    el.appendChild(frag);
    while (el.childElementCount > LOG_MAX) el.removeChild(el.firstElementChild);
    if ($('log-scroll').checked && nearBottom) el.scrollTop = el.scrollHeight;
  });
}
function fmtSize(n){ return n < 1024 ? n + ' B' : n < 1048576 ? (n/1024).toFixed(1) + ' KB' : (n/1048576).toFixed(1) + ' MB'; }

const errorsByMessage = {
  'only .gpx / .kml / .geojson / .json files are supported':'ui.choose.a.gpx.kml.geojson',
  'empty file':'ui.this.file.is.empty.choose',
  'invalid track file':'ui.check.the.file.format.and',
  'source changed; reopen track':'ui.another.tab.changed.the.track',
  'invalid repeat count':'ui.enter.a.positive.whole.number',
  'speed, scale and duration must be positive finite numbers':'ui.speed.rate.and.time.limit',
  'selected playback exceeds the point limit':'ui.over.one.million.samples.increase',
  'invalid playback timestamps':'ui.check.timestamps.or.reduce.repeats',
  'valid scale and recorded timestamps required':'ui.rate.requires.timestamps.on.every',
  'error: track has zero length':'ui.all.points.overlap.choose.another',
  'Failed to fetch':'ui.request.interrupted.check.the.local',
  'no track uploaded yet':'ui.import.or.draw.a.track',
  'already playing':'ui.stop.the.current.session.first',
  'not playing':'ui.no.active.session',
  'draw at least 2 points on the map first':'ui.draw.at.least.two.points'
};
function errorMessage(e){
  const raw = (e && e.message) || String(e);
  const leg = raw.match(/^error: leg (\d+) /);
  let msg = Object.hasOwn(errorsByMessage,raw) ? t(errorsByMessage[raw]) :
    (messages[e.code] ? t(e.code) : raw);
  if (/^track .* (missing|not found|has invalid|source file)/.test(raw)) msg=t('library.missing');
  if (/^unknown preset/.test(raw)) msg=t('ui.this.speed.preset.has.changed');
  if (/^(Traceback|\[WinError|\[Errno)/.test(raw)) msg=t('error.storage');
  if (leg) msg = t('segment.invalid',{n:leg[1]});
  if (/^error: device .* not found/.test(raw)) msg=t('ui.device.disconnected.waiting.to.reconnect');
  if (raw.startsWith('error: iPhone connection')) msg = t('ui.connection.or.stop.failed.check');
  return msg;
}
function handleError(e){
  const raw=e.message||String(e), msg=errorMessage(e);
  if (raw === 'source changed; reopen track' && hasTrack) resetTrack();
  if ($('track-dialog').open){ $('track-feedback').textContent = msg; return; }
  if (raw.startsWith('error: iPhone connection')){
    $('connection-error')?.remove();
    callout(msg,'err').id = 'connection-error';
  } else toast(msg, 'err');
}
function toast(msg, kind, action){
  const root = $('toast-root');
  const container=document.querySelector('dialog[open]') || document.body;
  if(root.parentNode!==container)container.append(root);
  while (root.childElementCount >= 3) root.removeChild(root.firstElementChild);
  const el = document.createElement('div');
  el.className = 'toast';
  el.setAttribute('role', kind === 'err' ? 'alert' : 'status');
  const tm = document.createElement('span'); tm.className = 'tm'; tm.textContent = msg; el.appendChild(tm);
  const timer = setTimeout(dismiss, 4000);
  function dismiss(){ clearTimeout(timer); el.classList.add('out'); setTimeout(() => el.remove(), 200); }
  if (action){
    const b = document.createElement('button'); b.textContent = action.label;
    b.onclick = () => { dismiss(); action.fn(); }; el.appendChild(b);
  }
  const x = document.createElement('button'); icon(x,'close'); x.setAttribute('aria-label', t('ui.dismiss'));
  x.onclick = dismiss; el.appendChild(x);
  root.appendChild(el);
}
function callout(msg, kind, cta){
  const root = $('callout-root');
  const transient = root.querySelectorAll('.callout:not(#ctx-callout)');
  if (transient.length >= 2) transient[0].remove();
  const k = kind || 'info';
  const el = document.createElement('div'); el.className = 'callout ' + k;
  const cb = document.createElement('div'); cb.className = 'cb'; cb.textContent = msg;
  el.append(cb);
  if (cta){
    const ca = document.createElement('div'); ca.className = 'ca';
    const b = document.createElement('button'); b.textContent = cta.label; b.onclick = cta.fn;
    ca.appendChild(b); cb.appendChild(ca);
  }
  const x = document.createElement('button'); x.className = 'icon ghost cx'; x.textContent = '×';
  x.setAttribute('aria-label', t('ui.close')); x.onclick = () => el.remove(); el.appendChild(x);
  root.appendChild(el);
  return el;
}
function clearCallout(){ $('callout-root').querySelectorAll('.callout:not(#ctx-callout)').forEach(el => el.remove()); }
async function busy(btn, fn){
  const was = btn.disabled;
  btn.disabled = true; btn.setAttribute('aria-busy', 'true');
  try { return await fn(); }
  finally {
    btn.removeAttribute('aria-busy');
    // 状态按钮的 disabled 由 syncButtons 裁决，回填旧值会覆盖播放锁
    if (['play','pause','stop','clear','refresh','lib-save','lib-update'].includes(btn.id)) syncButtons();
    else btn.disabled = was;
  }
}
async function copyText(text){
  if (navigator.clipboard && window.isSecureContext){
    try { await navigator.clipboard.writeText(text); return; } catch(_){ /* 未聚焦/被拒时退回 execCommand */ }
  }
  const ta = document.createElement('textarea');
  ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
  (document.querySelector('dialog[open]') || document.body).appendChild(ta); ta.focus(); ta.select();
  const ok = document.execCommand('copy'); ta.remove();
  if (!ok) throw new Error('copy failed');
}
let tipEl = null, tipTimer = 0;
function hideTip(){ clearTimeout(tipTimer); if (tipEl){ tipEl.remove(); tipEl = null; } }
function showTip(target){
  const text = target.getAttribute('data-tip');
  hideTip();
  if (!text) return;
  tipEl = document.createElement('div'); tipEl.className = 'tip'; tipEl.textContent = text;
  document.body.appendChild(tipEl);
  const r = target.getBoundingClientRect(), tw = tipEl.offsetWidth, th = tipEl.offsetHeight;
  tipEl.style.left = Math.min(Math.max(8, r.left + r.width / 2 - tw / 2), innerWidth - tw - 8) + 'px';
  tipEl.style.top = (r.top - th - 6 < 8 ? r.bottom + 6 : r.top - th - 6) + 'px';
}
function tipTarget(e){ return e.target instanceof Element ? e.target.closest('[data-tip]') : null; }
document.addEventListener('mouseover', e => { const t = tipTarget(e); if (!t) return; clearTimeout(tipTimer); tipTimer = setTimeout(() => showTip(t), 400); });
document.addEventListener('mouseout', e => { if (tipTarget(e)) hideTip(); });
document.addEventListener('focusin', e => { const t = tipTarget(e); if (t) showTip(t); });
document.addEventListener('focusout', hideTip);
window.addEventListener('scroll', hideTip, true);

function stateNames(){return { idle:t('ui.ready'), playing:t('ui.playing'), paused:t('ui.paused'), starting:t('ui.starting'),
  holding:t('ui.holding.endpoint'), error:t('ui.status.unknown'), detecting:t('ui.scanning'), restoring:t('ui.sending'), stopping:t('ui.stopping') };}
const CHIP_PLAIN = ['idle','detecting','restoring','starting'];
function chipState(){
  if (!connected) return recovering ? 'error' : 'detecting';
  if (restoring) return 'restoring';
  if (starting || (curState === 'playing' && !live)) return 'starting';
  if (detecting && curState === 'idle') return 'detecting';
  return curState === 'playing' && live.index === live.count ? 'holding' : curState;
}
function renderChip(){
  const s = chipState(), text = stateNames()[s] || s;
  if ($('status').textContent === text) return;
  $('chip').className = 'chip' + (CHIP_PLAIN.includes(s) ? '' : ' ' + s);
  $('status').textContent = text;
  $('sr-status').textContent = text;
}
function syncButtons(){
  renderClearStatus();
  const active = playbackActive(), editingLocked = active || starting;
  const dev = !!$('device').value, lock = restoring || detecting || wifiBusy() || !connected || starting;
  const invalidScript = scriptOn && !scriptReady;
  const invalid = !$('validation').hidden || !previewSummary || invalidScript;
  $('play').hidden = active;
  const playLabel = $('clip-panel').open ? t('ui.play.full.track') : t('ui.play');
  if ($('play').textContent !== playLabel){
    $('play').textContent = playLabel;
    icon($('play'),'play');
  }
  $('pause').hidden = !active;
  $('play').disabled = active || lock || !!clipMove || !hasTrack || !dev || sourceBusy || invalid ||
    drawing || picking || !!clipPick || clipWorking;
  $('editor').inert = editingLocked;
  $('editor').classList.toggle('locked',editingLocked);
  $('device').disabled = active || lock;
  $('script-on').disabled = $('script-toggle').disabled = !hasTrack || editingLocked;
  $('recover').disabled = editingLocked || sourceBusy || !draftRecord?.valid;
  $('lib-save').hidden = !hasTrack;
  $('recent').hidden = hasTrack || !recentTrack || editingLocked;
  $('add-leg').disabled = !hasTrack || sourceBusy;
  syncMenus();
  $('fit').disabled = !trackLine && !sessionLine;
  $('draw').disabled = editingLocked || sourceBusy;
  $('open-library').disabled = editingLocked || sourceBusy;
  $('play').setAttribute('data-tip', !dev ? t('ui.connect.an.iphone.first') : !hasTrack ? t('ui.choose.or.draw.a.track') :
    invalid ? t('ui.complete.a.valid.preview.first') : drawing || picking || clipPick ? t('ui.finish.editing.on.the.map') : t('ui.play.alt.p'));
  $('pause').disabled = !active || !live || curState === 'stopping' || lock || $('pause').hasAttribute('aria-busy');
  $('pause').setAttribute('data-tip', active ? (curState === 'paused' ? t('ui.resume.alt.p') : t('ui.pause.alt.p')) : t('ui.start.playback.to.pause'));
  syncClearButtons(active, lock, dev);
  $('refresh').disabled = discovering || detecting || active || starting || restoring || wifiBusy();
  syncWifiButtons(active || lock);
  $('lib-save').disabled = !hasTrack || sourceBusy || (invalidScript && legs.length > 0) || $('lib-save').hasAttribute('aria-busy');
  $('lib-update').disabled = $('lib-save').disabled || $('lib-update').hasAttribute('aria-busy');
  $('lib-update').hidden = !libId || !library.some(t=>t.id===libId);
  $('leg-pick').disabled = !hasTrack || sourceBusy;
  $('leg-end').disabled = !hasTrack || sourceBusy || sourceM <= cursorM();
  $('choose-track').disabled = sourceBusy || editingLocked;
  $('empty-upload').disabled = $('empty-draw').disabled = sourceBusy || editingLocked;
  syncClipButtons();
}
function setStatus(s){
  curState = s;
  $('pause').textContent = s === 'paused' ? t('ui.resume') : t('ui.pause');
  icon($('pause'),s === 'paused' ? 'play' : 'pause');
  renderProgress();
  // 结束时只能确认模拟会话已退出，不能推断设备当前定位。
  $('map-wrap').classList.toggle('in-session', playbackActive());
  if (s === 'idle' && marker){ map.removeLayer(marker); marker = null; dotState = ''; }
  syncDot();
  renderClearStatus();
  syncButtons();
  renderChip();
}
function renderContext(){ syncButtons(); }
function params(){
  const p = { source_id:sourceId, repeat: $('repeat').value || 1, from_gcj02: $('gcj').checked ? 1 : 0, map_crs:'wgs84' };
  if (scriptOn && legs.length){
    p.script = legs;
  } else {
    const preset = $('preset').value;
    if (preset && preset !== '__custom') p.preset = preset;
    else if ($('speed').value) p.speed = $('speed').value;
    else if ($('scale').value) p.scale = $('scale').value;
  }
  if ($('duration').value) p.duration = $('duration').value;
  if ($('device').value) p.udid = $('device').value;
  return p;
}
async function api(path, opts){
  const r = await fetch(path, opts);
  const text = await r.text();
  let j;
  try { j = JSON.parse(text); } catch(_){ throw new Error(t('ui.service.error.http.v0',{v0:r.status})); }
  if (j.error) throw Object.assign(new Error(j.error),{code:j.code});
  return j;
}

async function loadConfig(){
  try {
    const c = await api('/api/config');
    const sel = $('preset'); sel.innerHTML = '';
    for (const p of c.presets){ const o=document.createElement('option'); o.value=p.label; o.dataset.kmh=p.kmh; o.textContent=`${p.label} (${p.kmh} km/h)`; sel.appendChild(o); }
    const o=document.createElement('option'); o.value='__custom'; o.textContent=t('ui.custom'); sel.appendChild(o);
    cfgDefaults = { speed:c.default_speed_mps, scale:c.default_scale };
    $('speed').value = c.default_speed_mps; $('scale').value = c.default_scale; $('repeat').value = c.default_repeat;
    translatePresets(); syncPreset(); checkInputs(); syncButtons();
  } catch(e){ handleError(e); }
}
function syncPreset(){
  const sel = $('preset');
  const custom = sel.value === '__custom' || !sel.options.length;
  const off = scriptOn;
  $('uniform-speed').hidden = off;
  $('script-speed').hidden = !off;
  $('custom-speed').hidden = !custom;
  ['seg-speed','seg-scale','speed','scale'].forEach(id => $(id).disabled = !custom || off);
  sel.disabled = off;
  if (!custom){ $('speed').value = ''; $('scale').value = ''; return; }
  const f = mode === 'speed' ? 'speed' : 'scale';
  if (!$(f).value) $(f).value = cfgDefaults[f];
}
function setMode(m){
  mode = m;
  const sp = m === 'speed';
  $('seg-speed').setAttribute('aria-pressed', String(sp));
  $('seg-scale').setAttribute('aria-pressed', String(!sp));
  $('speed').hidden = !sp; $('speed-unit').hidden = !sp;
  $('scale').hidden = sp; $('scale-unit').hidden = sp;
  if (sp) $('scale').value = ''; else $('speed').value = '';
  syncPreset();
  preview();
}
function restyleLayers(){
  if (trackLine) trackLine.setStyle(sourceStyle());
  segmentLayer.eachLayer(layer => layer.setStyle({ color:token(layer.options.colorToken) }));
  if (sessionLine) sessionLine.setStyle({ color:token('--accent') });
  clipLayer.eachLayer(layer=>layer.setStyle({color:token('--draw')}));
  if (drawnLine) drawnLine.setStyle({ color:token('--draw') });
  drawnDots.forEach(d => d.setStyle({ color:token('--bg-page'), fillColor:token('--draw') }));
}
function cursorM(){ let c = 0; for (const l of legs) if (l.type === 'move') c = l.to_m; return c; }
function legHint(){
  $('script-hint').textContent = picking?t('ui.pick.an.endpoint.on.the'):legs.length?'':t('ui.add.a.move.or.stop');
}
function numField(id, value, step, max, unit, onset){
  const wrap = document.createElement('span'); wrap.className = 'leg-f';
  const inp = document.createElement('input');
  inp.type = 'number'; inp.id = id; inp.step = step; inp.min = 0; inp.max = max;
  // Keep full precision in the model so a rounded endpoint cannot exceed the route.
  const display = v => step === 'any' ? Number(v.toFixed(2)) : v;
  inp.value = display(value); inp.setAttribute('aria-label', unit);
  inp.onchange = () => {
    const v = inp.valueAsNumber;
    if (!Number.isFinite(v) || v < 0 || (v === 0 && !id.startsWith('leg-jit')) ||
        (step === 1 && !Number.isInteger(v)) || (max && v > max)){
      inp.value = display(value);
      toast(t('ui.check.distance.speed.and.stop'),'err');
      return;
    }
    value = v; onset(v); preview();
  };
  const u = document.createElement('span'); u.className = 'unit'; u.textContent = unit;
  wrap.append(inp, u); return wrap;
}
function renderLegs(){
  legHint();
  const box = $('legs'); box.textContent = '';
  legs.forEach((leg, i) => {
    const row = document.createElement('div'); row.className = 'leg';
    const idx = document.createElement('span'); idx.className = 'leg-i'; idx.textContent = i + 1;
    const kind = document.createElement('button'); kind.className = 'leg-k ghost'; kind.disabled=true;
    kind.textContent = leg.type === 'move' ? t('ui.move') : t('segment.stay');
    row.append(idx, kind);
    if (leg.type === 'move'){
      row.append(numField('leg-to-' + i, leg.to_m, 'any', sourceM || '', t('segment.toMeters'), v => { leg.to_m = v; }));
      row.append(numField('leg-sp-' + i, leg.speed, 'any', '', 'm/s', v => { leg.speed = v; }));
    } else {
      row.append(numField('leg-sec-' + i, leg.seconds, 1, '', t('unit.seconds'), v => { leg.seconds = v; }));
      row.append(numField('leg-jit-' + i, leg.jitter ?? 0, 'any', '', t('ui.jitter.m'), v => { leg.jitter = v; }));
    }
    const del = document.createElement('button'); del.className = 'ghost icon'; icon(del,'remove');
    del.setAttribute('aria-label', t('leg.remove',{n:i+1}));
    del.onclick = () => { legs.splice(i, 1); renderLegs(); syncPreset(); preview(); };
    row.append(del);
    box.append(row);
  });
}
let shownSegments=[];
function renderSegments(segments = [], duration){
  shownSegments=segments;
  segmentLayer.clearLayers();
  for(const button of $('legs').querySelectorAll('.leg-k')) button.disabled=true;
  const box = $('segment-preview'); box.replaceChildren(); box.hidden = !segments.length;
  if (trackLine) trackLine.setStyle(sourceStyle());
  if (!segments.length) return;
  box.textContent = distanceLabel(cursorM()) + ' · ' + byTime(duration);
  const controls = [];
  segments.forEach((segment, index) => {
    const stay = segment.type === 'stay';
    const colorToken = stay ? '--draw' : '--leg-' + (index % 4 + 1);
    const base = { color:token(colorToken), colorToken, className:'route-stroke', interactive:false };
    const points = mapLine(segment.points, sourceLongitude());
    const layer = stay ? L.circleMarker(points[0], {...base, radius:7, fillOpacity:.5, weight:3 })
                       : L.polyline(points, {...base, weight:5 });
    layer.addTo(segmentLayer);
    const row = $('legs').children[index];
    if (!row) return;
    const btn = row.querySelector('.leg-k');
    row.style.setProperty('--leg-color','var('+colorToken+')');
    btn.setAttribute('aria-pressed','false');
    btn.disabled = false;
    btn.dataset.tip=t('ui.locate.on.map');
    btn.textContent=(stay?t('segment.stay'):t('ui.move')) + ' · ' + byTime(segment.duration_s);
    btn.onclick = () => {
      closeDrawer(false);
      $('map-wrap').scrollIntoView({ block:'nearest' });
      controls.forEach(({ button, line, isStay }) => {
        const selected = line === layer;
        button.setAttribute('aria-pressed', String(selected));
        line.setStyle({ weight:isStay ? (selected ? 5 : 3) : (selected ? 8 : 5) });
      });
      if (stay) map.setView(points[0], Math.max(map.getZoom(), 16), { animate:false });
      else map.fitBounds(layer.getBounds(), { padding:[48,48], maxZoom:17, animate:false });
    };
    controls.push({ button:btn, line:layer, isStay:stay });
  });
}
function setScriptOn(on){
  scriptOn = on;
  $('script-on').checked = on;
  $('script-toggle').setAttribute('aria-expanded', String(on));
  $('script-bd').hidden = !on;

  $('script-body').hidden = !on;
  if (!on) setPicking(false);
  renderLegs(); syncPreset();
  return preview();
}
function updateEmpty(){ $('map-empty').hidden = hasTrack || drawing || !!session; displayDraft(); }
function resetTrack(){
  draftEpoch++;rawSource=null;
  hasTrack = false; libId = null; sourceM = 0; sourceId = null; previewSummary = null; previewSeq++;
  resetClip();
  legs = []; setScriptOn(false);
  if (trackLine){ map.removeLayer(trackLine); trackLine = null; }
  for (const mark of [startMarker,endMarker]) mark?.remove();
  startMarker = endMarker = null;
  $('map-loading').hidden = true;
  $('source-action').textContent = t('ui.import');
  renderSegments();
  $('summary').textContent = t('ui.no.track.loaded');
  $('upload-name').textContent = t('ui.choose.track');
  $('upload-meta').textContent = t('track.drop');
  $('coord').textContent = '—';
  renderProgress(); updateEmpty(); renderContext();
}
function sourceStyle(){
  return scriptReady && scriptOn ? { color:token('--ink'), weight:3, opacity:.28 }
                                 : { color:token('--accent'), weight:5, opacity:.96 };
}
function separateEndpoints(){
  if (!startMarker || !endMarker) return;
  const a = map.latLngToLayerPoint(startMarker.getLatLng());
  const b = map.latLngToLayerPoint(endMarker.getLatLng());
  const offset = a.distanceTo(b) < 26 ? (a.x < b.x ? -14 : 14) : 0;
  startMarker.getElement().style.marginLeft = (offset - 12) + 'px';
  endMarker.getElement().style.marginLeft = (-offset - 12) + 'px';
}
map.on('zoomend', separateEndpoints);
function drawTrack(points){
  if (trackLine && !fitPreview) return;
  for (const layer of [trackLine,startMarker,endMarker]) layer?.remove();
  points = mapLine(points);
  trackLine = L.polyline(points, {...sourceStyle(),className:'route-stroke',interactive:false}).addTo(map);
  const endpoint = (point, label, cls) => L.marker(point,{
    icon:L.divIcon({className:'endpoint ' + cls, html:label,iconSize:[cls === 'loop' ? 36 : 23,23]}),
    interactive:false,keyboard:false
  }).addTo(map);
  const loop = map.distance(points[0],points.at(-1)) < 1;
  startMarker = endpoint(points[0],loop ? t('ui.loop') : t('marker.start'),loop ? 'loop' : '');
  endMarker = loop ? null : endpoint(points.at(-1),t('marker.end'),'end');
  fitRoute();
  separateEndpoints();
  fitPreview = false;
}
let previewSeq = 0, previewTimer;
async function preview(){
  clearTimeout(previewTimer);
  const valid = checkInputs();
  if (!hasTrack) return;
  invalidateClip();
  const seq = ++previewSeq;
  previewSummary = null;
  if (!valid){
    $('map-loading').hidden = true;
    $('summary').textContent = t('ui.check.playback.settings');
    syncButtons(); renderProgress(); return;
  }
  const p = params();
  scriptReady = false;
  syncButtons();
  $('map-loading').hidden = !!trackLine;
  $('summary').textContent = t('ui.calculating');
  try {
    const j = await post('/api/preview', scriptOn && !p.script ? {
      source_id:sourceId, include_source:true, speed:cfgDefaults.speed, from_gcj02:p.from_gcj02, map_crs:p.map_crs,
    } : { ...p, include_source:true });
    if (seq !== previewSeq) return;
    previewSummary = j.summary;
    if (j.source_m !== undefined) sourceM = j.source_m;
    scriptReady = !!p.script;
    $('script-total').textContent = distanceLabel(sourceM);
    renderSummary();
    rememberEditor();
    if (sessionLine && session?.source_id === sourceId && !session.clip){
      sessionLine.remove(); sessionLine = null;
    }
    drawTrack(j.source_points || j.points);
    renderSegments(j.script_segments, j.summary.dur_s);
    if ($('clip-panel').open) previewClip();
    renderProgress(); renderChip();
  } catch(e){
    if (seq !== previewSeq) return;
    $('summary').textContent = t('ui.could.not.preview.check.settings');
    if (e.message === 'no track uploaded yet' || e.message === 'source changed; reopen track') resetTrack();
    renderProgress();
    if (p.script){ renderSegments(); $('summary').textContent = t('ui.check.your.segments'); }
    handleError(e);
  }
  finally { if (seq === previewSeq){ $('map-loading').hidden = true; syncButtons(); } }
}
let currentSuffix='.gpx';
async function setSource(name, detail, key, id = null, script = [], suffix=null){
  sourceId = key;
  currentSuffix=suffix || name.match(/\.(?:kml|gpx|geojson|json)$/i)?.[0].toLowerCase() || '.gpx';
  captureSource(key,currentSuffix);
  previewSummary = null;
  for (const layer of [trackLine,startMarker,endMarker]) layer?.remove();
  trackLine = startMarker = endMarker = null;
  renderSegments();
  $('upload-name').title = name;
  $('source-action').textContent = t('ui.change');
  hasTrack = true; libId = id; sourceM = 0; fitPreview = true;
  resetClip();
  setPicking(false);
  legs = script;

  $('upload-name').textContent = name;
  $('upload-meta').textContent = detail;
  clearCallout(); updateEmpty(); renderContext();
  await setScriptOn(legs.length > 0);
}
async function changeSource(fn){
  if (deleting || sourceBusy || starting || playbackActive()) return;
  sourceBusy = true; syncButtons();
  try { await fn(); }
  catch(e){ handleError(e); }
  finally { sourceBusy = false; syncButtons(); }
}
async function upload(){
  const f = $('file').files[0]; if (!f) return;
  const block = $('file-block');
  block.classList.add('loading');
  $('upload-meta').textContent = t('ui.importing.v0',{v0:f.name});
  await changeSource(async () => {
    $('track-feedback').textContent = t('ui.importing.v0',{v0:f.name});
    const buf = await f.arrayBuffer();
    const j = await api('/api/track?name=' + encodeURIComponent(f.name), { method:'POST', body:buf });
    $('track-dialog').close();
    await setSource(f.name, t('track.replace',{v0:fmtSize(buf.byteLength)}), j.source_id,null,[],j.suffix);
  });
  block.classList.remove('loading');
  $('file').value = '';
}
let dotState = '';
function dotClass(){
  const s = chipState();
  return s === 'playing' ? 'live' : s === 'paused' ? 'paused' : s === 'holding' ? 'holding' : 'idle';
}
function dotIcon(cls){
  return L.divIcon({ className:'', html:'<div class="tp-dot ' + cls + '"><s></s><i></i></div>', iconSize:[20,20], iconAnchor:[10,10] });
}
function syncDot(){
  if (marker){
    const c = dotClass();
    if (c !== dotState){ marker.setIcon(dotIcon(c)); dotState = c; }
  }
}
function ensureMarker(lat, lon){
  lon = nearestLongitude(lon, marker ? marker.getLatLng().lng : sourceLongitude());
  if (!marker){
    dotState = dotClass();
    marker = L.marker([lat,lon], { icon:dotIcon(dotState), interactive:false, keyboard:false, zIndexOffset:1000 }).addTo(map);
  } else { marker.setLatLng([lat,lon]); }
  syncDot();
  if ($('follow').checked && !map.getBounds().contains([lat,lon])) map.panTo([lat,lon], { animate:true, duration:.25 });
}

function updateDrawBadge(){
  $('draw-badge').textContent = t('ui.drawing.v0.pts',{v0:drawnPts.length}) + ' ' +
    (drawnPts.length < 2 ? t('ui.add.at.least.two.points') : t('ui.select.use.sketch.or.press'));
}
function redrawDrawn(){
  rememberEditor();
  if (drawnLine){ map.removeLayer(drawnLine); drawnLine = null; }
  drawnDots.forEach(d => map.removeLayer(d)); drawnDots = [];
  const points = mapLine(drawnPts);
  if (points.length >= 2) drawnLine = L.polyline(points, { color:token('--draw'), weight:3, dashArray:'6 6' }).addTo(map);
  for (const p of points) drawnDots.push(L.circleMarker(p, { radius:4, color:token('--bg-page'), weight:2, fillColor:token('--draw'), fillOpacity:1 }).addTo(map));
  $('undo').disabled = !drawnPts.length; $('dclear').disabled = !drawnPts.length; $('duse').disabled = drawnPts.length < 2;
  if (drawing) updateDrawBadge();
}
function setDrawing(on){
  if (on) { setClipPick(null); $('clip-panel').open = false; closeDrawer(false); }
  if (on && picking) setPicking(false);
  drawing = on;
  $('draw').classList.toggle('primary', on);
  renderDrawingLabels(on);
  updateEmpty();
  if (on) cancelClipMove();
  syncButtons();
}
function renderDrawingLabels(on){
  $('draw').setAttribute('aria-label', on ? t('ui.finish.drawing') : t('ui.draw.a.track'));
  $('draw').title = on ? t('ui.finish.drawing.esc') : t('ui.draw.a.track');
  $('map-wrap').classList.toggle('drawing', drawing || picking);
  $('map-wrap').classList.toggle('sketching', on);
  $('draw').lastChild.textContent = on ? t('ui.exit') : t('ui.draw');
  $('draw-badge').hidden = !on;
  $('drawhint').hidden = !on;
  $('drawhint').textContent = on ? t('ui.click.to.add.points.ctrl') : t('ui.click.at.least.two.points');
  $('map').setAttribute('aria-label', on ? t('ui.drawing.mode.click.to.add') : t('ui.track.map'));
  if (on) updateDrawBadge();
}
map.on('click', e => {
  if (drawing){ const p = e.latlng.wrap(); drawnPts.push([p.lat, p.lng]); redrawDrawn(); return; }
  if (picking) pickLeg(e.latlng);
  else if (clipPick) pickClip(e.latlng);
});
function setPicking(on){
  if (on) { setClipPick(null); closeDrawer(false); }
  if (on && drawing) setDrawing(false);
  pickSeq++; pickPending = false;
  picking = on;
  $('leg-pick').classList.toggle('primary', on);
  $('add-leg').textContent = on ? t('ui.cancel.picking') : t('ui.add.segment');
  $('leg-pick').setAttribute('aria-pressed', String(on));
  $('map-wrap').classList.toggle('drawing', drawing || picking);
  legHint();
  if (on) cancelClipMove();
  syncButtons();
}
async function pickLeg(latlng){
  if (pickPending || sourceBusy) return;
  const seq = ++pickSeq;
  pickPending = true;
  try {
    const j = await post('/api/script/project', { source_id:sourceId, ...mapInput(latlng), from_gcj02:$('gcj').checked });
    if (seq !== pickSeq || sourceBusy) return;
    sourceM = j.total_m;
    if (j.at_m <= cursorM()){ toast(t('ui.pick.a.point.after.the'), 'err'); return; }
    appendMove(j.at_m);
    toast(t('ui.snapped.to.v0.m',{v0:j.at_m.toFixed(1)}));
  } catch(e){ if (seq === pickSeq) handleError(e); }
  finally { if (seq === pickSeq) pickPending = false; }
}
function appendMove(to){
  const last = legs.findLast(leg => leg.type === 'move');
  legs.push({ type:'move', to_m:to, speed:last ? last.speed : cfgDefaults.speed });
  renderLegs(); preview();
}
function undoPoint(){ drawnPts.pop(); redrawDrawn(); }
$('draw').onclick = () => setDrawing(!drawing);
$('undo').onclick = undoPoint;
$('dclear').onclick = () => { drawnPts = []; redrawDrawn(); };
document.addEventListener('keydown', e => {
  if (e.defaultPrevented || activeMenu || document.querySelector('dialog[open]')) return;
  if (e.key === 'Escape'){
    if (drawing) setDrawing(false);
    else if (picking) setPicking(false);
    else if (clipPick) setClipPick(null);
    else closeDrawer();
    return;
  }
  const typing = e.target instanceof Element && e.target.closest('input,textarea,select');
  if ((e.ctrlKey || e.metaKey) && !e.altKey && !typing && e.key.toLowerCase() === 'z' && drawing){ e.preventDefault(); undoPoint(); }
  if (e.altKey && !e.ctrlKey && !e.metaKey){
    const k = e.key.toLowerCase();
    if (k === 'p'){ e.preventDefault(); (curState === 'playing' || curState === 'paused' ? $('pause') : $('play')).click(); }
    else if (k === 's'){ e.preventDefault(); $('stop').click(); }
    else if (k === 'r'){ e.preventDefault(); $(playbackActive() ? 'stop' : 'clear').click(); }
  }
});
const post = (path, obj) => api(path, { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(obj) });
$('duse').onclick = () => busy($('duse'), () => changeSource(async () => {
  const j = await post('/api/drawn', { points: drawnPts, map_crs:'wgs84' });
  setDrawing(false); drawnPts = []; redrawDrawn();
  $('gcj').checked = false;
  await setSource(j.name, t('ui.sketch'), j.source_id);
})).finally(() => { $('duse').disabled = drawnPts.length < 2; });
$('pause').onclick = () => busy($('pause'), async () => {
  try { await post('/api/pause', { paused: curState !== 'paused' }); } catch(e){ handleError(e); }
});

$('refresh').onclick = () => busy($('refresh'), refreshDevices);
$('device').onchange = () => { preferredDevice = $('device').value; showDevice(); renderContext(); };
$('file').onchange = upload;
$('preset').onchange = () => { syncPreset(); preview(); };
['speed','scale','repeat','duration'].forEach(id => {
  $(id).oninput = () => {
    checkInputs();
    if (hasTrack){
      previewSeq++;
      previewSummary = null;
      $('map-loading').hidden = true;
      invalidateClip();
      clearTimeout(previewTimer);
      previewTimer = setTimeout(preview, 300);
    }
    syncButtons();
  };
  $(id).onchange = () => { if (!previewSummary) preview(); };
});
$('gcj').onchange = () => { setPicking(false); resetClip(); sourceM = 0; fitPreview = true; preview(); };
$('seg-speed').onclick = () => setMode('speed');
$('seg-scale').onclick = () => setMode('scale');
$('play').onclick = () => busy($('play'), async () => {
  try {
    await requestPlay(params());
  } catch(e){ handleError(e); }
});
$('script-toggle').onclick = () => $('script-on').click();
$('script-on').onchange = () => setScriptOn($('script-on').checked);
$('script-speed').onclick = () => setScriptOn(false);
$('leg-move').onclick = () => {
  const from = cursorM();
  if (sourceM && from >= sourceM){ toast(t('ui.already.at.the.end.of'), 'err'); return; }
  appendMove(Math.min(sourceM || from + 100, from + 100));
};
$('leg-end').onclick = () => appendMove(sourceM);
$('leg-stay').onclick = () => {
  legs.push({ type:'stay', seconds: 60, jitter: 1.0 });
  renderLegs(); syncPreset(); preview();
};
$('leg-pick').onclick = () => {
  if (!hasTrack){ toast(t('segment.needsSource'), 'err'); return; }
  setPicking(!picking);
  if (picking) $('map-wrap').scrollIntoView({ block:'nearest' });
};
async function loadLibrary(){
  const seq = ++librarySeq;
  try {
    const { tracks } = await api('/api/tracks');
    if (seq !== librarySeq) return;
    library = tracks;
    if (libId && !tracks.some(t => t.id === libId)) libId = null;
    syncButtons();
    renderLibrary();
  } catch(e){ if (seq === librarySeq) handleError(e); }
}
function renameTrack(row, track){
  const existing = row.querySelector('.lib-edit input');
  if (existing){ existing.focus(); return; }
  const form = document.createElement('form'); form.className = 'lib-edit';
  const field = document.createElement('input'); field.value = track.name; field.required = true;
  field.setAttribute('aria-label', t('ui.new.track.name'));
  const save = document.createElement('button'); save.textContent = t('ui.save.name');
  const cancel = document.createElement('button'); cancel.type = 'button'; cancel.textContent = t('ui.cancel');
  cancel.onclick = () => { form.remove(); row.querySelector('.lib-actions button').focus(); };
  form.onsubmit = e => {
    e.preventDefault();
    const name = field.value.trim();
    if (!name){ field.focus(); return; }
    return busy(save, async () => {
      try {
        const j = await post('/api/tracks/update', { id:track.id, name });
        if (libId === j.id){
          $('upload-name').textContent = $('upload-name').title = j.name;
          rememberEditor();renderProgress();
        }
        await loadLibrary();
        $('lib-search').focus();
        $('track-feedback').textContent = t('ui.renamed.to.v0',{v0:j.name});
      } catch(err){ handleError(err); }
    });
  };
  form.append(field, save, cancel); row.append(form); field.select();
}
function chooseTrack(){
  if (deleting || sourceBusy || playbackActive() || starting || $('track-dialog').open) return;
  closeDrawer(false);
  $('track-feedback').textContent = '';
  $('track-dialog').showModal();
  $('lib-search').focus();
  loadLibrary();
}
$('choose-track').onclick = chooseTrack;
$('track-dialog-close').onclick = () => $('track-dialog').close();
$('lib-search').oninput = renderLibrary;
$('lib-refresh').onclick = () => busy($('lib-refresh'), loadLibrary);
async function saveLibrary(update){
  const target=libId;
  if(update && (!await ask(t('library.update'),$('upload-name').textContent,t('ui.update.current.track')) || target!==libId))return;
  const btn = $(update ? 'lib-update' : 'lib-save');
  return busy(btn, () => changeSource(async () => {
    const body = { source_id:sourceId, from_gcj02:$('gcj').checked, script:scriptOn && legs.length ? legs : null };
    if (update) body.id = libId;
    else body.name = $('upload-name').textContent;
    const j = await post(update ? '/api/tracks/update' : '/api/tracks/save', body);
    libId = j.id; rememberTrack(j.id); rememberEditor();
    await loadLibrary();
    $('track-feedback').textContent = t('track.saved',{action:update?t('ui.updated'):t('ui.saved'),name:j.name});
  }));
}
$('lib-save').onclick = () => saveLibrary(false);
$('lib-update').onclick = () => saveLibrary(true);
$('empty-upload').onclick = chooseTrack;
$('empty-draw').onclick = () => { closeDrawer(); setDrawing(true); };
$('udid-copy').onclick = async () => {
  const v = $('device').value; if (!v) return;
  try { await copyText(v); toast(t('ui.udid.copied')); } catch(e){ toast(t('ui.copy.failed.select.and.copy'), 'err'); }
};
$('log-copy').onclick = async () => {
  const text = [...$('log').children].map(d => d.textContent).join('\n');
  if (!text){ toast(t('ui.the.log.is.empty')); return; }
  try { await copyText(text); toast(t('ui.log.copied')); } catch(e){ toast(t('ui.select.the.text.in.the'), 'err'); }
};
$('log-clear').onclick = () => { $('log').textContent = ''; logBuf = []; toast(t('ui.log.cleared')); };
$('log-scroll').onchange = () => { if ($('log-scroll').checked){ const el = $('log'); el.scrollTop = el.scrollHeight; } };

const fb = $('file-block');
['dragenter','dragover'].forEach(ev => fb.addEventListener(ev, e => { e.preventDefault(); fb.classList.add('drag'); }));
['dragleave','drop'].forEach(ev => fb.addEventListener(ev, e => { e.preventDefault(); fb.classList.remove('drag'); }));
fb.addEventListener('drop', e => {
  const f = e.dataTransfer.files && e.dataTransfer.files[0];
  if (!f) return;
  const dt = new DataTransfer(); dt.items.add(f); $('file').files = dt.files; upload();
});
['dragover','drop'].forEach(ev => window.addEventListener(ev, e => e.preventDefault()));

function bindToggle(btnId, bdId){
  const b = $(btnId), d = $(bdId);
  let timer = 0;
  b.onclick = () => {
    const open = b.getAttribute('aria-expanded') === 'true';
    b.setAttribute('aria-expanded', String(!open));
    clearTimeout(timer);
    if (open){
      d.style.height = d.scrollHeight + 'px';
      void d.offsetHeight;  // 先落一次布局：auto→0 不可插值，缺这步高度会瞬跳
      requestAnimationFrame(() => { d.style.height = '0px'; d.style.opacity = '0'; });
      timer = setTimeout(() => { d.hidden = true; d.style.height = ''; d.style.opacity = ''; }, 200);
    } else {
      d.hidden = false;
      d.style.height = '0px'; d.style.opacity = '0';
      requestAnimationFrame(() => { d.style.height = d.scrollHeight + 'px'; d.style.opacity = '1'; });
      timer = setTimeout(() => {
        d.style.height = ''; d.style.opacity = '';
        if (bdId === 'adv-bd') map.invalidateSize();
      }, 200);
      if (bdId === 'log-bd'){ const el = $('log'); el.scrollTop = el.scrollHeight; }
    }
  };
}
function syncDrawer(){
  const side = $('side');
  if (!matchMedia('(max-width:799px)').matches){
    side.classList.remove('open'); $('scrim').classList.remove('open');
  }
  $('menu-btn').setAttribute('aria-expanded',String(side.classList.contains('open')));
  if (matchMedia('(max-width:799px)').matches && !side.classList.contains('open')) side.setAttribute('inert','');
  else side.removeAttribute('inert');
}
function closeDrawer(focusMenu = true){
  const wasOpen = $('side').classList.contains('open');
  $('side').classList.remove('open'); $('scrim').classList.remove('open');
  syncDrawer();
  if (wasOpen && focusMenu && matchMedia('(max-width:799px)').matches) $('menu-btn').focus();
}
$('menu-btn').onclick = () => {
  $('side').classList.add('open'); $('scrim').classList.add('open');
  syncDrawer();
  $('choose-track').focus({preventScroll:true});
};
$('scrim').onclick = () => closeDrawer();

window.addEventListener('resize', syncDrawer);
$('open-library').onclick = chooseTrack;
syncDrawer();

function applyTheme(value){
  document.documentElement.dataset.theme = value;
  localStorage.setItem('tp-theme', value);
  $('theme-btn').value = value;
  restyleLayers();
}
function applyFont(value){
  document.documentElement.dataset.font = value;
  localStorage.setItem('tp-font', value);
  $('font-btn').value = value;
}
$('theme-btn').onchange = e => applyTheme(e.target.value);
$('font-btn').onchange = e => applyFont(e.target.value);
$('map-dim').onchange = () => {
  const on = $('map-dim').checked;
  if (on) document.documentElement.dataset.mapDim = '1'; else delete document.documentElement.dataset.mapDim;
  localStorage.setItem('tp-map-dim', on ? '1' : '0');
};

bindToggle('adv-toggle','adv-bd');
bindToggle('log-toggle','log-bd');
initClip();
initWifi();
applyTheme(document.documentElement.dataset.theme || 'light');
applyFont(document.documentElement.dataset.font || 'default');
$('map-dim').checked = localStorage.getItem('tp-map-dim') === '1';
setMode('speed');
updateEmpty();
renderChip();
syncButtons();
setPicking(false);
const configReady = loadConfig();
initControls();
initWorkspace();
zoomLabels();
initLibrary();
initDraft();
loadLibrary();
refreshDevices(null, true);
