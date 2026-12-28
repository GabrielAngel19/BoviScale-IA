'use strict';

(() => {
  const $ = id => document.getElementById(id);
  const dialog = $('create');
  const date = new Intl.DateTimeFormat('es-MX', {dateStyle: 'medium', timeStyle: 'short'});
  const number = new Intl.NumberFormat('es-MX', {minimumFractionDigits: 1, maximumFractionDigits: 1});
  let key = '', teams = [], task = null, idleTimer, liveTimer = null, liveController = null;
  let estimateController = null, estimateRefreshAgain = false, liveLoaded = false, liveSessions = new Map();
  let historyMark = null;
  const current = () => teams.find(team => team.group_id === $('team').value);

  function node(tag, text, css) {
    const element = document.createElement(tag);
    if (text != null) element.textContent = text;
    if (css) element.className = css;
    return element;
  }

  function message(id, text = '') {
    $(id).textContent = text;
    $(id).hidden = !text;
  }

  function clearDialog() {
    $('code').value = '';
    $('copied').textContent = '';
    $('alias').value = '';
    $('context').textContent = '';
    message('form-error');
  }

  function logout() {
    clearTimeout(idleTimer);
    task?.abort();
    stopLive();
    key = '';
    teams = [];
    clearWeights();
    clearEstimates();
    $('key').value = '';
    dialog.close();
    clearDialog();
    message('error');
    for (const id of ['team', 'devices', 'results', 'status', 'records', 'animals', 'girth',
      'linked', 'progress', 'version', 'updated', 'duplicates']) $(id).replaceChildren();
    $('workspace').hidden = $('session').hidden = true;
    $('access').hidden = false;
  }

  function renew() {
    if (!key) return;
    clearTimeout(idleTimer);
    idleTimer = setTimeout(() => {
      logout();
      message('error', 'La sesión terminó tras 15 minutos sin actividad. Vuelve a entrar.');
    }, 15 * 60 * 1000);
  }

  // Solo una operación de administración a la vez. Salir cancela incluso una descarga.
  async function run(operation) {
    if (task) return;
    message('error');
    message('form-error');
    const controller = task = new AbortController();
    const buttons = document.querySelectorAll('button:not(#logout), select, input');
    buttons.forEach(item => item.disabled = true);
    const timeout = setTimeout(() => controller.abort('timeout'), 30000);
    try {
      await operation();
      renew();
    } catch (error) {
      if (controller.signal.aborted && controller.signal.reason !== 'timeout') return;
      if (!$('access').hidden || error.status === 401) logout();
      const target = dialog.open ? 'form-error' : 'error';
      message(target, error.status ? error.message :
        'No se pudo confirmar la operación. Comprueba la conexión y actualiza el panel antes de repetirla.');
      $(target).scrollIntoView({block: 'nearest'});
    } finally {
      clearTimeout(timeout);
      buttons.forEach(item => item.disabled = false);
      task = null;
    }
  }

  async function api(path, body, binary = false) {
    const {signal} = task;
    const headers = {Authorization: 'Bearer ' + key};
    if (body) headers['Content-Type'] = 'application/json';
    const response = await fetch('/api/admin/' + path, {
      method: body ? 'POST' : 'GET', headers, body: body && JSON.stringify(body),
      signal, cache: 'no-store', mode: 'same-origin', credentials: 'omit', redirect: 'error',
    });
    if (!response.ok) {
      const data = await response.json();
      throw Object.assign(new Error(data.error || 'No se pudo completar la operación.'), {status: response.status});
    }
    if (binary && response.headers.get('Content-Type')?.split(';')[0] !== 'application/octet-stream') {
      throw new Error();
    }
    const result = await (binary ? response.blob() : response.json());
    if (signal.aborted) throw new Error();
    return result;
  }

  function metrics(title, model, base, reference) {
    const table = node('table');
    table.setAttribute('aria-label', title);
    const header = table.createTHead().insertRow();
    for (const label of ['Modelo', 'Aciertos', 'En ±10 %', 'Error medio']) {
      const cell = node('th', label);
      cell.scope = 'col';
      header.append(cell);
    }
    const body = table.createTBody();
    for (const [name, score] of [['Rancho', model], [reference, base]]) {
      if (!score) continue;
      const row = body.insertRow();
      const label = node('th', name);
      label.scope = 'row';
      row.append(label);
      row.insertCell().textContent = score.hits + ' de ' + score.n;
      row.insertCell().textContent = number.format(score.percent) + ' %';
      row.insertCell().textContent = number.format(score.mae_kg) + ' kg';
    }
    $('results').append(node('h3', title), table);
  }

  function deviceRow(device) {
    const item = node('li'), title = node('div', null, 'row'), info = node('div', null, 'row');
    const state = !device.active ? 'Inactivo' : device.linked ? 'Activado' : 'Sin activar';
    const color = !device.active ? 'disabled' : device.linked ? '' : 'pending';
    title.append(node('h3', device.name), node('span', state, 'badge ' + color));
    const last = device.last_seen ? 'Última conexión · ' + date.format(device.last_seen * 1000) : 'Sin conexión registrada';
    const description = node('small', device.records + (device.records === 1 ? ' pesaje' : ' pesajes'));
    description.append(node('br'), last);
    info.append(description);
    if (device.active) {
      const button = node('button', 'Revocar', 'plain revoke');
      button.setAttribute('aria-label', 'Revocar acceso de ' + device.name);
      button.onclick = () => {
        if (!confirm('¿Revocar el acceso de «' + device.name + '»? Se bloquearán los próximos envíos. Los datos ya recibidos se conservarán.')) return;
        run(async () => {
          await api('revoke', {device_id: device.device_id});
          await refresh();
        });
      };
      info.append(button);
    }
    item.append(title, info);
    return item;
  }

  let weights = [], page = 0, estimates = [], estimatePage = 0;
  const pageSize = 15;
  const quantity = new Intl.NumberFormat('es-MX', {maximumFractionDigits: 3});

  function clearWeights() {
    weights = [];
    page = 0;
    $('search-tag').value = '';
    $('weight-rows').replaceChildren();
    $('weight-count').textContent = '';
    $('weight-table').hidden = $('pages').hidden = $('tag-note').hidden = true;
  }

  function stopLive() {
    clearInterval(liveTimer);
    liveTimer = null;
    liveController?.abort();
    liveController = null;
    estimateController?.abort();
    estimateController = null;
    estimateRefreshAgain = false;
    liveLoaded = false;
    historyMark = null;
    liveSessions = new Map();
    $('live-rows').replaceChildren();
    $('live-table').hidden = true;
    $('live-count').textContent = '';
  }

  function clearEstimates() {
    estimates = [];
    estimatePage = 0;
    $('estimate-search').value = '';
    $('estimate-rows').replaceChildren();
    $('estimate-table').hidden = $('estimate-pages').hidden = true;
    $('estimate-count').textContent = 'Últimos 30 días · máximo 1,000 por rancho';
  }

  function renderLive(activity) {
    $('live-rows').replaceChildren();
    let newEstimate = !liveLoaded;
    const now = Date.now() / 1000;
    const currentDevices = new Set(activity.map(item => item.device_id));
    for (const device of liveSessions.keys()) if (!currentDevices.has(device)) liveSessions.delete(device);
    for (const item of activity) {
      const device = item.device_id;
      const previous = liveSessions.get(device);
      if (item.phase === 'complete' && (!previous || previous.session !== item.session || previous.phase !== 'complete')) {
        newEstimate = true;
      }
      liveSessions.set(device, {session: item.session, phase: item.phase});
      const stale = now - item.updated > 90;
      let state, css;
      if (stale) [state, css] = ['Sin respuesta', 'live-stale'];
      else if (item.phase === 'estimating') [state, css] = ['Estimando…', 'live-estimating'];
      else if (item.phase === 'complete') [state, css] = ['Estimación lista', 'live-complete'];
      else [state, css] = ['No terminó', 'live-failed'];
      const values = [item.device, state, date.format(item.updated * 1000), item.tag || 'Arete oculto',
        item.estimate == null ? '—' : quantity.format(item.estimate)+' kg',
        item.kg == null ? '—' : quantity.format(item.kg)+' kg',
        item.girth == null ? '—' : quantity.format(item.girth)+' cm', item.model || '—'];
      const tr = node('tr');
      values.forEach((value, index) => {
        const cell = node('td', value);
        cell.dataset.label = ['Teléfono','Estado','Actualizado','Arete','Estimación','Báscula','Perímetro','Método'][index];
        if (index === 1) cell.className = css;
        tr.append(cell);
      });
      $('live-rows').append(tr);
    }
    $('live-table').hidden = !activity.length;
    $('live-count').textContent = activity.length
      ? activity.length + (activity.length === 1 ? ' teléfono con actividad reciente.' : ' teléfonos con actividad reciente.')
      : 'Sin estimaciones recientes. Los teléfonos vinculados aparecerán al iniciar una estimación con conexión.';
    liveLoaded = true;
    return newEstimate;
  }

  function renderEstimates() {
    const query = $('estimate-search').value.trim().toLowerCase();
    const found = query ? estimates.filter(row => row.tag?.toLowerCase().includes(query)) : estimates;
    const start = estimatePage * pageSize;
    const rows = found.slice(start, start + pageSize);
    $('estimate-rows').replaceChildren();
    for (const item of rows) {
      const values = [item.tag || 'Arete oculto', quantity.format(item.estimate)+' kg',
        item.kg == null ? '—' : quantity.format(item.kg)+' kg',
        item.date.split('-').reverse().join('/'), item.girth == null ? '—' : quantity.format(item.girth)+' cm',
        item.model, item.device];
      const tr = node('tr');
      values.forEach((value, index) => {
        const cell = node('td', value);
        cell.dataset.label = ['Arete','Estimación','Peso de báscula','Fecha','Perímetro','Método','Teléfono'][index];
        tr.append(cell);
      });
      $('estimate-rows').append(tr);
    }
    $('estimate-table').hidden = !found.length;
    $('estimate-count').textContent = found.length
      ? (start+1)+'–'+(start+rows.length)+' de '+found.length+' estimaciones · últimos 30 días'
      : query ? 'No hay estimaciones con ese arete en los últimos 30 días.' : 'Aún no hay bovinos estimados enviados desde este rancho.';
    $('estimate-pages').hidden = found.length <= pageSize;
    $('estimate-previous').hidden = estimatePage === 0;
    $('estimate-next').hidden = start + pageSize >= found.length;
    $('estimate-page').textContent = 'Página '+(estimatePage+1)+' de '+Math.ceil(found.length/pageSize);
  }

  function pollLive(group) {
    if (!key || liveController) return;
    const controller = liveController = new AbortController();
    fetch('/api/admin/teams/'+encodeURIComponent(group)+'/live', {
      headers: {Authorization: 'Bearer '+key}, signal: controller.signal,
      cache: 'no-store', mode: 'same-origin', credentials: 'omit', redirect: 'error',
    }).then(async response => {
      if (response.status === 401) {logout(); throw new Error();}
      if (!response.ok) throw new Error();
      return response.json();
    }).then(result => {
      if (!key || controller.signal.aborted || current()?.group_id !== group) return;
      if (result.version !== current().version && !task && !dialog.open) {
        run(() => refresh(group));
        return;
      }
      if (renderLive(result.activity) || historyMark !== result.history_mark) pollEstimates(group);
      historyMark = result.history_mark;
    }).catch(() => {
      if (key && !controller.signal.aborted && current()?.group_id === group) {
        $('live-count').textContent = 'No se pudo actualizar la actividad; se intentará de nuevo.';
      }
    }).finally(() => {
      if (liveController === controller) liveController = null;
    });
  }

  function pollEstimates(group) {
    if (!key) return;
    if (estimateController) {estimateRefreshAgain = true; return;}
    const controller = estimateController = new AbortController();
    fetch('/api/admin/teams/'+encodeURIComponent(group)+'/estimates', {
      headers: {Authorization: 'Bearer '+key}, signal: controller.signal,
      cache: 'no-store', mode: 'same-origin', credentials: 'omit', redirect: 'error',
    }).then(async response => {
      if (response.status === 401) {logout(); throw new Error();}
      if (!response.ok) throw new Error();
      return response.json();
    }).then(result => {
      if (key && current()?.group_id === group) {estimates = result.estimates; estimatePage = 0; renderEstimates();}
    }).catch(() => {
      if (key && !controller.signal.aborted && current()?.group_id === group) {
        $('estimate-count').textContent = 'No se pudo actualizar el historial; se intentará de nuevo.';
      }
    }).finally(() => {
      if (estimateController === controller) {
        estimateController = null;
        if (estimateRefreshAgain) {estimateRefreshAgain = false; pollEstimates(group);}
      }
    });
  }

  function startLive(group) {
    stopLive();
    $('live-count').textContent = 'Buscando actividad reciente…';
    pollLive(group);
    liveTimer = setInterval(() => pollLive(group), 3000);
  }

  function showWeights() {
    const query = $('search-tag').value.trim().toLowerCase();
    const found = query ? weights.filter(row => row.tag?.toLowerCase().includes(query)) : weights;
    const start = page * pageSize;
    const rows = found.slice(start, start + pageSize);
    $('weight-rows').replaceChildren();
    for (const item of rows) {
      const tr = node('tr');
      const tag = node('th', item.tag || 'Sin compartir');
      tag.scope = 'row';
      if (!item.tag) tag.className = 'private-tag';
      tr.append(tag);
      const values = [quantity.format(item.kg)+' kg', item.date.split('-').reverse().join('/'),
        item.girth == null ? '—' : quantity.format(item.girth)+' cm', item.device];
      values.forEach((value, i) => {
        const cell = node('td', value);
        cell.dataset.label = ['Báscula','Fecha','Perímetro','Teléfono'][i];
        tr.append(cell);
      });
      $('weight-rows').append(tr);
    }
    $('weight-table').hidden = !found.length;
    $('weight-count').textContent = found.length
      ? (start+1)+'–'+(start+rows.length)+' de '+found.length+' · '+current().name
      : query ? 'No se encontraron pesajes con ese arete.' : 'Este rancho aún no tiene pesajes sincronizados.';
    $('tag-note').hidden = !weights.some(item => !item.tag);
    $('pages').hidden = found.length <= pageSize;
    $('previous').hidden = page === 0;
    $('next').hidden = start + pageSize >= found.length;
    $('page').textContent = 'Página '+(page+1)+' de '+Math.ceil(found.length/pageSize);
  }

  $('search-tag').oninput = () => {page = 0; showWeights();};
  $('previous').onclick = () => {page--; showWeights();};
  $('next').onclick = () => {page++; showWeights();};
  $('estimate-search').oninput = () => {estimatePage = 0; renderEstimates();};
  $('estimate-previous').onclick = () => {estimatePage--; renderEstimates();};
  $('estimate-next').onclick = () => {estimatePage++; renderEstimates();};

  async function render() {
    clearWeights();
    clearEstimates();
    stopLive();
    const team = current();
    $('welcome').hidden = !!team;
    $('dashboard').hidden = !team;
    if (!team) return;
    const {report, devices} = team;
    $('records').textContent = team.records;
    $('animals').textContent = report.n;
    $('girth').textContent = report.girth_n;
    $('linked').textContent = devices.filter(d => d.active && d.linked).length;
    $('updated').textContent = team.updated ? 'Último cambio · ' + date.format(team.updated * 1000) : 'Aún sin pesajes';
    $('version').textContent = report.n >= 5 ? 'Versión ' + team.version : 'En espera';
    $('progress').textContent = report.n >= 5
      ? 'El modelo se ajusta con cada cambio. Compara el acierto y el error con los modelos base.'
      : report.n + ' de 5 bovinos distintos con peso de báscula para entrenar el primer ajuste.';
    $('results').replaceChildren();
    if (report.photos) metrics('Fotos', report.photos, report.photos_base, 'Base V1');
    if (report.tape) metrics('Cinta', report.tape, report.tape_base, 'General');
    else $('results').append(node('p', 'Cinta pendiente · ' + report.girth_n + ' de 5 bovinos con perímetro y peso.'));
    $('duplicates').textContent = report.duplicate_photos
      ? 'Capturas excluidas por fotos repetidas · ' + report.duplicate_photos : '';
    $('candidate').hidden = report.n < 5;
    $('devices').replaceChildren(...devices.map(deviceRow));
    if (!devices.length) $('devices').append(node('li', 'Agrega el primer teléfono para generar su código.'));
    $('weight-count').textContent = 'Consultando pesajes…';
    try {
      const [history, estimated] = await Promise.all([
        api('teams/'+encodeURIComponent(team.group_id)+'/weights'),
        api('teams/'+encodeURIComponent(team.group_id)+'/estimates'),
      ]);
      weights = history.weights;
      estimates = estimated.estimates;
      showWeights();
      renderEstimates();
      startLive(team.group_id);
    } catch (error) {
      if (key) $('weight-count').textContent = 'No se pudo cargar el historial. Pulsa Actualizar.';
      throw error;
    }
  }

  async function refresh(selected = $('team').value) {
    teams = (await api('teams')).teams;
    $('team').replaceChildren(...teams.map(team => new Option(team.name, team.group_id)));
    if (teams.some(team => team.group_id === selected)) $('team').value = selected;
    await render();
    $('status').textContent = 'Panel actualizado a las ' + new Date().toLocaleTimeString('es-MX');
  }

  function openForm(phone) {
    clearDialog();
    $('title').textContent = phone ? 'Agregar teléfono' : 'Crear rancho';
    $('context').textContent = phone ? 'Se vinculará a «' + current().name + '».' : 'Cada rancho recibe sus propios pesajes.';
    $('alias-label').textContent = phone ? 'Alias del teléfono' : 'Alias del rancho';
    $('confirm').textContent = phone ? 'Generar código' : 'Crear rancho';
    $('download-option').hidden = !phone;
    $('can-download').checked = false;
    $('register').hidden = false;
    $('invitation').hidden = true;
    $('register').onsubmit = event => {
      event.preventDefault();
      const name = $('alias').value.trim();
      if (!name) return message('form-error', 'Escribe un alias.');
      run(async () => {
        if (!phone) {
          const result = await api('teams', {name});
          dialog.close();
          await refresh(result.group_id);
          return;
        }
        const team = current();
        const result = await api('devices', {group_id: team.group_id, name, can_download: $('can-download').checked});
        $('title').textContent = 'Vincular teléfono';
        $('context').textContent = name + ' · ' + team.name;
        $('register').hidden = true;
        $('invitation').hidden = false;
        $('code').value = result.code;
        $('copy').focus();
      });
    };
    dialog.showModal();
    $('alias').focus();
  }

  dialog.oncancel = event => { if (task) event.preventDefault(); };
  dialog.onclose = () => {
    clearDialog();
    if (key && !$('invitation').hidden) run(() => refresh());
  };
  $('cancel').onclick = $('close').onclick = () => dialog.close();
  $('copy').onclick = async () => {
    try {
      await navigator.clipboard.writeText($('code').value);
      $('copied').textContent = 'Código copiado.';
    } catch {
      $('code').select();
      $('copied').textContent = 'Copia el código seleccionado manualmente.';
    }
  };

  $('download').onclick = () => run(async () => {
    const team = current();
    if (!team || team.report.n < 5) return;
    const data = await api('model/' + encodeURIComponent(team.group_id), null, true);
    const link = node('a');
    link.href = URL.createObjectURL(data);
    link.download = 'campo-' + team.group_id + '-' + Date.now() + '.npz';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  });

  $('login').onsubmit = event => {
    event.preventDefault();
    run(async () => {
      key = $('key').value.trim();
      $('key').value = '';
      await refresh();
      $('access').hidden = true;
      $('session').hidden = $('workspace').hidden = false;
    });
  };
  $('team').onchange = () => run(render);
  $('refresh').onclick = () => run(() => refresh());
  $('logout').onclick = logout;
  $('add-team').onclick = () => openForm(false);
  $('add-device').onclick = () => openForm(true);
  window.addEventListener('pagehide', logout);
  document.addEventListener('pointerdown', renew);
  document.addEventListener('keydown', renew);
  if (!window.isSecureContext) {
    $('access').hidden = true;
    message('error', 'Abre este panel por HTTPS para proteger la clave de administración.');
  }
})();
