const grid = document.querySelector("#module-grid");
const dialog = document.querySelector("#module-dialog");
const form = document.querySelector("#module-form");
const errorLine = document.querySelector("#dialog-error");
const toast = document.querySelector("#toast");
let modules = [];
let llmModule = null;
let editingId = null;
let toastTimer;

const icons = ["◇", "▤", "⌘", "▱", "◈", "⌁"];

function showToast(message, isError = false) {
  toast.textContent = message;
  toast.classList.toggle("error", isError);
  toast.classList.add("visible");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("visible"), 3200);
}

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Something went wrong.");
  return data;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

function render() {
  const active = modules.filter((module) => module.active).length
    + (llmModule?.models.some((model) => model.active) ? 1 : 0);
  const total = modules.length + (llmModule ? 1 : 0);
  document.querySelector("#active-count").innerHTML =
    `${String(active).padStart(2, "0")} <small>/ ${String(total).padStart(2, "0")}</small>`;
  document.querySelector("#module-total").textContent = String(modules.length).padStart(2, "0");
  renderLlmModule();

  if (!modules.length) {
    grid.innerHTML = '<div class="empty-state">Your hangar is empty. Add a module to get started.</div>';
    return;
  }
  grid.innerHTML = modules.map((module, index) => {
    const activeClass = module.active ? " active" : "";
    const path = module.path || "Home directory";
    return `
      <article class="module-card${activeClass}">
        <div class="card-top">
          <span class="module-index">MODULE / ${String(index + 1).padStart(2, "0")}</span>
          <span class="module-glyph" aria-hidden="true">${icons[index % icons.length]}</span>
        </div>
        <h3 class="module-name" title="${escapeHtml(module.name)}">${escapeHtml(module.name)}</h3>
        <span class="module-path" title="${escapeHtml(path)}">${escapeHtml(path)}</span>
        <span class="module-command" title="${escapeHtml(module.command)}">› ${escapeHtml(module.command)}</span>
        <div class="card-bottom">
          <span class="module-status"><i class="status-light"></i>${module.active ? "RUNNING" : "STANDBY"}</span>
          <div>
            <button class="edit-button" data-edit="${module.id}" type="button">EDIT</button>
            <label class="switch" title="${module.active ? "Stop" : "Start"} ${escapeHtml(module.name)}">
              <input type="checkbox" data-toggle="${module.id}" ${module.active ? "checked" : ""} aria-label="${module.active ? "Stop" : "Start"} ${escapeHtml(module.name)}">
              <span class="switch-track"><span class="switch-knob"></span></span>
            </label>
          </div>
        </div>
      </article>`;
  }).join("");
}

function renderLlmModule() {
  const grid = document.querySelector("#llm-grid");
  const configureButton = document.querySelector("#configure-llm");
  const count = llmModule?.models.length || 0;
  document.querySelector("#llm-model-total").textContent = `${String(count).padStart(2, "0")} / 10`;
  configureButton.textContent = llmModule ? "EDIT LLM MODULE" : "＋ CREATE LLM MODULE";
  if (!llmModule) {
    grid.innerHTML = '<div class="llm-empty">No LLM module configured. Create one to manage all local model servers with exclusive switches.</div>';
    return;
  }
  const models = llmModule.models.map((model) => `
    <div class="llm-model-row${model.active ? " active" : ""}">
      <div class="llm-model-meta">
        <span class="llm-model-name" title="${escapeHtml(model.name)}">${escapeHtml(model.name)}</span>
        <span class="llm-model-command" title="${escapeHtml(model.command)}">› ${escapeHtml(model.command)}</span>
      </div>
      <label class="switch" title="${model.active ? "Stop" : "Start"} ${escapeHtml(model.name)}">
        <input type="checkbox" data-llm-toggle="${escapeHtml(model.id)}" ${model.active ? "checked" : ""} aria-label="${model.active ? "Stop" : "Start"} ${escapeHtml(model.name)}">
        <span class="switch-track"><span class="switch-knob"></span></span>
      </label>
    </div>`).join("");
  grid.innerHTML = `
    <article class="llm-module-card">
      <div class="llm-module-top">
        <h3 class="llm-module-title">${escapeHtml(llmModule.name)}</h3>
        <span class="module-status"><i class="status-light"></i>${llmModule.models.some((model) => model.active) ? "ONE MODEL RUNNING" : "ALL MODELS STOPPED"}</span>
      </div>
      ${count ? `<div class="llm-model-list">${models}</div>` : '<div class="llm-empty">Add up to 10 model launch configurations.</div>'}
    </article>`;
}

