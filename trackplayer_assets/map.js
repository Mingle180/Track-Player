
const initialTileProvider = localStorage.getItem('tp-tile-provider');
let amapProjection = initialTileProvider === 'amap';
const baseMapCRS = L.CRS.EPSG3857;

function shiftForAmap({lat, lng}){
  const localLng = L.Util.wrapNum(lng, [-180,180], true);
  if (!(localLng > 73.66 && localLng < 135.05 && lat > 3.86 && lat < 53.55)) return L.latLng(lat, lng);
  // Same GCJ-02 transform as trackprep.py, applied only inside AMap's projection.
  const x = localLng - 105, y = lat - 35, pi = Math.PI, sin = Math.sin;
  const root = Math.sqrt(Math.abs(x));
  const pair = (a, b, u, v) => (a * sin(u * pi) + b * sin(v * pi)) * 2 / 3;
  const common = pair(20, 20, 6*x, 2*x);
  const dLat = -100 + 2*x + 3*y + .2*y*y + .1*x*y + .2*root + common
    + pair(20, 40, y, y/3) + pair(160, 320, y/12, y/30);
  const dLng = 300 + x + 2*y + .1*x*x + .1*x*y + .1*root + common
    + pair(20, 40, x, x/3) + pair(150, 300, x/12, x/30);
  const axis = 6378245, eccentricity = .00669342162296594323;
  const rad = lat * pi / 180, magic = 1 - eccentricity * sin(rad)**2, sqrt = Math.sqrt(magic);
  return L.latLng(lat + dLat * 180 / (axis * (1 - eccentricity) / (magic * sqrt) * pi),
                  lng + dLng * 180 / (axis / sqrt * Math.cos(rad) * pi));
}
function unshiftFromAmap(point){
  let guess = point;
  for (let i = 0; i < 3; i++){
    const shifted = shiftForAmap(guess);
    guess = L.latLng(guess.lat + point.lat - shifted.lat, guess.lng + point.lng - shifted.lng);
  }
  return guess;
}
const trackMapCRS = Object.assign({}, baseMapCRS, {
  latLngToPoint(point, zoom){ return baseMapCRS.latLngToPoint(amapProjection ? shiftForAmap(point) : point, zoom); },
  pointToLatLng(pixel, zoom){
    const point = baseMapCRS.pointToLatLng(pixel, zoom);
    return amapProjection ? unshiftFromAmap(point) : point;
  }
});
function nearestLongitude(lon, reference){
  return lon + 360 * Math.round((reference - lon) / 360);
}
function sourceLongitude(){
  return trackLine ? trackLine.getBounds().getCenter().lng : map.getCenter().lng;
}
function mapLine(points, reference = map.getCenter().lng){
  return points.map(([lat, lon]) => {
    reference = nearestLongitude(lon, reference);
    return [lat, reference];
  });
}
function mapInput(point){
  const {lat, lng} = point.wrap();
  return {lat, lon:lng, map_crs:'wgs84'};
}

