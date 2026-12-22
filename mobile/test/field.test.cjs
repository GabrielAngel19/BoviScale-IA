const {test} = require('node:test');
const assert = require('node:assert/strict');
const {capture, weight, today, withinTolerance} = require('../field.cjs');
const form = {tag:' 013 ', kg:'', girth:'185,5'};

test('admite cualquier costado, coma decimal y aretes con ceros', () => {
  assert.deepEqual(capture(form, [null, 'photo']), {tag:'013', kg:0, girth:185.5});
  assert.deepEqual(capture({...form, girth:'', kg:'422.9'}, ['photo', null]),
    {tag:'013', kg:422.9, girth:0});
});
test('requiere identidad y evidencia fotográfica', () => {
  assert.throws(() => capture({...form, tag:' '}, ['photo']), /arete/);
  assert.throws(() => capture(form, [null, null]), /foto/);
});
test('evita enviar medidas inválidas como referencias', () => {
  for (const value of ['', '1e2', '0', '1301', '39.99', '12,0,1', 'NaN']) {
    assert.throws(() => weight(value, true), /peso/);
  }
  for (const girth of ['69', '301', '0', '16O']) {
    assert.throws(() => capture({...form, girth}, ['photo']), /perímetro/);
  }
  assert.equal(weight('40'), 40);
  assert.equal(weight('1300'), 1300);
});
test('usa el día local para registrar la báscula', () => {
  assert.equal(today(new Date(2026, 0, 2, 23, 59)), '2026-01-02');
});
test('el ±10 % se calcula sobre la báscula e incluye ambos extremos', () => {
  assert.equal(withinTolerance(450, 500), true);
  assert.equal(withinTolerance(550, 500), true);
  assert.equal(withinTolerance(45.1, 41), true);
  assert.equal(withinTolerance(36.9, 41), true);
  assert.equal(withinTolerance(550.1, 500), false);
  assert.equal(withinTolerance(450, 0), null);
});
