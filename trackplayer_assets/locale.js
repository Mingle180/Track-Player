// The local server prefixes this script with locales.json. Only bind static template
// text, never names, log output or editable fields supplied by the user.
const savedLanguage=localStorage.getItem('tp-language');
let lang=['en','zh-CN'].includes(savedLanguage)?savedLanguage:
  (/^zh/i.test(navigator.language)?'zh-CN':'en');
function t(key, values={}){
  const item=messages[key];
  return (item?.[lang] || item?.en || key).replace(/\{(\w+)\}/g,(_,k)=>values[k]??'');
}
const labels=[];
function bindLabels(){
  const keys=new Map(Object.entries(messages).map(([key,v])=>[v['zh-CN'],key]));
  const walker=document.createTreeWalker($('app'),NodeFilter.SHOW_TEXT);
  while(walker.nextNode()){
    const node=walker.currentNode, value=node.data.trim(), key=keys.get(value);
    if(key) labels.push(()=>{if(node.isConnected) node.data=t(key);});
  }
  for(const el of document.querySelectorAll('#app *')){
    for(const attr of ['aria-label','data-tip','placeholder','title']){
      const key=keys.get(el.getAttribute(attr));
      if(key) labels.push(()=>el.setAttribute(attr,t(key)));
    }
  }
  applyLabels();
}
function applyLabels(){
  document.documentElement.lang=lang;
  $('log').dataset.empty=t('log.empty');
  for(const render of labels)render();
}
function translatePresets(){
  const aliases=new Map(['walk','run','cycle','drive'].map(k=>['map.'+k,messages['map.'+k]]).flatMap(
    ([k,v])=>Object.values(v).map(label=>[label,k])));
  for(const o of $('preset').options){
    const name=aliases.has(o.value)?t(aliases.get(o.value)):o.value;
    o.textContent=o.dataset.kmh?name+' · '+o.dataset.kmh+' km/h':t('ui.custom');
  }
}
function zoomLabels(){
  for(const dir of ['in','out']){
    const button=document.querySelector('.leaflet-control-zoom-'+dir);
    button.title=t(dir==='in'?'map.zoomIn':'map.zoomOut');
    button.setAttribute('aria-label',button.title);
  }
}
function renderSummary(){
  if(!previewSummary)return;
  const {meters,dur_s,n}=previewSummary;
  $('summary').textContent=distanceLabel(meters)+'  ·  '+byTime(dur_s)+'  ·  '+n.toLocaleString(lang)+' '+t('ui.samples');
}
const logKeys=Object.keys(messages).filter(k=>k.startsWith('log.'));
function logText(line){
  const match=/^Playback \| (\d+) points \| (.+) km \| (.+) s track$/.exec(line);
  if(match)return t('log.summary',{n:match[1],km:match[2],seconds:match[3]});
  const key=logKeys.find(k=>messages[k].en===line);
  return key?t(key):errorMessage(new Error(line));
}
function switchLanguage(value){
  lang=value;localStorage.setItem('tp-language',lang);
  applyLabels();translatePresets();zoomLabels();refreshTileLabels();
  renderDevices();
  if(devicePayload)showWifiStatus(devicePayload);
  if(hasTrack){
    $('source-action').textContent=t('ui.change');
    if(!previewSummary)$('summary').textContent=t(scriptOn?'ui.check.your.segments':'ui.check.playback.settings');
  }else{
    $('source-action').textContent=t('ui.import');
    $('upload-name').textContent=t('ui.choose.track');
    $('summary').textContent=t('track.formats');
  }
  $('clip-open').textContent=$('clip-panel').open?t('ui.done'):t('ui.trim');
  $('add-leg').textContent=picking?t('ui.cancel.picking'):t('ui.add.segment');
  if(drawing)renderDrawingLabels(true);
  if(startMarker)startMarker.getElement().textContent=endMarker?t('marker.start'):t('ui.loop');
  if(endMarker)endMarker.getElement().textContent=t('marker.end');
  for(const handle of document.querySelectorAll('.clip-handle')){
    handle.textContent=t(handle.classList.contains('clip-handle-start')?'marker.start':'marker.end');
    handle.title=t('ui.drag.the.v0.handle',{v0:handle.textContent});
    handle.setAttribute('aria-label',handle.title);
  }
  if(clipResult){
    renderClipDetails(clipResult.data);
    $('clip-end').placeholder=clipResult.data.end_m.toFixed(2);
  }
  if(clipPick)$('clip-note').textContent=t('clip.pick',{end:t(clipPick==='start'?'ui.start':'ui.end')});
  legHint();
  for(const [i,row] of [...$('legs').children].entries()){
    const seg=shownSegments[i],stay=legs[i].type==='stay',button=row.querySelector('.leg-k');
    button.textContent=t(stay?'segment.stay':'ui.move')+(seg?' · '+byTime(seg.duration_s):'');
    button.dataset.tip=t('ui.locate.on.map');
    row.querySelector('.icon').setAttribute('aria-label',t('leg.remove',{n:i+1}));
    const units=row.querySelectorAll('.unit');
    units[0].textContent=t(stay?'unit.seconds':'segment.toMeters');
    units[1].textContent=stay?t('ui.jitter.m'):'m/s';
  }
  for(const el of $('log').children)el.textContent=logText(el.dataset.line);
  for(const input of $('legs').querySelectorAll('input'))input.setAttribute('aria-label',input.nextElementSibling.textContent);
  renderSummary();renderLibrary();displayDraft();checkInputs();setStatus(curState);
}
