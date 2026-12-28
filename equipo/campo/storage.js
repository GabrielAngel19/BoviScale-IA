const opening = new Promise((resolve, reject) => {
  const request = indexedDB.open('boviscale-campo', 1);
  request.onupgradeneeded = () => {
    const db = request.result;
    db.createObjectStore('settings');
    db.createObjectStore('devices', { keyPath: 'id' });
    db.createObjectStore('downloads', { keyPath: 'device' });
    db.createObjectStore('records', { keyPath: 'id' }).createIndex('device', 'device');
    db.createObjectStore('photos');
    const pending = db.createObjectStore('pending', { keyPath: 'id' });
    pending.createIndex('device', 'device');
    pending.createIndex('at', 'at');
  };
  request.onsuccess = () => {
    const db = request.result;
    db.onversionchange = () => db.close();
    resolve(db);
  };
  request.onerror = () => reject(request.error);
});

// Resolver solo después de confirmar todas las escrituras, incluida la cola de envío.
export async function transaction(stores, mode, use) {
  const db = await opening;
  return new Promise((resolve, reject) => {
    const tx = db.transaction(stores, mode);
    const store = (name) => tx.objectStore(name);
    const result = use(store);
    tx.oncomplete = () => resolve(result?.result);
    tx.onabort = () => reject(tx.error || Error('Se interrumpió el guardado en este dispositivo.'));
    tx.onerror = () => {};
  });
}
export const get = (name, key) => transaction([name], 'readonly', (store) => store(name).get(key));
export const all = (name) => transaction([name], 'readonly', (store) => store(name).getAll());
export const forDevice = (name, id) =>
  transaction([name], 'readonly', (store) => store(name).index('device').getAll(id));
export const put = (name, value, key) =>
  transaction([name], 'readwrite', (store) =>
    key === undefined ? store(name).put(value) : store(name).put(value, key),
  );

export async function identity() {
  const existing = await get('settings', 'identity');
  if (existing) return existing;
  const candidate = {
    install: crypto.randomUUID(),
    key: await crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, false, [
      'encrypt',
      'decrypt',
    ]),
  };
  await transaction(['settings'], 'readwrite', (store) => {
    const table = store('settings'),
      read = table.get('identity');
    read.onsuccess = () => {
      if (!read.result) table.add(candidate, 'identity');
    };
  });
  return get('settings', 'identity');
}
export async function saveCapture(record, photos, job) {
  await transaction(['records', 'photos', 'pending'], 'readwrite', (store) => {
    store('records').add(record);
    store('photos').add(photos, record.id);
    if (job) store('pending').add(job);
  });
}
export const acknowledge = (id) =>
  transaction(['pending'], 'readwrite', (store) => store('pending').delete(id));
export const pendingIds = (id) =>
  transaction(['pending'], 'readonly', (store) => store('pending').index('device').getAllKeys(id));
export const deliveryOrder = () =>
  transaction(['pending'], 'readonly', (store) => store('pending').index('at').getAllKeys());
