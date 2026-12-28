import { all, forDevice, get, pendingIds, put, saveCapture } from './storage.js';
import { activity, downloadRanch, flush, identifier, pair } from './sync.js';
import { encodePhoto, estimateKg } from './camera.js';

const $ = (id) => document.getElementById(id);
const fmt = new Intl.NumberFormat('es-MX', { maximumFractionDigits: 1 });
const local = { id: 'private', name: 'Pruebas privadas' };
const devices = new Map([[local.id, local]]);
const previews = new Map(),
  photoUrls = [];
let selected = local,
  pageSize = 25,
  list = [],
  uiVersion = 0,
  sending = false,
  anotherPass = false;
let formBusy = false,
  snapshotBusy = false,
  lastSyncError = new Map();
const note = (value) => {
  $('banner').textContent = value;
};
const localDate = () => {
  const d = new Date();
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, '0'),
    String(d.getDate()).padStart(2, '0'),
  ].join('-');
};
const prettyDate = (value) => value.split('-').reverse().join('/');
function explain(error) {
  if (error.name === 'QuotaExceededError')
    return 'El dispositivo se quedó sin espacio. Libera espacio y vuelve a guardar.';
  if (error.name === 'TypeError' || error.name === 'AbortError')
    return 'No se recibió respuesta. Comprueba la conexión y vuelve a intentarlo.';
  return error.message || 'No se pudo terminar la operación.';
}
function tab(name) {
  for (const button of document.querySelectorAll('nav button')) {
    const active = button.dataset.view === name;
    $(button.dataset.view + '-view').hidden = !active;
    if (active) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  }
  window.scrollTo(0, 0);
}
document.querySelector('nav').onclick = (e) => {
  if (e.target.dataset.view) tab(e.target.dataset.view);
};

async function offlineKit(retry = false) {
  if (!('serviceWorker' in navigator)) {
    $('ready').textContent = 'Se necesita Safari con HTTPS para guardar el modelo sin conexión.';
    return;
  }
  const button = $('prepare');
  button.disabled = true;
  $('ready').textContent = 'Descargando la aplicación y el modelo de fotos…';
  try {
    const reg = await navigator.serviceWorker.register('./sw.js', {
      scope: './',
      updateViaCache: 'none',
    });
    if (retry && navigator.onLine) await reg.update();
    const worker = reg.installing || reg.waiting || reg.active;
    if (!worker) throw Error('Vuelve a preparar la app con internet.');
    if (!reg.active)
      await new Promise((resolve, reject) => {
        function changed() {
          if (worker.state === 'activated') {
            worker.removeEventListener('statechange', changed);
            resolve();
          }
          if (worker.state === 'redundant') {
            worker.removeEventListener('statechange', changed);
            reject(Error('Descarga incompleta. Reintenta con conexión y espacio disponible.'));
          }
        }
        worker.addEventListener('statechange', changed);
        changed();
      });
    const registration = await navigator.serviceWorker.ready;
    const channel = new MessageChannel();
    const ready = await new Promise((resolve, reject) => {
      const timer = setTimeout(
        () => {
          channel.port1.close();
          reject(Error('Vuelve a comprobar la descarga.'));
        },
        retry ? 120000 : 10000,
      );
      channel.port1.onmessage = (e) => {
        clearTimeout(timer);
        channel.port1.close();
        resolve(e.data);
      };
      registration.active.postMessage(retry ? 'repair' : 'ready', [channel.port2]);
    });
    if (!ready)
      throw Error(
        'Faltan archivos para trabajar sin conexión. Abre la app con internet y reintenta.',
      );
    $('ready').textContent = 'Lista sin conexión · aplicación y modelo de fotos guardados.';
    button.textContent = 'Comprobar descarga';
    if (retry && navigator.storage?.persist) await navigator.storage.persist().catch(() => {});
  } catch (error) {
    $('ready').textContent = explain(error);
  } finally {
    button.disabled = false;
  }
}
$('prepare').onclick = () => offlineKit(true);
function network() {
  $('network').textContent = navigator.onLine ? 'Con red' : 'Sin conexión';
}