async function refresh() {
  llmModule = await request("/api/llm-module");
  modules = await request("/api/modules");
  render();
}

function openEditor(module = null) {
  editingId = module?.id || null;
  errorLine.textContent = "";
  form.reset();
  form.elements.name.value = module?.name || "";
  form.elements.path.value = module?.path || "";
  form.elements.command.value = module?.command || "";
  document.querySelector("#dialog-title").textContent = module ? "Configure module" : "Add a module";
  document.querySelector("#delete-module").hidden = !module;
  dialog.showModal();
  form.elements.name.focus();
}

function closeEditor() {
  dialog.close();
  editingId = null;
}

function renderLlmModelEditors(models = []) {
  const rows = document.querySelector("#llm-model-rows");
  rows.replaceChildren();
  models.forEach((model, index) => {
    const section = document.createElement("section");
    section.className = "llm-model-editor";
    section.dataset.modelId = model.id || "";
    const top = document.createElement("div");
    top.className = "llm-model-editor-top";
    const title = document.createElement("span");
    title.textContent = `MODEL ${String(index + 1).padStart(2, "0")}`;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "remove-model-button";
    remove.textContent = "REMOVE";
    remove.addEventListener("click", () => {
      section.remove();
      updateLlmModelCount();
    });
    top.append(title, remove);

    const nameLabel = document.createElement("label");
    nameLabel.textContent = "MODEL NAME";
    const name = document.createElement("input");
    name.dataset.field = "name";
    name.maxLength = 48;
    name.required = true;
    name.placeholder = "e.g. Qwen Japanese";
    name.value = model.name || "";
    nameLabel.append(name);

    const pathLabel = document.createElement("label");
    pathLabel.textContent = "WORKING FOLDER (OPTIONAL)";
    const path = document.createElement("input");
    path.dataset.field = "path";
    path.placeholder = "Leave blank to use your home folder";
    path.value = model.path || "";
    pathLabel.append(path);

    const commandLabel = document.createElement("label");
    commandLabel.textContent = "LAUNCH COMMAND";
    const command = document.createElement("textarea");
    command.dataset.field = "command";
    command.rows = 3;
    command.required = true;
    command.placeholder = "llama-server -m /path/to/model.gguf --port 8080 -ngl 99";
    command.value = model.command || "";
    commandLabel.append(command);
    section.append(top, nameLabel, pathLabel, commandLabel);
    rows.append(section);
  });
  updateLlmModelCount();
}

function updateLlmModelCount() {
  const count = document.querySelectorAll("#llm-model-rows .llm-model-editor").length;
  document.querySelector("#model-editor-count").textContent = `${count} / 10`;
  document.querySelector("#add-llm-model").disabled = count >= 10;
}

function openLlmEditor() {
  const form = document.querySelector("#llm-form");
  const dialog = document.querySelector("#llm-dialog");
  document.querySelector("#llm-dialog-error").textContent = "";
  form.elements.name.value = llmModule?.name || "LLM Module";
  document.querySelector("#llm-dialog-title").textContent =
    llmModule ? "Configure LLM module" : "Create LLM module";
  document.querySelector("#delete-llm-module").hidden = !llmModule;
  renderLlmModelEditors(llmModule?.models || [{name: "", path: "", command: ""}]);
  dialog.showModal();
  form.elements.name.focus();
}

function closeLlmEditor() {
  document.querySelector("#llm-dialog").close();
}

async function saveLlmModule(event) {
  event.preventDefault();
  const form = document.querySelector("#llm-form");
  const errorLine = document.querySelector("#llm-dialog-error");
  const models = [...document.querySelectorAll("#llm-model-rows .llm-model-editor")].map((row) => ({
    id: row.dataset.modelId || undefined,
    name: row.querySelector('[data-field="name"]').value,
    path: row.querySelector('[data-field="path"]').value,
    command: row.querySelector('[data-field="command"]').value,
  }));
  if (!models.length) {
    errorLine.textContent = "Add at least one model configuration.";
    return;
  }
  try {
    await request("/api/llm-module", {
      method: "POST",
      body: JSON.stringify({id: llmModule?.id, name: form.elements.name.value, models}),
    });
    await refresh();
    closeLlmEditor();
    showToast("LLM module configuration saved.");
  } catch (error) {
    errorLine.textContent = error.message;
  }
}

