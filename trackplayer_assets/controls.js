// One menu in the top layer. Native selects remain the source of values and change events.
const selects = new Map();
let activeMenu;
function closeMenu(restore=true){
  if (!activeMenu) return;
  const {panel, trigger} = activeMenu;
  activeMenu = null;
  trigger.setAttribute('aria-expanded','false');
  trigger.removeAttribute('aria-controls');
  panel.remove();
  if (restore && trigger.isConnected) trigger.focus({preventScroll:true});
}
function openMenu(trigger, items, selected=-1, role='menu'){
  if (activeMenu?.trigger === trigger){ closeMenu(); return; }
  closeMenu(false);
  const panel = document.createElement('div');
  panel.className = 'popover';
  panel.id = 'current-menu';
  panel.setAttribute('role',role);
  panel.setAttribute('aria-label',trigger.getAttribute('aria-label') || trigger.textContent);
  if (panel.showPopover) panel.popover = 'manual';
  trigger.setAttribute('aria-expanded','true');
  trigger.setAttribute('aria-controls',panel.id);
  activeMenu = {panel,trigger};
  for (const [index,item] of items.entries()){
    const button = document.createElement('button');
    button.type = 'button';
    button.tabIndex = -1;
    button.className = 'ghost' + (item.danger ? ' destructive' : '');
    button.setAttribute('role',role === 'menu' ? 'menuitem' : 'option');
    if (role === 'listbox') button.setAttribute('aria-selected', String(selected === index));
    if (item.icon) icon(button,item.icon);
    const label = document.createElement('span');
    label.textContent = item.label;
    if(item.label.length>48)button.title=item.label;
    button.append(label);
    if (selected === index) icon(button,'check');
    button.onclick = () => { closeMenu(); item.run(); };
    panel.append(button);
  }
  (trigger.closest('dialog') || document.body).append(panel);
  panel.showPopover?.();
  const rect = trigger.getBoundingClientRect();
  const below = innerHeight - rect.bottom - 14, above = rect.top - 14;
  panel.style.minWidth = Math.min(innerWidth-24,Math.max(180,rect.width))+'px';
  panel.style.maxHeight = Math.max(above,below)+'px';
  panel.style.left = Math.max(10,Math.min(rect.left,innerWidth-panel.offsetWidth-10))+'px';
  panel.style.top = (panel.offsetHeight > below && above > below ? rect.top-panel.offsetHeight-6 : rect.bottom+6)+'px';
  const focus = index => {
    const el = panel.children[(index+items.length)%items.length];
    el?.focus({preventScroll:true});
    el?.scrollIntoView({block:'nearest'});
  };
  focus(Math.max(0,selected));
  panel.onkeydown = e => {
    const i = [...panel.children].indexOf(document.activeElement);
    const keys = {ArrowDown:i+1, ArrowUp:i-1, Home:0, End:items.length-1};
    if (e.key === 'Tab'){ closeMenu(); return; }
    if (!(e.key in keys) && e.key !== 'Escape') return;
    e.preventDefault(); e.stopPropagation();
    if (e.key === 'Escape') closeMenu(); else focus(keys[e.key]);
  };
}
function syncMenus(){
  for (const [select,button] of selects){
    const item=select.selectedOptions[0];
    const text=item?.textContent || select.getAttribute('aria-label');
    if(button.firstElementChild.textContent!==text)button.firstElementChild.textContent=text;
    button.setAttribute('aria-label',select.getAttribute('aria-label')+' · '+text);
    button.disabled=select.disabled;
    button.hidden=select.id==='device' && !devices.length;
    if (select.id==='device') button.classList.toggle('identified',!!select.value);
  }
}
function menuSelect(select){
  const button = document.createElement('button');
  button.type='button'; button.className='select-btn';
  button.id=select.id+'-menu';
  button.setAttribute('aria-haspopup','listbox');
  button.setAttribute('aria-expanded','false');
  button.append(document.createElement('span'));
  const arrow=document.createElement('span'); icon(arrow,'down'); button.append(arrow);
  select.hidden=true;
  select.after(button);
  selects.set(select,button);
  button.onmouseenter=()=>{
    const label=button.firstElementChild;
    if(label.scrollWidth>label.clientWidth)button.title=label.textContent;
    else button.removeAttribute('title');
  };
  button.onclick=()=>{
    const options=[...select.options].filter(o=>!o.disabled);
    openMenu(button, options.map(o=>({label:o.textContent,run(){
      select.value=o.value;
      select.dispatchEvent(new Event('change',{bubbles:true}));
      syncMenus();
    }})),options.indexOf(select.selectedOptions[0]),'listbox');
  };
  button.onkeydown=e=>{
    if (['ArrowDown','ArrowUp'].includes(e.key)){e.preventDefault();button.click();}
  };
  select.addEventListener('change',syncMenus);
}
function ask(question, details, action, danger=false){
  const dialog=$('confirm-dialog');
  if (dialog.open) return Promise.resolve(false);
  $('question').textContent=question;
  $('consequence').textContent=details;
  $('confirm-action').className=danger?'danger':'primary';
  $('confirm-action').textContent=action;
  dialog.returnValue='no';
  dialog.showModal();
  return new Promise(resolve=>dialog.addEventListener('close',()=>resolve(dialog.returnValue==='yes'),{once:true}));
}
function settings(pane){
  closeDrawer(false);
  for (const button of $('categories').children){
    const active=button.dataset.pane===pane;
    button.setAttribute('aria-pressed',String(active));
    $(button.dataset.pane).hidden=!active;
  }
  if (!$('settings').open) $('settings').showModal();
}
let preferredDevice='',devices=[],discovering=false,devicePayload;
function wifiMessage(text){
  $('wifi-status').hidden=!text;
  $('wifi-status').textContent=text;
}
function showDevice(){
  const id=$('device').value;
  const device=devices.find(d=>d.udid===id);
  $('dev-name').textContent=device?deviceLabel(device):'';
  $('dev-name').parentNode.hidden=!device;
  $('udid-copy').disabled=!device;
  $('wifi-enable').hidden=device?.connection!=='USB';
  $('devhint').hidden=!!devices.length;
  $('devhint').textContent=preferredDevice?t('ui.device.disconnected.waiting.to.reconnect'):t('ui.connect.via.usb.and.unlock');
  $('connect-options').textContent=device?t('ui.connection.settings'):t('ui.connection.options');
  syncMenus();
  renderClearStatus();
}
function renderDevices(){
  const sel=$('device');
  const prev=session?.udid || preferredDevice || sel.value;
  const chosen=devices.find(d=>d.udid===prev) || (!prev && devices.length===1 ? devices[0] : null);
  if (activeMenu?.trigger===selects.get(sel)) closeMenu();
  sel.replaceChildren();
  if (!chosen) sel.add(new Option(t('ui.choose.device'),'',true,true));
  for(const d of devices){
    const o=new Option(deviceLabel(d),d.udid);
    o.dataset.connection=d.connection;
    o.dataset.clearStatus=d.clear_status||'';
    sel.add(o);
  }
  if (chosen) sel.value=preferredDevice=chosen.udid;
  showDevice();
}
async function refreshDevices(preferred, centerOnSaved=false, automatic=false){
  if (discovering || (automatic && (playbackActive() || starting || restoring || wifiBusy() || document.hidden))) return;
  discovering=true;
  if (!automatic){
    detecting=true; $('device-card').classList.add('loading');
    renderChip();syncButtons();
  }
  try {
    const j=await api('/api/devices?map_crs=wgs84'+(automatic?'&auto=1':''));
    if (automatic && (playbackActive() || starting || restoring || wifiBusy())) return;
    const changed=JSON.stringify(devices)!==JSON.stringify(j.devices);
    devicePayload=j;
    devices=j.devices;
    if (preferred) preferredDevice=preferred;
    if (!automatic || changed) renderDevices();
    showWifiStatus(j);
    if (centerOnSaved && j.last_point && !marker && !hasTrack && !session) map.setView(j.last_point,16,{animate:false});
  }catch(e){
    devices=[];renderDevices();
    $('devhint').textContent=t('ui.device.status.unknown.refresh.to');
    if (!automatic) handleError(e);
  }finally{
    discovering=false;detecting=false;
    $('device-card').classList.remove('loading');
    renderChip();syncButtons();
  }
}
let discoveryTimer;
function scheduleDiscovery(){
  clearTimeout(discoveryTimer);
  const seconds=Number($('discovery').value);
  if (!seconds || document.hidden) return;
  discoveryTimer=setTimeout(async()=>{
    if (connected && !playbackActive() && !starting && !restoring && !wifiBusy() &&
        !document.hidden && !$('settings').open && !activeMenu) await refreshDevices(null,false,true);
    scheduleDiscovery();
  },seconds*1000);
}
function initControls(){
  Object.assign(icons,{
    down:'M6 9l6 6 6-6',right:'M9 6l6 6-6 6',check:'M4 12l5 5 11-11',close:'M6 6l12 12M6 18L18 6',
    plus:'M5 12h14M12 5v14',copy:'M8 8h12v13H8zM4 16V3h11',more:'M5 12h.5M12 12h.5M19 12h.5',
    remove:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7',
    locate:'M4 12a8 8 0 1 1 16 0 8 8 0 1 1-16 0M2 12h4m12 0h4M12 2v4m0 12v4'
  });
  for(const [id,key] of Object.entries({'preferences':'settings','settings-close':'close','log-copy':'copy','discard':'close'})) icon($(id),key);
  for (const el of document.querySelectorAll('.caret')){el.replaceChildren();icon(el,'right');}
  $('language').value=lang;
  const saved=localStorage.getItem('tp-discovery');
  $('discovery').value=['0','15','30'].includes(saved)?saved:'15';
  $('discovery').onchange=()=>{localStorage.setItem('tp-discovery',$('discovery').value);scheduleDiscovery();};
  document.addEventListener('visibilitychange',scheduleDiscovery);
  scheduleDiscovery();
  $('language').onchange=e=>switchLanguage(e.target.value);
  $('preferences').onclick=()=>settings('general');
  $('connect-options').onclick=()=>settings('connections');
  $('settings-close').onclick=()=>$('settings').close();
  for(const button of $('categories').children) button.onclick=()=>settings(button.dataset.pane);
  for(const select of document.querySelectorAll('select')) menuSelect(select);
  syncMenus();
  $('add-leg').onclick=()=>{
    if (picking){setPicking(false);return;}
    const ids=sourceM>cursorM()?['leg-move','leg-pick','leg-end','leg-stay']:['leg-stay'];
    openMenu($('add-leg'),ids.map(id=>({label:$(id).textContent,run:()=>$(id).click()})));
  };
  let dismissOnMap=false;
  document.addEventListener('pointerdown',e=>{
    dismissOnMap=false;
    if (activeMenu && !activeMenu.panel.contains(e.target) && !activeMenu.trigger.contains(e.target)){
      closeMenu(false);
      if (e.target.closest('#map')){ dismissOnMap=true;e.stopPropagation();e.preventDefault(); }
    }
  },true);
  document.addEventListener('click',e=>{
    if(dismissOnMap && e.target.closest('#map')){
      dismissOnMap=false;e.preventDefault();e.stopPropagation();
    }
  },true);
  document.addEventListener('scroll',e=>{if(activeMenu && e.target!==activeMenu.panel) closeMenu();},true);
  window.addEventListener('resize',()=>closeMenu());
  document.addEventListener('close',e=>{
    closeMenu(false);
    if(e.target.contains($('toast-root')))document.body.append($('toast-root'));
  },true);
}