function updateChoices() {
  $('ranch').replaceChildren(
    ...Array.from(devices.values(), (device) => new Option(device.name, device.id)),
  );
  $('ranch').value = selected.id;
  $('share-option').hidden = selected === local;
}
function preview(n) {
  const input = $('photo' + n),
    img = $('preview' + n);
  if (previews.has(n)) {
    URL.revokeObjectURL(previews.get(n));
    previews.delete(n);
  }
  img.hidden = true;
  img.removeAttribute('src');
  if (input.files[0]) {
    const url = URL.createObjectURL(input.files[0]);
    previews.set(n, url);
    img.src = url;
    img.hidden = false;
  }
  if (n === 2) $('remove2').hidden = !input.files[0];
}
for (const n of [1, 2]) $('photo' + n).onchange = () => preview(n);
$('remove2').onclick = () => {
  $('photo2').value = '';
  preview(2);
};
function resetForm() {
  $('capture').reset();
  $('day').value = localDate();
  preview(1);
  preview(2);
}
async function choose(device) {
  selected = device;
  pageSize = 25;
  list = [];
  uiVersion++;
  $('search').value = '';
  $('history').replaceChildren();
  $('result').hidden = true;
  resetForm();
  updateChoices();
  await put('settings', device.id, 'selected');
  await render();
}
$('ranch').onchange = async () => {
  if (formBusy) return;
  const next = devices.get($('ranch').value);
  if (
    ($('tag').value || $('photo1').files.length || $('photo2').files.length) &&
    !confirm('¿Cambiar de rancho y descartar esta captura sin guardar?')
  ) {
    $('ranch').value = selected.id;
    return;
  }
  note('');
  await choose(next).catch((error) => note(explain(error)));
};

function combineRows(snapshot, records, pending) {
  const rows = new Map();
  for (const item of [...(snapshot?.weights || []), ...(snapshot?.estimates || [])]) {
    const key = item.device_id + '/' + item.id;
    rows.set(key, {
      ...rows.get(key),
      ...item,
      label: 'Bovino ' + item.animal,
      state: 'Descargado',
    });
  }
  for (const item of records) {
    const key = item.device + '/' + item.id;
    rows.set(key, {
      ...item,
      label: item.tag,
      own: true,
      state: item.device === local.id ? 'Privado' : pending.has(item.id) ? 'Pendiente' : 'Enviado',
    });
  }
  return [...rows.values()].sort(
    (a, b) => b.date.localeCompare(a.date) || (b.at || 0) - (a.at || 0),
  );
}
function history() {
  const query = $('search').value.trim().toLocaleLowerCase();
  const matches = list.filter((r) => r.label.toLocaleLowerCase().includes(query));
  $('count').textContent = matches.length
    ? matches.length + (matches.length === 1 ? ' registro' : ' registros')
    : query
      ? 'Ningún bovino coincide con la búsqueda.'
      : 'Aún no hay registros en este dispositivo para el rancho seleccionado.';
  $('export').disabled = !list.length;
  $('more').hidden = matches.length <= pageSize;
  $('history').replaceChildren();
  for (const r of matches.slice(0, pageSize)) {
    const li = document.createElement('li'),
      head = document.createElement('div'),
      tag = document.createElement('strong');
    const state = document.createElement('small'),
      values = document.createElement('p'),
      date = document.createElement('small');
    head.className = 'entry-title';
    tag.textContent = r.label;
    state.textContent = r.state;
    head.append(tag, state);
    const measures = [];
    if (r.estimate != null) measures.push(fmt.format(r.estimate) + ' kg estimados');
    if (r.kg != null) measures.push(fmt.format(r.kg) + ' kg de báscula');
    if (r.girth != null) measures.push(fmt.format(r.girth) + ' cm');
    values.textContent = measures.join(' · ');
    date.textContent = [prettyDate(r.date), r.model].filter(Boolean).join(' · ');
    li.append(head, values, date);
    if (r.own) {
      const btn = document.createElement('button');
      btn.className = 'link';
      btn.textContent = 'Ver fotos';
      btn.onclick = () => pictures(r.id).catch((error) => note(explain(error)));
      li.append(document.createElement('br'), btn);
    }
    $('history').append(li);
  }
}
async function pictures(id) {
  const photos = await get('photos', id);
  if (!photos?.length) return;
  $('picture-list').replaceChildren();
  for (const [i, file] of photos.entries()) {
    const img = document.createElement('img');
    img.alt = 'Costado ' + (i + 1);
    img.src = URL.createObjectURL(new Blob([file], { type: 'image/jpeg' }));
    photoUrls.push(img.src);
    $('picture-list').append(img);
  }
  $('pictures').showModal();
}
$('close-pictures').onclick = () => $('pictures').close();
$('pictures').onclose = () => {
  $('picture-list').replaceChildren();
  for (const url of photoUrls.splice(0)) URL.revokeObjectURL(url);
};
$('search').oninput = () => {
  pageSize = 25;
  history();
};
$('more').onclick = () => {
  pageSize += 25;
  history();
};

