import { env, InferenceSession, Tensor } from './motor/ort.wasm.min.mjs';

env.wasm.numThreads = 1;
env.wasm.proxy = false;
env.wasm.wasmPaths = new URL('./motor/', import.meta.url).href;
const size = 224,
  features = 1280;
const mean = [0.485, 0.456, 0.406],
  deviation = [0.229, 0.224, 0.225];
let resources;

async function load() {
  const url = (name) => new URL('./motor/' + name, import.meta.url).href;
  const response = await fetch(url('regressor.bin'));
  if (!response.ok) throw Error();
  const bytes = new DataView(await response.arrayBuffer());
  if (bytes.byteLength !== 4 + (features + 3) * 8 || bytes.getUint32(0) !== 0x424f5631)
    throw Error();
  const coefficients = Array.from({ length: features + 3 }, (_, i) => bytes.getFloat64(4 + i * 8));
  const session = await InferenceSession.create(url('encoder.onnx'), {
    executionProviders: ['wasm'],
  });
  return { session, coefficients };
}

// Filtro triangular con antialias y letterbox de Vision.java. La entrada ya está orientada.
function roundEven(n) {
  const floor = Math.floor(n);
  return n - floor === 0.5 ? floor + (floor % 2) : Math.round(n);
}
function resample(src, width, height, count, horizontal) {
  const length = horizontal ? width : height;
  const lines = horizontal ? height : width;
  const dstWidth = horizontal ? count : width;
  const dst = new Uint8ClampedArray(count * lines * 4);
  const scale = length / count,
    radius = Math.max(1, scale);
  for (let p = 0; p < count; p++) {
    const center = (p + 0.5) * scale - 0.5;
    const start = Math.max(0, Math.ceil(center - radius));
    const stop = Math.min(length, Math.floor(center + radius) + 1);
    const taps = [];
    for (let j = start; j < stop; j++) taps.push(1 - Math.abs(j - center) / radius);
    const total = taps.reduce((a, b) => a + b, 0);
    const weights = taps.map((v) => Math.round((4194304 * v) / total));
    for (let line = 0; line < lines; line++) {
      const dest = 4 * (horizontal ? line * dstWidth + p : p * dstWidth + line);
      for (let c = 0; c < 3; c++) {
        let value = 2097152;
        for (let j = start; j < stop; j++) {
          const offset = horizontal ? line * width + j : j * width + line;
          value += src[4 * offset + c] * weights[j - start];
        }
        dst[dest + c] = Math.floor(value / 4194304);
      }
    }
  }
  return dst;
}
function preprocess(data, w, h) {
  const factor = size / Math.max(w, h);
  const width = Math.max(1, roundEven(w * factor)),
    height = Math.max(1, roundEven(h * factor));
  const small = resample(resample(data, w, h, width, true), width, h, height, false);
  const left = roundEven((size - width) / 2),
    top = roundEven((size - height) / 2);
  const values = new Float32Array(3 * size * size),
    pad = [124, 116, 104];
  for (let c = 0; c < 3; c++) {
    const offset = c * size * size;
    values.fill((pad[c] / 255 - mean[c]) / deviation[c], offset, offset + size * size);
    for (let y = 0; y < height; y++)
      for (let x = 0; x < width; x++) {
        values[offset + (y + top) * size + x + left] =
          (small[(y * width + x) * 4 + c] / 255 - mean[c]) / deviation[c];
      }
  }
  return values;
}
export async function encodePixels(pixels, progress) {
  resources ??= load().catch((error) => {
    resources = undefined;
    throw error;
  });
  const { session, coefficients } = await resources;
  progress('Estimando el peso por foto…');
  const tensor = new Tensor('float32', preprocess(pixels.data, pixels.width, pixels.height), [
    1,
    3,
    size,
    size,
  ]);
  let out;
  try {
    out = (await session.run({ [session.inputNames[0]]: tensor }))[session.outputNames[0]];
    const v = out.data;
    if (v.length !== features) throw Error();
    const norm = Math.sqrt(v.reduce((sum, x) => sum + x * x, 0));
    if (!Number.isFinite(norm) || norm <= 0) throw Error();
    const bytes = new Uint8Array(features * 4),
      view = new DataView(bytes.buffer);
    let logKg = coefficients[features];
    for (let i = 0; i < features; i++) {
      const f = Math.fround(v[i] / norm);
      view.setFloat32(i * 4, f, false);
      logKg += f * coefficients[i];
    }
    const kg = Math.min(
      coefficients[features + 2],
      Math.max(coefficients[features + 1], Math.exp(logKg)),
    );
    if (!Number.isFinite(kg)) throw Error();
    return { kg, vector: btoa(String.fromCharCode(...bytes)) };
  } finally {
    tensor.dispose();
    out?.dispose();
  }
}
