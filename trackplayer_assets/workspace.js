// State belongs to the local service. This tab only remembers its editor settings.
let sourceId = null, previewSummary = null, live = null, session = null;
let connected = false, starting = false, sessionLine = null;
let recovering = false;
const byTime = seconds => {
  const n = Math.max(0, Math.round(seconds));
  const pad = value => String(value).padStart(2, '0');
  return (n >= 3600 ? Math.floor(n / 3600) + ':' : '') + pad(Math.floor(n / 60) % 60) + ':' + pad(n % 60);
};
const distanceLabel = m => m < 1000 ? m.toFixed(1) + ' m' : (m / 1000).toFixed(2) + ' km';
function renderProgress(){
  const duration = live?.duration ?? (session ? 0 : previewSummary?.dur_s || 0);
  const elapsed = live?.elapsed || 0;
  const fraction = duration ? elapsed / duration : Number(live?.index === live?.count && !!live);
  const percent = Math.min(100, Math.max(0, fraction * 100));
  $('progress-bar').style.width = percent + '%';
  $('progress').setAttribute('aria-valuenow', Math.round(percent));
  $('now').textContent = session?.name || (hasTrack ? $('upload-name').textContent : t('ui.no.track.selected'));
  const limit = session?.limit;
  $('progress-label').textContent = live
    ? byTime(elapsed) + ' / ' + byTime(duration) + ' ' + t('ui.remaining') + ' ' + byTime(duration - elapsed)
    : previewSummary && !session ? t('ui.estimated') + ' ' + byTime(duration) : '— / —';
  if (limit) $('progress-label').textContent += ' ' + t('ui.limit') + ' ' + byTime(limit);
  $('distance').textContent = live ? distanceLabel(live.meters) : '—';
  $('rate').textContent = !live || !connected ? '—' : curState === 'paused' || live.index === live.count
    ? '0 m/s' : live.speed == null ? '—' : live.speed.toFixed(2) + ' m/s';
  $('coord').textContent = live && connected ? live.wgs84.map(x => x.toFixed(5)).join(', ') : '—';
}
function checkInputs(){
  const custom = !scriptOn && $('preset').value === '__custom';
  let message = '';
  for (const [id, label] of [['repeat',t('ui.repeats')],['duration',t('ui.time.limit')],['speed',t('ui.fixed')],['scale',t('ui.rate')]]){
    const input = $(id);
    const used = id === 'repeat' || id === 'duration' || (custom && id === mode);
    const missing = !input.value && id !== 'duration';
    const bad = used && (missing || !input.validity.valid);
    if (bad && !message) message = label + (id === 'repeat' || id === 'duration' ? t('ui.must.be.a.positive.integer') : t('ui.must.be.at.least.0'));
    input.setAttribute('aria-invalid', String(bad));
  }
  $('validation').hidden = !message;
  $('validation').textContent = message;
  return !message;
}
function rememberEditor(){
  stageDraft();
  if (!sourceId || !previewSummary) return;
  const fields = {};
  for (const key of ['preset','speed','scale','repeat','duration']) fields[key] = $(key).value;
  try {
    sessionStorage.setItem('tp-editor', JSON.stringify({sourceId, fields, mode, suffix:currentSuffix, gcj:$('gcj').checked,
      clip:$('clip-panel').open?['clip-start','clip-end'].map(k=>$(k).dataset.exact??$(k).value):null,
      drawn:drawnPts, scriptOn, script:scriptOn ? legs : [], libId, name:$('upload-name').textContent}));
  } catch {
    toast(t('ui.browser.storage.failed.save.to'),'err');
  }
}
async function restoreEditor(id){
  if (!id || sourceBusy || hasTrack) return;
  let saved;
  try { saved = JSON.parse(sessionStorage.getItem('tp-editor')); } catch { return; }
  if (saved?.sourceId !== id || !saved.fields || !Array.isArray(saved.script)) return;
  await configReady;
  if (sourceBusy || hasTrack || !connected || ![...$('preset').options].some(o=>o.value===saved.fields.preset)) return;
  for (const key of ['preset','speed','scale','repeat','duration']) $(key).value = saved.fields[key];
  $('gcj').checked = saved.gcj;
  setMode(saved.mode);
  await setSource(saved.name, t('ui.current.session'), id, saved.libId, saved.script, saved.suffix);
  if (sourceId!==id) return;
  if (saved.scriptOn && !saved.script.length) await setScriptOn(true);
  if (saved.clip) await restoreRange(saved.clip);
  if (!playbackActive() && saved.drawn?.length) { drawnPts=saved.drawn; setDrawing(true);redrawDrawn(); }
}
function fitRoute(){
  const line = sessionLine || trackLine;
  if (line) map.fitBounds(line.getBounds(), {paddingTopLeft:[52,80],paddingBottomRight:[52,52],maxZoom:19,animate:false});
}
function showSession(data){
  session = data;
  if (data?.udid && [...$('device').options].some(o => o.value === data.udid)){
    $('device').value = data.udid;
    showDevice();
  }
  if (sessionLine){ sessionLine.remove(); sessionLine = null; }
  if (data?.geometry && (data.source_id !== sourceId || data.clip && !clipResult)){
    sessionLine = L.polyline(mapLine(data.geometry), {color:token('--accent'), weight:5}).addTo(map);
    if (!trackLine) fitRoute();
  }
  updateEmpty();
}
function watchPlayback(){
  const stream = new EventSource('/api/stream');
  let warning;
  stream.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.type === 'log') log(m.line);
    else if (m.type === 'play_error') { log(m.line); handleError(new Error(m.line)); }
    else if (m.type === 'clear') updateClearStatus(m.udid, m.status, m.clear_pending);
    else if (m.type === 'state'){
      const initial = !connected;
      connected = true;
      warning?.remove(); warning = null;
      const finished = playbackActive() && m.state === 'idle';
      if (hasTrack && m.source_id && m.source_id !== sourceId && (initial || m.session)) resetTrack();
      if ('session' in m || m.state === 'idle'){
        starting = false;
        live = m.progress || null;
        showSession(m.session || null);
      }
      if (m.state !== 'idle'){
        if (drawing) setDrawing(false);
        if (picking) setPicking(false);
        if (clipPick) setClipPick(null);
        if ($('track-dialog').open) $('track-dialog').close();
      }
      setStatus(m.state);
      if (live) ensureMarker(...live.wgs84);
      if (initial && !hasTrack) restoreEditor(m.source_id);
      if (initial && hasTrack && !m.source_id) resetTrack();
      if ((finished || recovering) && !detecting) refreshDevices(session?.udid);
      recovering = false;
    } else if (m.type === 'point' && m.progress && playbackActive()){
      if (live?.index === m.progress.index) return; // Pause and endpoint keep-alives.
      live = m.progress;
      ensureMarker(...live.wgs84);
      renderProgress(); renderChip();
    }
  };
  stream.onerror = () => {
    connected = false;
    recovering = true;
    starting = false;
    if (marker){ marker.remove(); marker = null; }
    syncButtons(); renderChip(); renderProgress();
    if (!warning) warning = callout(t('ui.local.service.disconnected.playback.status'),'err');
  };
}
async function requestPlay(body){
  if (starting || playbackActive() || !connected) return;
  if(draftTimer)flushDraft();
  starting = true;
  syncButtons(); renderChip();
  try {
    await post('/api/play', body);
    // Only an SSE snapshot can confirm playback, even if the worker already exited.
  } catch(e){
    starting = false;
    syncButtons(); renderChip();
    throw e;
  }
}

