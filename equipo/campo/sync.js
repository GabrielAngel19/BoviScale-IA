import { identity, deliveryOrder, get, put, acknowledge } from './storage.js';

const encoder = new TextEncoder();
function algorithm(device, iv) {
  return { name: 'AES-GCM', iv, additionalData: encoder.encode(device) };
}
async function http(path, { code, install }, body) {
  const cancel = new AbortController();
  const timer = setTimeout(() => cancel.abort(), 25000);
  try {
    const headers = { Authorization: 'Bearer ' + code, 'X-Campo-Install': install };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    const response = await fetch(path, {
      method: body === undefined ? 'GET' : 'POST',
      headers,
      body: JSON.stringify(body),
      credentials: 'omit',
      redirect: 'error',
      cache: 'no-store',
      mode: 'same-origin',
      signal: cancel.signal,
    });
    if (!response.ok) {
      const details = await response.json().catch(() => ({}));
      throw Error(details.error || 'El servidor no confirmó la operación.');
    }
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}
export async function pair(raw) {
  const code = raw.trim();
  if (!/^BS1-[A-Za-z0-9_-]{43}$/.test(code))
    throw Error('Pega el código de teléfono generado en el panel.');
  const { key, install } = await identity();
  const team = await http('/api/link', { code, install }, {});
  if (!team.device_id || !team.group_id || !/^[a-f0-9]{64}$/.test(team.salt))
    throw Error('Vinculación incompleta.');
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const sealed = await crypto.subtle.encrypt(
    algorithm(team.device_id, iv),
    key,
    encoder.encode(JSON.stringify({ code, salt: team.salt })),
  );
  const device = {
    id: team.device_id,
    group: team.group_id,
    name: team.name,
    download: team.can_download,
    iv,
    sealed,
  };
  await put('devices', device);
  return device;
}
async function credentials(device) {
  const { key, install } = await identity();
  const data = await crypto.subtle.decrypt(algorithm(device.id, device.iv), key, device.sealed);
  return { ...JSON.parse(new TextDecoder().decode(data)), install };
}
export async function downloadRanch(device) {
  const result = await http('/api/field/ranch', await credentials(device));
  if (
    result.group_id !== device.group ||
    !Array.isArray(result.weights) ||
    !Array.isArray(result.estimates)
  )
    throw Error('La descarga del rancho quedó incompleta.');
  await put('downloads', {
    device: device.id,
    at: Date.now(),
    weights: result.weights,
    estimates: result.estimates,
  });
}
export async function identifier(device, tag) {
  const { salt } = await credentials(device);
  const key = await crypto.subtle.importKey(
    'raw',
    encoder.encode(salt),
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign'],
  );
  const value = await crypto.subtle.sign('HMAC', key, encoder.encode(tag.trim().toLowerCase()));
  return Array.from(new Uint8Array(value), (byte) => byte.toString(16).padStart(2, '0')).join('');
}
export async function activity(device, body) {
  await http('/api/live', await credentials(device), body);
}
async function deliver(job, device) {
  const auth = await credentials(device);
  if (job.weight) {
    const receipt = await http('/api/events', auth, job.weight);
    if (receipt.uuid !== job.id || receipt.revision !== job.weight.revision)
      throw Error('Falta confirmar el pesaje.');
  }
  const receipt = await http('/api/live', auth, job.estimate);
  if (receipt.session !== job.id || receipt.phase !== 'complete')
    throw Error('Falta confirmar la estimación.');
  await acknowledge(job.id);
}

let running;
export function flush() {
  if (running) return running;
  async function drain() {
    const failed = new Map(),
      sent = new Set();
    for (const id of await deliveryOrder()) {
      if (!navigator.onLine) break;
      const job = await get('pending', id);
      if (!job || failed.has(job.device)) continue;
      try {
        const device = await get('devices', job.device);
        if (!device) throw Error('Se necesita el vínculo original para enviar la captura.');
        await deliver(job, device);
        sent.add(job.device);
      } catch (error) {
        const networkError = error instanceof TypeError || error.name === 'AbortError';
        failed.set(
          job.device,
          networkError ? 'El envío se reintentará al recuperar conexión.' : error.message,
        );
      }
    }
    return { failed, sent };
  }
  running = (
    navigator.locks ? navigator.locks.request('boviscale-envios', drain) : drain()
  ).finally(() => {
    running = undefined;
  });
  return running;
}
