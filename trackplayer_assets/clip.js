
let clipLayer, clipHandles, clipResult = null, clipPick = null, clipMove = null;
let clipRequest = 0, clipPickRequest = 0, clipWorking = false;

function syncClipButtons(){
  const unavailable = !hasTrack || starting || !$('validation').hidden || curState !== 'idle' || restoring || wifiBusy() || clipWorking || !!clipMove;
  $('clip-open').disabled = sourceBusy || starting || playbackActive() || clipWorking || (!hasTrack && !$('clip-panel').open);
  $('clip-preview').disabled = unavailable;
  $('clip-pick-start').disabled = unavailable;
  $('clip-pick-end').disabled = unavailable;
  $('clip-save').disabled = unavailable || sourceBusy || !clipResult;
  $('clip-play').disabled = unavailable || picking || drawing || !!clipPick || !connected || detecting || sourceBusy || !clipResult || !$('device').value;
  const pickingOnMap = !!clipPick || drawing || picking;
  clipHandles.eachLayer(marker => {
    if (clipMove?.marker === marker) return;
    const el = marker.getElement();
    if (el) el.style.pointerEvents = pickingOnMap ? 'none' : '';
    if (unavailable || pickingOnMap) marker.dragging?.disable();
    else marker.dragging?.enable();
  });
}
function invalidateClip(){
  clipRequest++;
  clipMove = null;
  clipResult = null;
  clipLayer.clearLayers();
  clipHandles.clearLayers();
  $('clip-details').replaceChildren();
  $('clip-note').textContent = '';
  syncClipButtons();
}
// Show centimetres but submit the exact projection until the user edits it.
function setClipValue(which, value){
  const input = $('clip-' + which);
  input.value = Number(value.toFixed(2));
  input.dataset.exact = value;
}
function resetClip(){
  delete $('clip-start').dataset.exact;
  delete $('clip-end').dataset.exact;
  setClipPick(null);
  invalidateClip();
  $('clip-start').value = 0;
  $('clip-end').value = '';
  $('clip-end').placeholder = t('ui.end.of.track');
  $('clip-panel').open = false;
  $('clip-panel').hidden = true;
}
function setClipPick(which){
  if (which){ setDrawing(false); setPicking(false); cancelClipMove(); closeDrawer(false); }
  clipPickRequest++;
  clipPick = which;
  $('clip-pick-start').setAttribute('aria-pressed', String(which === 'start'));
  $('clip-pick-end').setAttribute('aria-pressed', String(which === 'end'));
  $('map-wrap').classList.toggle('drawing', Boolean(which) || drawing || picking);
  $('clip-note').textContent = which ? t('clip.pick',{end:which === 'start'?t('ui.start'):t('ui.end')}) : '';
  if (which) $('map-wrap').scrollIntoView({ block:'nearest' });
  syncButtons();
}
async function pickClip(latlng){
  const which = clipPick, seq = ++clipPickRequest;
  try {
    const j = await post('/api/script/project', { source_id:sourceId, ...mapInput(latlng), from_gcj02:$('gcj').checked });
    if (seq !== clipPickRequest) return;
    setClipValue(which, j.at_m);
    setClipPick(null);
    await previewClip();
  } catch(e){ if (seq === clipPickRequest) $('clip-note').textContent = errorMessage(e); }
}
function cancelClipMove(){
  if (!clipMove) return;
  const move = clipMove;
  clipMove = null;
  move.marker.setLatLng(move.initial);
}
function addClipHandle(which, point){
  const start = which === 'start';
  const label = start ? t('marker.start') : t('marker.end');
  const title = t('ui.drag.the.v0.handle',{v0:label});
  const icon = L.divIcon({ className:`clip-handle clip-handle-${which}`, html:label,
                           iconSize:[32,32], iconAnchor:[start ? 32 : 0,16] });
  const marker = L.marker(point, {icon, draggable:true, title, autoPan:true, autoPanPadding:[48,48],
                                 autoPanSpeed:8, zIndexOffset:1100});
  marker.on('add', () => marker.getElement().setAttribute('aria-label', title));
  marker.on('dragstart', () => {
    if (!clipResult || clipMove) return;
    clipMove = {marker, which, initial:marker.getLatLng(), result:clipResult};
    $('clip-note').textContent = t('ui.release.to.snap.to.the');
    syncButtons();
  });
  marker.on('dragend', () => finishClipMove(marker));
  marker.addTo(clipHandles);
}
async function finishClipMove(marker){
  const move = clipMove;
  if (move?.marker !== marker) return;
  const target = mapInput(marker.getLatLng());
  try {
    const j = await post('/api/clip/project', { ...move.result.body, which:move.which, ...target });
    if (clipMove !== move) return;
    if (curState !== 'idle' || drawing || picking || clipPick) { marker.setLatLng(move.initial); return; }
    marker.setLatLng([j.lat, nearestLongitude(j.lon, move.initial.lng)]);
    setClipValue(move.which, j.at_m);
    clipMove = null;
    await previewClip(move.result.body.clip.source_id);
  } catch(e){
    if (clipMove !== move) return;
    marker.setLatLng(move.initial);
    if (e.message === 'the source track changed; preview the range again') invalidateClip();
    $('clip-note').textContent = e.message === 'the start must stay before the end'
      ? t('ui.start.must.precede.end.the') : (errorMessage(e));
  } finally {
    if (clipMove === move) clipMove = null;
    syncButtons();
  }
}
function showClip(j){
  const color = token('--draw');
  const geometry = mapLine(j.geometry, sourceLongitude());
  L.polyline(geometry, { color, weight:6, dashArray:'7 5', interactive:false }).addTo(clipLayer);
  addClipHandle('start', geometry[0]);
  addClipHandle('end', geometry.at(-1));
  renderClipDetails(j);
}
function renderClipDetails(j){
  $('clip-details').replaceChildren();
  const info = document.createElement('p');
  info.textContent = t('clip.summary',{v0:(j.end_m - j.start_m).toFixed(2),v1:j.summary.n,v2:j.summary.dur_s});
  const details = $('clip-details'); details.append(info);
  if (j.script){
    const list = document.createElement('ol');
    for (const leg of j.script){
      const item = document.createElement('li');
      item.textContent = leg.type === 'move' ? t('clip.move',{v0:leg.to_m.toFixed(2),v1:leg.speed}) : t('clip.stay',{v0:leg.seconds});
      list.append(item);
    }
    details.append(list);
  }
  if (j.omitted_stays.length){
    const note = document.createElement('p');
    note.textContent = t('ui.excluded.stops') + j.omitted_stays.map(item =>
      t('ui.segment.v0.at.v1.m',{v0:item.index,v1:item.at_m.toFixed(2),v2:item.seconds})).join(' · ');
    details.append(note);
  }
  $('clip-note').textContent = t('ui.drag.the.handles.to.trim',{v0:j.limit_m.toFixed(2)});
}
async function previewClip(sourceId){
  invalidateClip();
  if ($('clip-preview').disabled) return;
  const seq = clipRequest;
  const start = $('clip-start'), end = $('clip-end');
  if (!start.value || start.validity.badInput || end.validity.badInput){
    $('clip-note').textContent = t('ui.enter.valid.start.and.end');
    return;
  }
  const body = structuredClone(params());
  if (scriptOn && !body.script){ $('clip-note').textContent = t('ui.add.a.move.or.disable'); return; }
  const meters = input => Number(input.dataset.exact ?? input.value);
  body.clip = {start_m:meters(start), end_m:end.value ? meters(end) : null};
  if (sourceId) body.clip.source_id = sourceId;
  $('clip-note').textContent = t('ui.preparing.range');
  try {
    const j = await post('/api/clip/preview', body);
    if (seq !== clipRequest) return;
    body.clip = { source_id:j.source_id, start_m:j.start_m, end_m:j.end_m };
    clipResult = { body, count:j.summary.n, data:j };
    end.placeholder = j.end_m.toFixed(2);
    showClip(j); rememberEditor();
  } catch(e){
    if (seq !== clipRequest) return;
    const limit = /^range must have 0 <= start < end <= ([\d.]+) m/.exec(e.message);
    $('clip-note').textContent = limit ? t('ui.start.must.precede.end.maximum',{v0:limit[1]}) : (errorMessage(e));
  } finally { if (seq === clipRequest) syncClipButtons(); }
}
async function useClip(play){
  const result = clipResult;
  if (!result || clipWorking) return;
  clipWorking = true; syncButtons();
  try {
    if (play){
      await requestPlay({ ...result.body, udid:$('device').value, duration:$('duration').value });
    } else {
      const j = await post('/api/clip/save', result.body);
      await loadLibrary();
      $('clip-note').textContent = t('ui.saved.v0',{v0:j.name});
    }
  } catch(e){
    if (e.message === 'the source track changed; preview the range again'){
      resetClip();
      $('clip-panel').hidden = false; $('clip-panel').open = true;
      $('clip-note').textContent = t('ui.the.track.changed.preview.the');
    } else $('clip-note').textContent = errorMessage(e);
  }
  finally { clipWorking = false; syncButtons(); }
}
function initClip(){
  clipLayer = L.layerGroup().addTo(map);
  clipHandles = L.layerGroup();
  errorsByMessage['the source track changed; preview the range again'] = 'ui.the.track.changed.preview.the';
  $('clip-open').onclick = async () => {
    const panel = $('clip-panel');
    if (panel.open){ panel.open = false; return; }
    panel.hidden = false; panel.open = true;
    $('map-wrap').scrollIntoView({ block:'nearest' });
    if (!clipResult) await previewClip();
  };
  $('clip-form').onsubmit = e => { e.preventDefault(); setClipPick(null); previewClip(); };
  for (const which of ['start', 'end']){
    $('clip-' + which).oninput = e => { delete e.target.dataset.exact; invalidateClip(); };
    $('clip-' + which).onchange = () => previewClip();
    $('clip-pick-' + which).onclick = () => setClipPick(clipPick === which ? null : which);
  }
  $('clip-panel').ontoggle = () => {
    syncButtons();
    $('clip-open').textContent = $('clip-panel').open ? t('ui.done') : t('ui.trim');
    if ($('clip-panel').open){ clipHandles.addTo(map); syncClipButtons(); return; }
    cancelClipMove();
    map.removeLayer(clipHandles);
    invalidateClip();
    setClipPick(null);
  };
  $('clip-play').onclick = () => useClip(true);
  $('clip-save').onclick = () => useClip(false);
}
