import { encodePixels } from './vision.js';

self.onmessage = async ({ data }) => {
  try {
    const prediction = await encodePixels(data, (message) =>
      self.postMessage({ progress: message }),
    );
    self.postMessage({ prediction });
  } catch {
    self.postMessage({ error: 'No se pudo procesar la foto en el worker.' });
  }
};