function initTiles(map){
  const globalURL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
  const amapURL = 'https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}';
  const satelliteURL = 'https://api.maptiler.com/maps/hybrid-v4/256/{z}/{x}/{y}.jpg';
  const options = {maxZoom:19, updateWhenIdle:false, updateWhenZooming:false, updateInterval:100, keepBuffer:3,
                   referrerPolicy:'strict-origin-when-cross-origin'};
  const osm = '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
  const satelliteAttribution = '© <a href="https://www.maptiler.com/copyright/">MapTiler</a> · ' + osm;
  const mode = $('tile-mode'), provider = $('tile-provider'), notice = $('tile-notice'), retry = $('tile-retry');
  const settings = $('satellite-settings'), form = $('satellite-form'), keyField = $('satellite-key');
  const credit = $('satellite-credit'), logo = credit.querySelector('img'), removeKey = $('satellite-remove');
  const keyStorage = 'tp-maptiler-key';
  let offlinePreview = localStorage.getItem('tp-offline-map') === '1';
  let satelliteKey = localStorage.getItem(keyStorage) || '';
  let failed = false, satelliteFailed = false, started = performance.now();
  let tiles, activeProvider;

  function render(){
    const offline = navigator.onLine === false;
    let reason = '';
    if (offlinePreview) reason = 'offline';
    else if (offline) reason = t('ui.browser.offline');
    else if (failed) reason = t('ui.map.unavailable');
    if (!reason && !map.hasLayer(tiles)) tiles.addTo(map);
    if (reason && map.hasLayer(tiles)) map.removeLayer(tiles);
    const wantsSatellite = provider.value === 'satellite';
    const showCredit = !reason && activeProvider === 'satellite';
    credit.hidden = !showCredit;
    if (showCredit && !logo.hasAttribute('src')) logo.src = 'https://api.maptiler.com/resources/logo.svg';
    map.getContainer().classList.toggle('satellite-map', showCredit);
    settings.hidden = !wantsSatellite;
    removeKey.hidden = !satelliteKey;
    if (offlinePreview) notice.textContent = '';
    else if (reason) notice.textContent = reason + t('ui.using.the.offline.grid');
    else if (wantsSatellite && !satelliteKey) notice.textContent = t('ui.enter.a.maptiler.api.key');
    else if (wantsSatellite && satelliteFailed) notice.textContent = t('ui.satellite.unavailable.using.the.street');
    else notice.textContent = '';
    notice.hidden = !notice.textContent;
    mode.setAttribute('aria-pressed', String(offlinePreview));
    retry.hidden = offlinePreview || offline || !(failed || satelliteFailed);
  }
  window.refreshTileLabels=render;
  function check(){
    const container = tiles.getContainer();
    if (!container || !map.hasLayer(tiles)) return;
    const view = map.getContainer().getBoundingClientRect();
    const imgs = [...container.querySelectorAll('img.leaflet-tile')].filter(img => {
      const tile = img.getBoundingClientRect();
      return tile.left < view.right && tile.right > view.left && tile.top < view.bottom && tile.bottom > view.top;
    });
    if (!imgs.length || imgs.some(img => img.complete && img.naturalWidth > 0)) return;
    if (!imgs.every(img => img.complete) && performance.now() - started <= 12000) return;
    if (activeProvider === 'satellite'){
      satelliteFailed = true;
      selectTiles();
    } else {
      failed = true;
      render();
    }
  }
  function retryTiles(){
    failed = false;
    started = performance.now();
    if (provider.value === 'satellite' && satelliteFailed){
      satelliteFailed = false;
      selectTiles();
      return;
    }
    if (map.hasLayer(tiles)) tiles.redraw();
    render();
  }
  function selectTiles(force = false){
    const requested = provider.value;
    const next = requested === 'satellite' && (!satelliteKey || satelliteFailed) ? 'global' : requested;
    if (next === activeProvider && !force){ render(); return; }
    if (tiles && map.hasLayer(tiles)) map.removeLayer(tiles);
    const center = map.getCenter();
    const nextAmap = next === 'amap';
    if (amapProjection !== nextAmap){
      amapProjection = nextAmap;
      map.setView(center, map.getZoom(), {reset:true});
    }
    failed = false;
    activeProvider = next;
    if (nextAmap) tiles = L.tileLayer(amapURL, {...options, subdomains:'1234', maxNativeZoom:18, attribution:t('map.credit')});
    else if (next === 'satellite') tiles = L.tileLayer(satelliteURL + '?key=' + encodeURIComponent(satelliteKey),
      {...options, attribution:satelliteAttribution});
    else tiles = L.tileLayer(globalURL, {...options, attribution:osm});
    const layer = tiles;
    layer.on('loading', () => { if (tiles === layer) started = performance.now(); });
    // Leave Leaflet's tile-load handler before removing its layer.
    layer.on('load', () => queueMicrotask(() => { if (tiles === layer) check(); }));
    render();
  }
  function chooseProvider(){
    satelliteFailed = false;
    settings.open = provider.value === 'satellite' && !satelliteKey;
    selectTiles();
  }
  provider.value = ['global', 'amap', 'satellite'].includes(initialTileProvider) ? initialTileProvider : 'global';
  provider.onchange = () => {
    localStorage.setItem('tp-tile-provider', provider.value);
    chooseProvider();
  };
  function resetKeyField(){
    keyField.setCustomValidity('');
    keyField.setAttribute('aria-invalid', 'false');
  }
  keyField.oninput = resetKeyField;
  keyField.oninvalid = () => keyField.setAttribute('aria-invalid', 'true');
  resetKeyField();
  form.onsubmit = event => {
    event.preventDefault();
    const key = keyField.value.trim();
    if (!key){
      keyField.setCustomValidity(t('map.keyRequired'));
      keyField.setAttribute('aria-invalid','true');
      toast(keyField.validationMessage,'err');
      keyField.focus();
      return;
    }
    const changed = satelliteKey !== key;
    satelliteKey = key;
    localStorage.setItem(keyStorage, key);
    keyField.value = '';
    settings.open = false;
    $('satellite-title').focus();
    satelliteFailed = false;
    selectTiles(changed && activeProvider === 'satellite');
  };
  removeKey.onclick = () => {
    satelliteKey = '';
    localStorage.removeItem(keyStorage);
    keyField.value = '';
    resetKeyField();
    chooseProvider();
    keyField.focus();
  };
  retry.onclick = retryTiles;
  mode.onclick = () => {
    offlinePreview = !offlinePreview;
    localStorage.setItem('tp-offline-map', offlinePreview ? '1' : '0');
    failed = false;
    render();
  };
  window.addEventListener('offline', render);
  window.addEventListener('online', retryTiles);
  setInterval(check, 2000);
  chooseProvider();
}
