(() => {
  const $ = (id) => document.getElementById(id);
  const capture = $("capture");
  const measure = $("measure");
  const dialog = $("measure-dialog");
  const modelSelect = $("capture-model");
  const historyModel = $("history-model");
  const historyMode = $("history-mode");
  const girth = capture.elements.girth_cm;
  const observedMin = 153;
  const observedMax = 230;
  $("girth-range").textContent = "Intervalo de entrenamiento de " + observedMin + " a " + observedMax + " cm";
  const extrapolated = (cm) => cm != null && (cm < observedMin || cm > observedMax);
  const predict = $("predict");
  const captureDate = $("capture-date");
  const dateDisplay = new Intl.DateTimeFormat("es-MX", { dateStyle: "medium", timeZone: "UTC" });
  const numbers = new Intl.NumberFormat("es-MX", { maximumFractionDigits: 1 });
  const kg = (value) => value == null ? "—" : numbers.format(value) + " kg";
  const pct = (value) => value == null ? "—" : numbers.format(value) + "%";
  const signedKg = (value) => value == null ? "—" : (value > 0 ? "+" : "") + kg(value);
  const formatDate = (value) => value ? dateDisplay.format(new Date(value + "T00:00:00Z")) : "—";
  const today = new Date();
  const utcLocal = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
  captureDate.value = new Date(utcLocal).toISOString().slice(0, 10);
  let currentCase = null;
  let updating = false;
  let submittingCapture = false;
  let girthModels = [];

  function showGirthWarning() {
    $("girth-warning").hidden = !girth.validity.valid || !extrapolated(girth.valueAsNumber);
  }

  function syncGirth() {
    const enabled = girthModels.includes(modelSelect.value);
    $("girth-field").hidden = !enabled;
    girth.disabled = !enabled;
    if (!enabled) girth.value = "";
    showGirthWarning();
  }

  function message(node, value, failed = false) {
    node.textContent = value;
    node.hidden = !value;
    if (node === $("capture-message")) node.classList.toggle("error", failed);
  }

  async function call(url, options) {
    const response = await fetch(url, options);
    const data = await response.json().catch(() => null);
    if (!response.ok || !data) throw new Error(data?.error || "No se pudo completar la operación.");
    return data;
  }

  function replaceOptions(select, keys, wanted) {
    select.replaceChildren();
    for (const key of keys) select.add(new Option(key, key));
    if (keys.includes(wanted)) select.value = wanted;
    select.disabled = !keys.length;
  }

  function cell(row, value, tag = "td") {
    const node = document.createElement(tag);
    if (tag === "th") node.scope = "row";
    node.textContent = value;
    row.append(node);
    return node;
  }

  function detail(parent, value) {
    const node = document.createElement("small");
    node.className = "detail";
    node.textContent = value;
    parent.append(node);
  }

  function renderGroups(target, groups) {
    const fragment = document.createDocumentFragment();
    for (const entry of groups) {
      const row = document.createElement("tr");
      cell(row, entry.label, "th");
      const count = cell(row, String(entry.animals));
      if (entry.matched !== entry.animals) detail(count, entry.matched + " pruebas");
      cell(row, pct(entry.within_10_pct));
      cell(row, kg(entry.mae_kg));
      fragment.append(row);
    }
    target.replaceChildren(fragment);
  }

  function openMeasurement(item) {
    currentCase = item;
    $("measure-context").textContent = item.animal_id + " · " + item.ranch + " · Captura " + formatDate(item.captured_on);
    measure.elements.scale_kg.value = item.scale_kg ?? "";
    measure.elements.weighed_on.value = item.weighed_on ?? item.captured_on;
    $("clear-weight").hidden = item.scale_kg == null;
    message($("measure-error"), "");
    dialog.showModal();
    measure.elements.scale_kg.focus();
  }

  function renderHistory(cases) {
    $("empty-history").hidden = !!cases.length;
    $("history-table").hidden = !cases.length;
    const fragment = document.createDocumentFragment();
    for (const item of cases) {
      const row = document.createElement("tr");
      const animal = cell(row, item.animal_id, "th");
      detail(animal, item.ranch + (item.cattle_type ? " · " + item.cattle_type : ""));
      if (item.notes) detail(animal, item.notes);
      const captured = cell(row, formatDate(item.captured_on));
      detail(captured, item.photo_count + (item.photo_count === 1 ? " foto" : " fotos"));
      if (girthModels.includes(item.model)) {
        detail(captured, item.girth_cm == null ? "Sin cinta" : "Cinta · " + numbers.format(item.girth_cm) + " cm");
        if (extrapolated(item.girth_cm)) detail(captured, "Fuera del intervalo de entrenamiento");
      }
      if (item.retained) detail(captured, "Fotos conservadas");
      const estimated = cell(row, kg(item.estimated_kg));
      if (item.estimated_height_cm != null) detail(estimated, "Altura visual · " + numbers.format(item.estimated_height_cm) + " cm");
      if (item.estimated_girth_cm != null) detail(estimated, "Perímetro visual · " + numbers.format(item.estimated_girth_cm) + " cm");
      const scale = cell(row, item.scale_kg == null ? "Pendiente" : kg(item.scale_kg));
      if (item.weighed_on) detail(scale, formatDate(item.weighed_on));
      if (item.comparison_status === "different_date") {
        cell(row, "Pesaje de otro día");
      } else {
        const difference = cell(row, signedKg(item.signed_error_kg));
        if (item.absolute_error_pct != null) detail(difference, pct(item.absolute_error_pct) + " de error");
      }
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "secondary";
      edit.textContent = item.scale_kg == null ? "Agregar peso" : "Editar peso";
      edit.setAttribute("aria-label", edit.textContent + " de " + item.animal_id);
      edit.addEventListener("click", () => openMeasurement(item));
      cell(row, "").append(edit);
      fragment.append(row);
    }
    $("history-rows").replaceChildren(fragment);
  }

  let stateRequest = 0;
  async function refresh(model = historyModel.value, mode = historyMode.value) {
    const id = ++stateRequest;
    const params = new URLSearchParams({ mode });
    if (model) params.set("model", model);
    const data = await call("/api/pilot?" + params);
    if (id !== stateRequest) return;
    message($("page-error"), "");
    replaceOptions(modelSelect, data.models, modelSelect.value || data.default_model);
    replaceOptions(historyModel, data.known_models, data.selected_model);
    girthModels = data.girth_models;
    syncGirth();
    historyMode.value = data.selected_mode;
    $("mode-field").hidden = !data.by_girth.length;
    $("girth-comparison").hidden = !data.by_girth.length;
    renderGroups($("girth-groups"), data.by_girth);
    predict.disabled = submittingCapture || !data.models.length;
    if (!data.models.length) message($("page-error"), "No hay versiones del modelo listas para predecir.");
    const summary = data.summary;
    $("accuracy").textContent = pct(summary.within_10_pct);
    $("mae").textContent = kg(summary.mae_kg);
    $("bias").textContent = signedKg(summary.bias_kg);
    $("matched").textContent = summary.matched;
    $("animal-count").textContent = summary.animals + (summary.animals === 1 ? " bovino" : " bovinos");
    $("coverage").textContent = summary.pending + " sin pesar · " + summary.different_date + " con pesaje de otro día";
    renderGroups($("ranges"), data.ranges);
    renderGroups($("photo-groups"), data.by_photo_count);
    renderGroups($("type-groups"), data.by_cattle_type);
    $("type-empty").hidden = !!data.by_cattle_type.length;
    $("type-table").hidden = !data.by_cattle_type.length;
    renderHistory(data.cases);
  }

  function report(error) {
    message($("page-error"), error.message);
  }

  function syncScaleFields() {
    const scale = capture.elements.scale_kg;
    const weighed = capture.elements.weighed_on;
    weighed.disabled = !scale.value;
    weighed.required = !!scale.value;
    if (!weighed.disabled && !weighed.value) weighed.value = captureDate.value;
    if (weighed.disabled) weighed.value = "";
  }

  const previews = new Map();
  function updatePreview(input) {
    if (previews.has(input)) URL.revokeObjectURL(previews.get(input));
    previews.delete(input);
    const image = input.parentElement.querySelector("img");
    const file = input.files[0];
    if (input.id === "photo-two") $("remove-second").hidden = !file;
    image.hidden = !file;
    if (file) {
      const url = URL.createObjectURL(file);
      previews.set(input, url);
      image.src = url;
    } else {
      image.removeAttribute("src");
    }
  }

  for (const input of capture.querySelectorAll(".picture")) {
    input.addEventListener("change", () => updatePreview(input));
  }
  $("remove-second").addEventListener("click", () => {
    $("photo-two").value = "";
    updatePreview($("photo-two"));
  });

  const camera = $("camera-dialog");
  const video = $("camera-preview");
  const shutter = $("camera-shutter");
  let cameraSession = 0;
  let destination;

  function releaseCamera() {
    cameraSession++;
    video.srcObject?.getTracks().forEach(track => track.stop());
    video.srcObject = null;
    shutter.disabled = true;
  }

  async function openCamera(input) {
    releaseCamera();
    const session = cameraSession;
    destination = input;
    $("camera-title").textContent = input.required ? "Foto 1 · Perfil lateral" : "Foto 2 · Lado opuesto";
    $("camera-status").textContent = "Permite el acceso a la cámara en tu navegador.";
    camera.showModal();
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error("unavailable");
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } }
      });
      if (session !== cameraSession || !camera.open) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      video.srcObject = stream;
      await video.play();
      if (session !== cameraSession || !camera.open) return;
      shutter.disabled = false;
      $("camera-status").textContent = "Cuando el animal esté dentro del encuadre, pulsa Tomar foto.";
    } catch (error) {
      if (session !== cameraSession || !camera.open) return;
      releaseCamera();
      $("camera-status").textContent = error.name === "NotAllowedError"
        ? "Activa el permiso de cámara en el navegador o cancela para elegir un archivo."
        : "No se pudo abrir la cámara. Comprueba que esté conectada y disponible, o cancela para elegir un archivo.";
    }
  }
  for (const button of capture.querySelectorAll("[data-camera]")) {
    button.addEventListener("click", () => openCamera($(button.dataset.camera)));
  }
  $("camera-close").addEventListener("click", () => camera.close());
  camera.addEventListener("close", releaseCamera);
  window.addEventListener("pagehide", () => {
    if (camera.open) camera.close();
    releaseCamera();
  });
  shutter.addEventListener("click", async () => {
    const session = cameraSession;
    shutter.disabled = true;
    try {
      if (!video.videoWidth || !video.videoHeight) throw new Error("no-frame");
      const canvas = document.createElement("canvas");
      const scale = Math.min(1, 2560 / Math.max(video.videoWidth, video.videoHeight));
      canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
      canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
      canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", 0.9));
      if (session !== cameraSession || !camera.open) return;
      if (!blob || blob.size > 8 * 1024 * 1024) throw new Error("invalid-photo");
      const files = new DataTransfer();
      files.items.add(new File([blob], destination.id + "-" + Date.now() + ".jpg", { type: "image/jpeg" }));
      destination.files = files.files;
      updatePreview(destination);
      camera.close();
    } catch {
      if (session !== cameraSession || !camera.open) return;
      $("camera-status").textContent = "No se pudo guardar la toma. Inténtalo de nuevo o elige un archivo.";
      shutter.disabled = false;
    }
  });
  capture.elements.scale_kg.addEventListener("input", syncScaleFields);
  modelSelect.addEventListener("change", syncGirth);
  girth.addEventListener("input", showGirthWarning);
  historyModel.addEventListener("change", () => refresh(historyModel.value, "all").catch(report));
  historyMode.addEventListener("change", () => refresh().catch(report));
  capture.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submittingCapture) return;
    const submit = new FormData(capture);
    submittingCapture = true;
    predict.disabled = true;
    predict.textContent = "Estimando…";
    message($("capture-message"), "");
    try {
      const item = await call("/api/pilot", { method: "POST", body: submit });
      const comparison = item.absolute_error_pct == null ? "" : " · Error de " + pct(item.absolute_error_pct);
      const warning = extrapolated(item.girth_cm) ? " · Peso extrapolado" : "";
      message($("capture-message"), "Estimación guardada de " + kg(item.estimated_kg) + comparison + warning);
      capture.elements.animal_id.value = "";
      girth.value = "";
      showGirthWarning();
      capture.elements.scale_kg.value = "";
      capture.elements.notes.value = "";
      for (const input of capture.querySelectorAll(".picture")) {
        input.value = "";
        updatePreview(input);
      }
      syncScaleFields();
      const mode = girthModels.includes(item.model) ? (item.girth_cm == null ? "photos" : "girth") : "all";
      await refresh(item.model, mode).catch(report);
    } catch (error) {
      message($("capture-message"), error.message, true);
    } finally {
      submittingCapture = false;
      predict.disabled = modelSelect.disabled;
      predict.textContent = "Estimar y guardar";
    }
  });

  async function saveMeasurement(data) {
    if (updating || !currentCase) return;
    updating = true;
    $("save-measure").disabled = true;
    $("clear-weight").disabled = true;
    $("cancel-measure").disabled = true;
    message($("measure-error"), "");
    try {
      await call("/api/pilot/" + currentCase.id + "/scale", { method: "PATCH", body: data });
      dialog.close();
      await refresh().catch(report);
    } catch (error) {
      message($("measure-error"), error.message);
    } finally {
      updating = false;
      $("save-measure").disabled = false;
      $("clear-weight").disabled = false;
      $("cancel-measure").disabled = false;
    }
  }

  dialog.addEventListener("cancel", (event) => {
    if (updating) event.preventDefault();
  });
  measure.addEventListener("submit", (event) => {
    event.preventDefault();
    void saveMeasurement(new FormData(measure));
  });
  $("cancel-measure").addEventListener("click", () => dialog.close());
  $("clear-weight").addEventListener("click", () => saveMeasurement(new FormData()));
  predict.disabled = true;
  refresh().catch(report);
})();
