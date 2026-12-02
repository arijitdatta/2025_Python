const grid = document.querySelector("#module-grid");
const dialog = document.querySelector("#module-dialog");
const form = document.querySelector("#module-form");
const errorLine = document.querySelector("#dialog-error");
const toast = document.querySelector("#toast");
let modules = [];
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
  const active = modules.filter((module) => module.active).length;
  document.querySelector("#active-count").innerHTML =
    `${String(active).padStart(2, "0")} <small>/ ${String(modules.length).padStart(2, "0")}</small>`;
  document.querySelector("#module-total").textContent = String(modules.length).padStart(2, "0");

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

async function refresh() {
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

grid.addEventListener("click", (event) => {
  const button = event.target.closest("[data-edit]");
  if (!button) return;
  openEditor(modules.find((module) => module.id === button.dataset.edit));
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
    showToast(shouldStart ? "Launch command sent to Terminal." : "Stop signal sent.");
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

function updateClock() {
  document.querySelector("#clock").textContent = new Intl.DateTimeFormat(undefined, {
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  }).format(new Date());
}

updateClock();
setInterval(updateClock, 1000);
refresh().catch((error) => showToast(error.message, true));
setInterval(() => refresh().catch((error) => showToast(error.message, true)), 5000);