const icons = {
  drawer:'M4 4h16v16H4zM10 4v16',
  phone:'M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2 M10.5 18.5h3',
  route:'M5 15a3 3 0 1 0 .01 0 M19 3a3 3 0 1 0 .01 0 M8 18h8a3 3 0 0 0 0-6H8a3 3 0 1 1 0-6h8',
  settings:'M4 7h4m4 0h8M4 17h8m4 0h4M8 5v4h4V5zM12 15v4h4v-4z',
  layers:'M3 7l9-5 9 5-9 5zM3 12l9 5 9-5M3 17l9 5 9-5',
  refresh:'M20 4v6h-6M20 10a8 8 0 1 0 0 5',
  fit:'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5M9 12h6M12 9v6',
  draw:'M4 20l1-5L17 3l4 4L9 19zM14 6l4 4',
  library:'M3 4h7l2 3h9v13H3zM3 10h18',
  play:'M6 4v16l13-8z',pause:'M6 5h3v14H6zM15 5h3v14h-3z',stop:'M5 5h14v14H5z',
  clear:'M4 10a8 8 0 1 1 1 7M4 4v6h6',
  moon:'M20 15A9 9 0 0 1 9 3a9 9 0 1 0 11 12z'
};
function icon(target,key){
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 24 24');
  svg.setAttribute('class','glyph');
  svg.setAttribute('aria-hidden','true');
  svg.innerHTML = '<path fill="' + (['play','pause','stop'].includes(key) ? 'currentColor' : 'none') +
    '" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" d="' + icons[key] + '"/>';
  target.prepend(svg);
  if (target.tagName === 'BUTTON') target.classList.add('with-icon');
}
function initWorkspace(){
  for (const el of document.querySelectorAll('[data-icon]:not(.caret)')) icon(el,el.dataset.icon);
  for (const id of ['refresh','fit','draw','play','stop','clear']) icon($(id),id);
  icon($('open-library'),'library');
  icon($('menu-btn'),'drawer');
  $('fit').onclick = fitRoute;
  $('follow').checked = localStorage.getItem('tp-follow') !== '0';
  $('follow').onchange = () => localStorage.setItem('tp-follow', $('follow').checked ? '1' : '0');
  $('lib-sort').value = localStorage.getItem('tp-lib-sort') || 'recent';
  $('lib-sort').onchange = () => {
    localStorage.setItem('tp-lib-sort',$('lib-sort').value);
    renderLibrary();
  };
  new ResizeObserver(() => map.invalidateSize({pan:false})).observe($('map-wrap'));
  watchPlayback();
}