grid.addEventListener("click", (event) => {
  const button = event.target.closest("[data-edit]");
  if (!button) return;
  openEditor(modules.find((module) => module.id === button.dataset.edit));
});

document.querySelector("#llm-grid").addEventListener("change", async (event) => {
  const toggle = event.target.closest("[data-llm-toggle]");
  if (!toggle) return;
  const shouldStart = toggle.checked;
  toggle.disabled = true;
  try {
    await request(`/api/llm-models/${encodeURIComponent(toggle.dataset.llmToggle)}/toggle`, {
      method: "POST",
      body: JSON.stringify({active: shouldStart}),
    });
    await refresh();
    showToast(
      shouldStart
        ? "Selected model started; other LLM models are stopped."
        : "Selected model stopped.",
    );
  } catch (error) {
    toggle.checked = !shouldStart;
    showToast(error.message, true);
  } finally {
    toggle.disabled = false;
  }
});

grid.addEventListener("change", async (event) => {
  const toggle = event.target.closest("[data-toggle]");
  if (!toggle) return;
  const moduleId = toggle.dataset.toggle;
  const shouldStart = toggle.checked;
  toggle.disabled = true;
  try {
    await request(`/api/modules/${moduleId}/${shouldStart ? "start" : "stop"}`, { method: "POST" });
    await refresh();
    showToast(shouldStart ? "Launch command sent to Terminal." : "App exited after Ctrl+C.");
  } catch (error) {
    toggle.checked = !shouldStart;
    showToast(error.message, true);
  } finally {
    toggle.disabled = false;
  }
});

document.querySelector("#add-module").addEventListener("click", () => openEditor());
document.querySelector("#dialog-close").addEventListener("click", closeEditor);
document.querySelector("#dialog-cancel").addEventListener("click", closeEditor);
dialog.addEventListener("click", (event) => {
  if (event.target === dialog) closeEditor();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const values = Object.fromEntries(new FormData(form));
  const path = editingId ? `/api/modules/${editingId}` : "/api/modules";
  try {
    await request(path, {
      method: editingId ? "PUT" : "POST",
      body: JSON.stringify(values),
    });
    await refresh();
    closeEditor();
    showToast(editingId ? "Module configuration saved." : "Module added to your hangar.");
  } catch (error) {
    errorLine.textContent = error.message;
  }
});

document.querySelector("#delete-module").addEventListener("click", async () => {
  if (!editingId || !window.confirm("Remove this module from your dashboard?")) return;
  try {
    await request(`/api/modules/${editingId}`, { method: "DELETE" });
    await refresh();
    closeEditor();
    showToast("Module removed.");
  } catch (error) {
    errorLine.textContent = error.message;
  }
});

document.querySelector("#configure-llm").addEventListener("click", openLlmEditor);
document.querySelector("#llm-dialog-close").addEventListener("click", closeLlmEditor);
document.querySelector("#llm-dialog-cancel").addEventListener("click", closeLlmEditor);
document.querySelector("#add-llm-model").addEventListener("click", () => {
  const count = document.querySelectorAll("#llm-model-rows .llm-model-editor").length;
  if (count < 10) renderLlmModelEditors([
    ...[...document.querySelectorAll("#llm-model-rows .llm-model-editor")].map((row) => ({
      id: row.dataset.modelId,
      name: row.querySelector('[data-field="name"]').value,
      path: row.querySelector('[data-field="path"]').value,
      command: row.querySelector('[data-field="command"]').value,
    })),
    {name: "", path: "", command: ""},
  ]);
});
document.querySelector("#llm-form").addEventListener("submit", saveLlmModule);
document.querySelector("#llm-dialog").addEventListener("click", (event) => {
  if (event.target === event.currentTarget) closeLlmEditor();
});
document.querySelector("#delete-llm-module").addEventListener("click", async () => {
  if (!llmModule || !window.confirm("Remove the LLM module and stop any configured model?")) return;
  try {
    await request("/api/llm-module", {method: "DELETE"});
    await refresh();
    closeLlmEditor();
    showToast("LLM module removed.");
  } catch (error) {
    document.querySelector("#llm-dialog-error").textContent = error.message;
  }
});

function updateClock() {
  document.querySelector("#clock").textContent = new Intl.DateTimeFormat(undefined, {
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  }).format(new Date());
}

updateClock();
setInterval(updateClock, 1000);
refresh().catch((error) => showToast(error.message, true));
setInterval(() => refresh().catch((error) => showToast(error.message, true)), 5000);
