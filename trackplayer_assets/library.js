let recentTrack=null, multiple=false, deleting=false, anchor=null;
const selectedTracks=new Set();
function recents(){
  try {
    const ids=JSON.parse(localStorage.getItem('tp-recent'));
    return Array.isArray(ids)?ids:[];
  } catch {return [];}
}
function rememberTrack(id){
  localStorage.setItem('tp-recent',JSON.stringify([id,...recents().filter(x=>x!==id)].slice(0,100)));
}
function openTrack(track){
  if(deleting) return;
  return changeSource(async()=>{
    const j=await post('/api/tracks/load',{id:track.id});
    $('track-dialog').close();
    $('gcj').checked=j.from_gcj02;
    rememberTrack(j.id);
    await setSource(j.name,t('ui.from.library'),j.source_id,j.id,j.script,j.suffix);
  });
}
function updateSelection(){
  $('multi').textContent=multiple?t('ui.cancel'):t('ui.select');
  $('select-all').hidden=$('bulk-delete').hidden=!multiple;
  $('bulk-delete').disabled=!selectedTracks.size || deleting;
  $('bulk-delete').textContent=t('ui.delete')+' ('+selectedTracks.size+')';
  const inputs=[...$('lib-list').querySelectorAll('input[type=checkbox]')];
  $('select-all').textContent=inputs.length && inputs.every(i=>i.checked)?t('ui.deselect.all'):t('ui.select.all');
  $('select-all').disabled=!inputs.length || deleting;
}
function setMultiple(on){
  multiple=on;selectedTracks.clear();anchor=null;renderLibrary();
}
async function removeTracks(ids){
  if (!ids.length || deleting || sourceBusy) return;
  const targets=new Set(ids);
  const names=library.filter(item=>targets.has(item.id)).map(item=>item.name);
  const sample=names.slice(0,4).map(name=>{
    const chars=Array.from(name);
    return chars.length>40?chars.slice(0,25).join('')+'…'+chars.slice(-12).join(''):name;
  }).join('\n');
  if (!await ask(t('library.deleteCount',{n:ids.length}),sample+(names.length>4?'\n…':'')+'\n'+t('ui.this.cannot.be.undone'),t('ui.delete'),true)) return;
  deleting=true;
  $('track-dialog-close').disabled=$('file-block').inert=$('sec-lib').inert=true;
  const failed=[];
  try{
    for(const id of ids){
      try{
        await post('/api/tracks/delete',{id});
        selectedTracks.delete(id);
        if(libId===id){libId=null;rememberEditor();}
      }catch{failed.push(id);}
    }
    multiple=failed.length>0;
    if(failed.length)$('lib-search').value='';
    await loadLibrary();
    $('track-feedback').textContent=t('library.removed',{n:ids.length-failed.length})+
      (failed.length?' '+t('library.failed',{n:failed.length}):'');
  }finally{
    deleting=false;$('track-dialog-close').disabled=$('file-block').inert=$('sec-lib').inert=false;updateSelection();$('lib-search').focus();
  }
}
function renderLibrary(){
  const box=$('lib-list');box.replaceChildren();
  const query=$('lib-search').value.trim().toLocaleLowerCase();
  const tracks=library.filter(t=>t.name.toLocaleLowerCase().includes(query));
  const rank=new Map(recents().map((id,i)=>[id,i]));
  recentTrack=library.filter(t=>rank.has(t.id)).sort((a,b)=>rank.get(a.id)-rank.get(b.id))[0];
  $('recent').hidden=!recentTrack || hasTrack || playbackActive();
  if(recentTrack){
    $('recent').textContent=t('ui.recent')+' · '+recentTrack.name;
    $('recent').onclick=()=>openTrack(recentTrack);
  }
  const order=$('lib-sort').value;
  if(order==='recent') tracks.sort((a,b)=>(rank.get(a.id)??999)-(rank.get(b.id)??999));
  if(order==='name') tracks.sort((a,b)=>a.name.localeCompare(b.name,lang,{numeric:true}));
  if(order==='distance') tracks.sort((a,b)=>b.km-a.km);
  $('manage').hidden=!library.length;
  if(!tracks.length){
    const empty=document.createElement('div');empty.className='lib-empty';
    empty.textContent=query?t('ui.no.matching.tracks'):t('ui.no.saved.tracks.yet');box.append(empty);
  }
  const fragment=document.createDocumentFragment();
  for(const [index,track] of tracks.entries()){
    const row=document.createElement('div');row.className='lib-row';row.dataset.trackId=track.id;
    const open=document.createElement('button');open.className='lib-load ghost';
    open.textContent=track.name;open.title=track.name;
    const meta=document.createElement('span');meta.className='lib-meta';
    meta.textContent=[distanceLabel(track.km*1000),track.suffix.slice(1).toUpperCase(),track.has_script?t('ui.segments'):'',track.from_gcj02?'GCJ-02':''].filter(Boolean).join(' · ');
    const actions=document.createElement('div');actions.className='lib-actions';
    if(multiple){
      const check=document.createElement('input');check.type='checkbox';check.checked=selectedTracks.has(track.id);
      check.setAttribute('aria-label',track.name);
      check.onclick=e=>{
        const start=e.shiftKey && anchor!==null?anchor:index;
        const range=tracks.slice(Math.min(start,index),Math.max(start,index)+1);
        for(const item of range) check.checked?selectedTracks.add(item.id):selectedTracks.delete(item.id);
        for(const input of box.querySelectorAll('input')) input.checked=selectedTracks.has(input.closest('.lib-row').dataset.trackId);
        anchor=index;updateSelection();
      };
      open.onclick=e=>check.dispatchEvent(new MouseEvent('click',{bubbles:true,shiftKey:e.shiftKey}));
      actions.append(check);
    }else{
      open.onclick=()=>openTrack(track);
      const more=document.createElement('button');more.className='ghost icon';
      more.setAttribute('aria-label',t('ui.manage.track')+' · '+track.name);
      more.setAttribute('aria-haspopup','menu');icon(more,'more');
      more.onclick=()=>openMenu(more,[
        {label:t('ui.rename'),run:()=>renameTrack(row,track)},
        {label:t('ui.duplicate'),icon:'copy',run:()=>busy(more,async()=>{
          try{
            const copy=await post('/api/tracks/copy',{id:track.id,language:lang});
            await loadLibrary();$('track-feedback').textContent=t('library.copied',{name:copy.name});
          }catch(e){handleError(e);}
        })},
        {label:t('ui.delete'),icon:'remove',danger:true,run:()=>removeTracks([track.id])}
      ]);
      actions.append(more);
    }
    row.append(open,meta,actions);fragment.append(row);
  }
  box.append(fragment);anchor=null;updateSelection();
}
function initLibrary(){
  $('multi').onclick=()=>setMultiple(!multiple);
  $('select-all').onclick=()=>{
    const inputs=[...$('lib-list').querySelectorAll('input[type=checkbox]')];
    const value=!inputs.every(i=>i.checked);
    for(const el of inputs){
      const id=el.closest('.lib-row').dataset.trackId;
      el.checked=value;
      if(value)selectedTracks.add(id);else selectedTracks.delete(id);
    }
    updateSelection();
  };
  $('bulk-delete').onclick=()=>removeTracks([...selectedTracks]);
  $('track-dialog').addEventListener('cancel',e=>{if(deleting)e.preventDefault();});
  $('track-dialog').addEventListener('close',()=>{setMultiple(false);});
}
