
let pendingClear = false;

function playbackActive(){
  return ['playing', 'paused', 'stopping'].includes(curState);
}
function syncClearButtons(active, locked, deviceSelected){
  $('stop').hidden = !active;
  $('stop').disabled = !active || locked || curState === 'stopping';
  $('clear').hidden = active;
  $('clear').disabled = active || locked || !deviceSelected;
}
function renderClearStatus(){
  const selected = $('device').selectedOptions[0];
  const status = selected?.dataset.clearStatus;
  const el = $('clear-status');
  const text = {
    pending:t('ui.clear.pending.reconnect.the.same'),
    sent:t('ui.stop.command.sent.verify.your')
  };
  const otherPending = pendingClear && status !== 'pending' ? t('ui.clear.pending.reconnect.and.select') : '';
  el.textContent = playbackActive() || !connected || detecting || restoring ? '' : [text[status], otherPending].filter(Boolean).join(' ');
  el.hidden = !el.textContent;
}
function updateClearStatus(udid, status, anyPending){
  if (typeof anyPending === 'boolean') pendingClear = anyPending;
  const option = [...$('device').options].find(o => o.value === udid);
  if (option) option.dataset.clearStatus = status;
  renderClearStatus();
}
async function clearSimulation(){
  const active = playbackActive();
  const udid = $('device').value;
  restoring = true;
  syncButtons(); renderChip();
  try {
    if (active){ await post('/api/stop', {}); return; }
    const data = await post('/api/clear', {udid});
    if (data.clear_status === 'sent'){
      $('connection-error')?.remove();
      updateClearStatus(udid, 'sent');
    }
  } catch (e){
    if (e.message === 'clear is pending; reconnect the iPhone and retry') updateClearStatus(udid, 'pending');
    handleError(e);
  } finally {
    restoring = false;
    syncButtons(); renderChip();
  }
}
function showWifiStatus(payload){
  const {wifi, discovery, devices} = payload;
  pendingClear = !!payload.clear_pending;
  const hints = {
    ready:t('ui.direct.connection.verified'),
    usb_preferred:t('ui.using.usb.unplug.and.refresh'),
    unreachable:t('ui.saved.ip.unavailable.check.wi'),
    pairing_failed:t('ui.pairing.failed.reconnect.via.usb'),
    device_changed:t('ui.a.different.device.uses.this'),
    error:t('ui.could.not.verify.the.saved')
  };
  const status = $('wifi-status');
  const discoveryHint = discovery === 'unavailable' ? t('ui.apple.mobile.device.service.is') : t('ui.no.iphone.found');
  status.textContent = wifi ? hints[wifi.status] : discovery === 'unavailable' ? discoveryHint : '';
  status.hidden = !status.textContent;
  if (wifi && !$('wifi-host').value) $('wifi-host').value = wifi.host;
}
function wifiBusy(){
  return $('wifi-enable').hasAttribute('aria-busy') || $('wifi-connect').hasAttribute('aria-busy');
}
function syncWifiButtons(locked){
  for (const id of ['wifi-enable', 'wifi-connect', 'wifi-host']) $(id).disabled = locked;
}
function deviceLabel(device){
  const connection = device.wifi_host ? t('ui.wi.fi.direct') : device.connection === 'Network' ? 'Wi-Fi' : device.connection;
  return [device.name || 'iPhone',device.ios && 'iOS ' + device.ios,connection].filter(Boolean).join(' · ');
}
function initWifi(){
  Object.assign(errorsByMessage, {
    'enter a private IPv4 address for the iPhone':'ui.enter.a.private.ipv4.address',
    'could not connect to a trusted iPhone at this IP':'ui.check.the.address.wi.fi',
    'iPhone address unreachable':'ui.check.the.ip.and.make',
    'clear is pending; reconnect the iPhone and retry':'ui.reconnect.the.iphone.and.choose',
    'this iPhone is already controlled by another Track Player session':'ui.another.session.is.using.this',
    'the selected iPhone is not the active playback device':'ui.select.the.device.that.is',
    'trust this computer over USB before connecting by IP':'ui.connect.via.usb.and.trust',
    'update Track Player dependencies to connect by IP':'ui.update.dependencies.to.enable.direct',
    'a different device is using this Wi-Fi address':'ui.another.device.is.using.this',
    'stop playback before connecting by IP':'ui.stop.playback.before.connecting'
  });
  $('stop').onclick = $('clear').onclick = clearSimulation;
  $('wifi-enable').onclick = async () => {
    const target = $('device').value;
    if (!await ask(t('device.confirmWifi'),t('ui.allow.this.computer.to.connect'),t('ui.enable'))) return;
    if (!target || target !== $('device').value || $('wifi-enable').disabled) return;
    return busy($('wifi-enable'), async () => {
      syncButtons();
      try {
        await post('/api/devices/wifi', {udid:$('device').value});
        wifiMessage(t('ui.wi.fi.enabled.unplug.usb'));
      } catch(e){ wifiMessage(errorMessage(e)); }
    }).finally(syncButtons);
  };
  $('wifi-form').onsubmit = event => {
    event.preventDefault();
    if ($('wifi-connect').disabled) return;
    if(!$('wifi-host').value.trim()){
      wifiMessage(t('ui.enter.a.private.ipv4.address'));
      $('wifi-host').focus();
      return;
    }
    wifiMessage(t('ui.connecting'));
    return busy($('wifi-connect'), async () => {
      syncButtons();
      try {
        const {udid} = await post('/api/devices/wifi/connect', {host:$('wifi-host').value});
        await refreshDevices(udid);
        if ($('device').value === udid) wifiMessage(t('ui.connected'));
      } catch(e){ wifiMessage(errorMessage(e)); }
    }).finally(syncButtons);
  };
}
