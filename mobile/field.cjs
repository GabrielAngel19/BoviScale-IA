function numberInRange(raw, title, min, max, required = false) {
  const text = raw.trim().replace(',', '.');
  if (!text && !required) return 0;
  const value = Number(text);
  if (!/^\d+(\.\d+)?$/.test(text) || value < min || value > max) {
    throw new Error(`${title} debe estar entre ${min} y ${max}.`);
  }
  return value;
}

function weight(raw, required = false) {
  return numberInRange(raw, 'El peso en kg', 40, 1300, required);
}

function capture(form, draft) {
  const tag = form.tag.trim();
  if (!tag) throw new Error('Escribe el arete o identificador del bovino.');
  if (!draft.some(Boolean)) throw new Error('Agrega una foto de cuerpo completo.');
  const kg = weight(form.kg);
  const girth = numberInRange(form.girth, 'El perímetro en cm', 70, 300);
  return {tag, kg, girth};
}

function today(date = new Date()) {
  const pad = x => String(x).padStart(2, '0');
  return [date.getFullYear(), pad(date.getMonth() + 1), pad(date.getDate())].join('-');
}

function withinTolerance(estimate, kg) {
  if (!(kg > 0)) return null;
  // El ZIP y el entrenador también toleran el redondeo binario en ambos límites.
  return Math.abs(estimate - kg) <= kg / 10 + 1e-9;
}

module.exports = {weight, capture, today, withinTolerance};