async function render() {
  const token = ++uiVersion,
    device = selected;
  const [snapshot, records, ids] = await Promise.all([
    get('downloads', device.id),
    forDevice('records', device.id),
    pendingIds(device.id),
  ]);
  if (token !== uiVersion) return;
  list = combineRows(snapshot, records, new Set(ids));
  history();
  $('download').hidden = !device.download;
  $('download').disabled = snapshotBusy;
  $('download-state').textContent =
    device === local
      ? 'Vincula este dispositivo para descargar los datos del rancho.'
      : snapshot
        ? 'Última descarga · ' + new Date(snapshot.at).toLocaleString('es-MX')
        : device.download
          ? 'Ya puedes descargar los pesajes y las estimaciones para consultarlos sin señal.'
          : 'Este código permite enviar capturas. La descarga de datos requiere permiso del administrador.';
  $('sync').hidden = device === local;
  $('sync').disabled = sending || !ids.length;
  $('sync-state').textContent =
    device === local
      ? 'Las pruebas privadas se guardan en este dispositivo.'
      : (ids.length ? ids.length + ' por enviar.' : 'Todos los envíos confirmados.') +
        (lastSyncError.has(device.id) ? ' ' + lastSyncError.get(device.id) : '');
}
async function pull(device, manual) {
  if (!device.download) return;
  snapshotBusy = true;
  $('download').disabled = true;
  try {
    await downloadRanch(device);
    if (manual && selected.id === device.id)
      note('Datos del rancho guardados para consultar sin conexión.');
  } finally {
    snapshotBusy = false;
    await render();
  }
}
$('download').onclick = () => pull(selected, true).catch((error) => note(explain(error)));
$('pair').onsubmit = async (e) => {
  e.preventDefault();
  if (formBusy) return;
  const button = $('pair').querySelector('button');
  button.disabled = true;
  note('');
  let device;
  try {
    device = await pair($('code').value);
    $('code').value = '';
    devices.set(device.id, device);
    await choose(device);
    if (device.download) await pull(device, false);
    note(
      device.download
        ? 'Rancho vinculado y datos descargados.'
        : 'Rancho vinculado para enviar capturas.',
    );
  } catch (error) {
    note((device ? 'Vínculo guardado. La descarga se puede reintentar. ' : '') + explain(error));
  } finally {
    button.disabled = false;
  }
};

async function send() {
  if (sending) {
    anotherPass = true;
    return;
  }
  if (!navigator.onLine) return;
  sending = true;
  try {
    do {
      anotherPass = false;
      const { failed, sent } = await flush();
      lastSyncError = failed;
      for (const id of sent) {
        const device = devices.get(id);
        if (device?.download) await pull(device, false).catch(() => {});
      }
    } while (anotherPass && navigator.onLine);
  } finally {
    sending = false;
    await render();
  }
}
const syncNow = () => send().catch((error) => note(explain(error)));
$('sync').onclick = syncNow;
window.addEventListener('online', () => {
  network();
  syncNow();
});
window.addEventListener('offline', network);
window.addEventListener('pageshow', syncNow);
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) syncNow();
});
setInterval(() => {
  if (!document.hidden && navigator.onLine) syncNow();
}, 45000);

