let worker;

async function predict(getPixels, progress) {
  // Una captura procesa las vistas en orden. Si WebKit no inicia el worker,
  // la misma implementación puede ejecutar la foto en la ventana.
  try {
    worker ??= new Worker(new URL('./vision-worker.js', import.meta.url), { type: 'module' });
    const pixels = getPixels();
    return await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(Error('El motor tardó en responder.')), 90000);
      worker.onerror = worker.onmessageerror = () => {
        clearTimeout(timer);
        reject(Error('No se inició el motor.'));
      };
      worker.onmessage = ({ data }) => {
        if (data.progress) {
          progress(data.progress);
          return;
        }
        clearTimeout(timer);
        if (data.error) reject(Error(data.error));
        else resolve(data.prediction);
      };
      worker.postMessage(pixels, [pixels.data.buffer]);
    });
  } catch {
    worker?.terminate();
    worker = undefined;
    const { encodePixels } = await import('./vision.js');
    return encodePixels(getPixels(), progress);
  }
}

export async function encodePhoto(file, progress) {
  const url = URL.createObjectURL(file),
    img = new Image(),
    canvas = document.createElement('canvas');
  try {
    progress('Leyendo la foto…');
    img.src = url;
    await img.decode().catch(() => {
      throw Error('El teléfono no pudo leer la foto. Elige otra o usa JPEG.');
    });
    const factor = Math.min(1, 1600 / Math.max(img.naturalWidth, img.naturalHeight));
    canvas.width = Math.max(1, Math.round(img.naturalWidth * factor));
    canvas.height = Math.max(1, Math.round(img.naturalHeight * factor));
    const context = canvas.getContext('2d', { willReadFrequently: true });
    if (!context) throw Error('No hay memoria suficiente para abrir la foto.');
    context.fillStyle = '#fff';
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(img, 0, 0, canvas.width, canvas.height);
    progress('Guardando una copia de la foto en formato JPEG…');
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.8));
    if (!blob) throw Error('No se pudo guardar la foto.');
    progress('Abriendo el modelo guardado…');
    const encoded = await predict(
      () => context.getImageData(0, 0, canvas.width, canvas.height),
      progress,
    );
    // IndexedDB en WebKit puede quedar esperando al persistir un Blob sin red.
    return { photo: await blob.arrayBuffer(), kg: encoded.kg, vector: encoded.vector };
  } finally {
    URL.revokeObjectURL(url);
    img.removeAttribute('src');
    canvas.width = canvas.height = 1;
  }
}
export function estimateKg(views, girth) {
  const kg = girth
    ? Math.max(40, Math.min(1300, 0.03817763771164048 * Math.pow(girth, 1.8)))
    : views.reduce((sum, view) => sum + view.kg, 0) / views.length;
  return Math.round(kg * 10) / 10;
}
