// Private to this browser origin. No device, IP, key or playback commands are stored.
let draftDB, draftTimer, draftRecord, rawSource, restoringDraft=false, draftEpoch=0;
const enabledDraft=()=>$('autosave').checked && !!draftDB;
function readDraft(){
  return new Promise((resolve,reject)=>{
    const req=draftDB.transaction('editor').objectStore('editor').get('latest');
    req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error);
  });
}
function displayDraft(){
  const exists=!!draftRecord;
  $('draft-banner').hidden=!exists || hasTrack || !!session || drawing;
  $('forget-draft').hidden=!exists;
  $('recover').disabled=!draftRecord?.valid || playbackActive() || starting || sourceBusy;
  if(exists) $('recover').textContent=draftRecord.valid?t('ui.resume.draft')+' · '+draftRecord.name:t('ui.draft.unavailable');
}
function draftValid(d){
  return d?.version===1 && typeof d.revision==='string' && typeof d.gcj==='boolean' &&
    ['speed','scale','repeat','duration'].every(k=>typeof d.fields?.[k]==='string') && typeof d.name==='string' && d.name.length>0 &&
    ['speed','scale'].includes(d.mode) && d.fields && typeof d.fields.preset==='string' &&
    Array.isArray(d.script) && d.script.every(l=>l && (l.type==='move'?
      Number.isFinite(l.to_m)&&l.to_m>0&&Number.isFinite(l.speed)&&l.speed>0:l.type==='stay'&&Number.isInteger(l.seconds)&&l.seconds>0&&Number.isFinite(l.jitter??0)&&(l.jitter??0)>=0)) &&
    Array.isArray(d.drawn) && d.drawn.every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite)&&Math.abs(p[0])<=90&&Math.abs(p[1])<=180) &&
    (!d.clip || (Array.isArray(d.clip)&&d.clip.length===2&&d.clip.every(v=>typeof v==='string'))) &&
    ((d.blob instanceof Blob && d.blob.size && /^\.(gpx|kml|json|geojson)$/.test(d.suffix)) || (!d.blob && d.drawn.length>0));
}
function stageDraft(){
  clearTimeout(draftTimer);draftTimer=null;
  if(!enabledDraft() || restoringDraft || playbackActive())return;
  draftTimer=setTimeout(flushDraft,500);
}
function flushDraft(){
  clearTimeout(draftTimer);draftTimer=null;
  if(!enabledDraft() || restoringDraft || playbackActive() || (!hasTrack&&!drawnPts.length)) return;
  if(hasTrack && (!rawSource || rawSource.id!==sourceId || !previewSummary || (scriptOn&&legs.length&&!scriptReady)))return;
  const fields={};
  for(const key of ['preset','speed','scale','repeat','duration']) fields[key]=$(key).value;
  const value={version:1,revision:crypto.randomUUID(),valid:true,fields,mode,gcj:$('gcj').checked,
    script:scriptOn?structuredClone(legs):[],scriptOn,drawn:structuredClone(drawnPts),
    clip:$('clip-panel').open?['clip-start','clip-end'].map(k=>$(k).dataset.exact??$(k).value):null,
    name:hasTrack?$('upload-name').textContent:'Sketch.gpx',blob:hasTrack?rawSource.blob:null,suffix:rawSource?.suffix};
  updateDraft(value);
}
function updateDraft(value){
  const previous=draftRecord;
  const tx=draftDB.transaction('editor','readwrite'), store=tx.objectStore('editor');
  const req=store.get('latest');
  req.onsuccess=()=>{
    if(req.result?.revision!==previous?.revision){tx.abort();return;}
    if(value)store.put(value,'latest');else store.delete('latest');
  };
  draftRecord=value;
  tx.oncomplete=displayDraft;
  tx.onabort=async()=>{
    try{
      const current=await readDraft();
      draftRecord=current && {...current,valid:draftValid(current)};
    }catch{draftRecord=null;}
    $('autosave').checked=false;
    displayDraft();
    toast(t('ui.could.not.save.check.other'),'err');
  };
}
async function captureSource(id,suffix){
  const epoch=++draftEpoch;
  rawSource=null;
  if(!enabledDraft() || !id)return;
  try{
    const res=await fetch('/api/draft/source',{method:'POST',body:JSON.stringify({source_id:id})});
    if(!res.ok) throw Error();
    const blob=await res.blob();
    if(epoch===draftEpoch && id===sourceId){rawSource={id,blob,suffix};stageDraft();}
  }catch{if(id===sourceId)toast(t('ui.could.not.save.the.draft'),'err');}
}
async function discardDraft(){
  const detail=hasTrack || drawnPts.length?'draft.discardActive':'ui.this.removes.the.browser.draft';
  if(!await ask(t('draft.confirmDiscard'),t(detail),t('ui.discard.draft'),true))return;
  clearTimeout(draftTimer);draftEpoch++;
  updateDraft(null);
  if(hasTrack || drawnPts.length){$('autosave').checked=false;localStorage.setItem('tp-autosave','0');}
}
async function restoreRange(values){
  $('clip-start').value=values[0];$('clip-end').value=values[1];
  $('clip-panel').hidden=false;$('clip-panel').open=true;
  await previewClip();
}
async function recoverDraft(){
  const d=draftRecord;
  if(!draftValid(d) || playbackActive() || hasTrack || starting)return;
  await changeSource(async()=>{
    restoringDraft=true;
    try{
      await configReady;
      if(![...$('preset').options].some(o=>o.value===d.fields.preset)) throw Error(t('ui.this.speed.preset.has.changed'));
      let result;
      if(d.blob)result=await api('/api/track?name='+encodeURIComponent('draft'+d.suffix),{method:'POST',body:d.blob});
      for(const key of ['preset','speed','scale','repeat','duration'])$(key).value=d.fields[key]??'';
      $('gcj').checked=d.gcj;setMode(d.mode);
      if(result){
        await setSource(d.name,t('ui.draft'),result.source_id,null,structuredClone(d.script),d.suffix);
        if(d.scriptOn && !d.script.length)await setScriptOn(true);
        if(d.clip)await restoreRange(d.clip);
      }
      if(d.drawn.length && !playbackActive()){
        drawnPts=structuredClone(d.drawn);setDrawing(true);redrawDrawn();
        if(drawnLine)map.fitBounds(drawnLine.getBounds(),{padding:[60,60],maxZoom:18});
        else map.setView(drawnPts[0],16);
      }
      displayDraft();
    }finally{restoringDraft=false;}
  });
}
function initDraft(){
  $('autosave').checked=localStorage.getItem('tp-autosave')!=='0';
  $('autosave').onchange=()=>{
    localStorage.setItem('tp-autosave',$('autosave').checked?'1':'0');
    if(enabledDraft()){captureSource(sourceId,currentSuffix);stageDraft();}
  };
  $('recover').onclick=recoverDraft;
  $('discard').onclick=$('forget-draft').onclick=discardDraft;
  $('clip-panel').addEventListener('toggle',rememberEditor);
  const unavailable=()=>{$('autosave').checked=false;$('autosave').disabled=true;displayDraft();};
  try{
    const req=indexedDB.open('track-player-editor',1);
    req.onupgradeneeded=()=>req.result.createObjectStore('editor');
    req.onerror=unavailable;
    req.onsuccess=async()=>{
      draftDB=req.result;
      try{
        draftRecord=await readDraft();
        if(draftRecord!==undefined) draftRecord=draftValid(draftRecord)
          ? {...draftRecord,valid:true} : {valid:false,revision:draftRecord?.revision};
        displayDraft();
        if(hasTrack&&!rawSource)captureSource(sourceId,currentSuffix);
      }catch{unavailable();}
    };
  }catch{unavailable();}
  window.addEventListener('pagehide',()=>{if(draftTimer)flushDraft();});
}