function measurement(id, min, max) {
  const raw = $(id).value.trim().replace(',', '.');
  if (!raw) return null;
  const value = Number(raw);
  if (!/^\d+(\.\d+)?$/.test(raw) || !Number.isFinite(value) || value < min || value > max)
    throw Error(
      'Revisa ' +
        (id === 'kg' ? 'el peso de báscula' : 'el perímetro') +
        ' (' +
        min +
        '–' +
        max +
        ').',
    );
  return value;
}
$('capture').onsubmit = async (e) => {
  e.preventDefault();
  if (formBusy) return;
  formBusy = true;
  $('ranch').disabled = true;
  $('save').disabled = true;
  $('result').hidden = true;
  const fields = $('capture').querySelectorAll('fieldset');
  fields.forEach((field) => {
    field.disabled = true;
  });
  const device = selected,
    id = crypto.randomUUID(),
    at = Date.now();
  let live;
  try {
    const tag = $('tag').value.trim(),
      date = $('day').value;
    if (!tag || /[\u0000-\u001f\u007f-\u009f]/.test(tag)) throw Error('Revisa el arete.');
    if (!date || date > localDate()) throw Error('Revisa la fecha de captura.');
    const kg = measurement('kg', 40, 1300),
      girth = measurement('girth', 70, 300);
    const shared = $('share-tag').checked;
    const files = [$('photo1').files[0], $('photo2').files[0]].filter(Boolean);
    if (!files.length) throw Error('Agrega una foto de cuerpo completo.');
    if (files.some((f) => f.size > 40 * 1024 * 1024)) throw Error('Elige fotos menores de 40 MB.');
    if (device !== local) {
      live = {
        session: id,
        animal: await identifier(device, tag),
        tag: shared ? tag : null,
        date,
        kg,
        girth,
        captured_at: Math.floor(at / 1000),
        phase: 'estimating',
        estimate: null,
        model: null,
      };
      if (navigator.onLine) activity(device, live).catch(() => {});
    }
    note('Calculando el peso en este dispositivo…');
    const views = [];
    for (const file of files) views.push(await encodePhoto(file, note));
    const estimate = estimateKg(views, girth),
      model = girth ? 'Cinta general' : 'Fotos V1';
    const record = { id, device: device.id, at, tag, date, kg, girth, estimate, model };
    let job = null;
    if (live) {
      const weight =
        kg == null
          ? null
          : {
              op: 'upsert',
              uuid: id,
              revision: 1,
              animal: live.animal,
              date,
              kg,
              girth,
              encoder: 'mobilenet-v1',
              v1: views[0].vector,
              v2: views[1]?.vector ?? null,
              ...(shared ? { tag } : {}),
            };
      job = {
        id,
        device: device.id,
        weight,
        estimate: { ...live, phase: 'complete', estimate, model },
        at,
      };
    }
    note('Guardando la captura y el envío pendiente…');
    await saveCapture(
      record,
      views.map((v) => v.photo),
      job,
    );
    resetForm();
    note('');
    const number = document.createElement('strong');
    number.textContent = fmt.format(estimate) + ' kg';
    $('result').replaceChildren(
      number,
      document.createTextNode(tag + ' · ' + model + ' · Guardado en este dispositivo.'),
    );
    $('result').hidden = false;
    $('result').scrollIntoView({ block: 'nearest' });
    await render();
    if (job) syncNow();
  } catch (error) {
    note(explain(error));
    if (live && navigator.onLine) activity(device, { ...live, phase: 'failed' }).catch(() => {});
  } finally {
    formBusy = false;
    $('ranch').disabled = false;
    $('save').disabled = false;
    fields.forEach((field) => {
      field.disabled = false;
    });
  }
};

function csv(value) {
  let s = String(value ?? '');
  if (/^\s*[=+@-]/.test(s) || /^[\t\r\n]/.test(s)) s = "'" + s;
  return '"' + s.replaceAll('"', '""') + '"';
}
$('export').onclick = async () => {
  const lines = [
    [
      'Rancho',
      'Arete o referencia',
      'Fecha',
      'Estimación kg',
      'Báscula kg',
      'Perímetro cm',
      'Método',
      'Estado',
    ],
    ...list.map((r) => [
      selected.name,
      r.label,
      r.date,
      r.estimate,
      r.kg,
      r.girth,
      r.model,
      r.state,
    ]),
  ];
  const file = new File(
    ['\uFEFF' + lines.map((row) => row.map(csv).join(',')).join('\r\n')],
    'pesajes-' + localDate() + '.csv',
    { type: 'text/csv;charset=utf-8' },
  );
  try {
    if (navigator.canShare?.({ files: [file] })) {
      await navigator.share({ files: [file] });
      return;
    }
    const a = document.createElement('a'),
      url = URL.createObjectURL(file);
    a.href = url;
    a.download = file.name;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) {
    if (error.name !== 'AbortError') note(explain(error));
  }
};

async function start() {
  network();
  offlineKit();
  try {
    for (const device of await all('devices')) devices.set(device.id, device);
    selected = devices.get(await get('settings', 'selected')) || local;
    resetForm();
    updateChoices();
    tab(devices.size === 1 ? 'ranch' : 'capture');
    if (!matchMedia('(display-mode: standalone)').matches && !navigator.standalone)
      $('install-help').open = true;
    await render();
    syncNow();
  } catch {
    note(
      'No se pudo abrir el almacenamiento local. Abre BoviScale en Safari con espacio disponible.',
    );
    $('save').disabled = true;
  }
}
start();
