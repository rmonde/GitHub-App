/**
 * GitHub Enterprise Dashboard — frontend logic
 * No dependencies; pure vanilla JS.
 */

// ─────────────────────────────────────────────────────────────
// Config — update API_BASE to your Function App URL if not using
// SWA's built-in /api proxy.
// ─────────────────────────────────────────────────────────────
const API_BASE = "https://func-ghubdash-prod-i3gn23.azurewebsites.net/api";
const PAGE_SIZE = 25;

// ─────────────────────────────────────────────────────────────
// State
// ─────────────────────────────────────────────────────────────
const state = {
  branches: [],
  prs:      [],
  repos:    [],
  branchSort: { col: "days_since_commit", dir: "desc" },
  prSort:     { col: "days_since_update",  dir: "desc" },
  branchPage: 1,
  prPage:     1,
};

// ─────────────────────────────────────────────────────────────
// API helpers
// ─────────────────────────────────────────────────────────────
async function apiFetch(path) {
  const resp = await fetch(`${API_BASE}${path}`);
  if (!resp.ok) throw new Error(`API error ${resp.status}: ${path}`);
  return resp.json();
}

// ─────────────────────────────────────────────────────────────
// Init
// ─────────────────────────────────────────────────────────────
async function init() {
  setupTabs();
  setupBranchFilters();
  setupPRFilters();
  setupSortHeaders();

  await Promise.all([loadRepos(), loadBranches(), loadPRs()]);
  updateKPIs();
  document.getElementById("lastUpdated").textContent =
    "Last updated: " + new Date().toLocaleTimeString();
}

// ─────────────────────────────────────────────────────────────
// Data loading
// ─────────────────────────────────────────────────────────────
async function loadBranches(forceRefresh = false) {
  const btn = document.getElementById("refreshBranches");
  btn.classList.add("loading");
  setTbody("branchTbody", 8, "Loading branches…");

  try {
    const url = forceRefresh ? "/branches?refresh=true" : "/branches";
    const data = await apiFetch(url);
    state.branches = data.branches || [];
    populateRepoFilter("branchRepoFilter", state.branches);
    state.branchPage = 1;
    renderBranches();
  } catch (err) {
    setTbody("branchTbody", 8, `⚠️ Error loading branches: ${err.message}`);
  } finally {
    btn.classList.remove("loading");
  }
}

async function loadPRs(forceRefresh = false) {
  const btn = document.getElementById("refreshPRs");
  btn.classList.add("loading");
  setTbody("prTbody", 10, "Loading pull requests…");

  try {
    const url = forceRefresh ? "/pullrequests?refresh=true" : "/pullrequests";
    const data = await apiFetch(url);
    state.prs = data.pull_requests || [];
    populateRepoFilter("prRepoFilter", state.prs);
    state.prPage = 1;
    renderPRs();
  } catch (err) {
    setTbody("prTbody", 10, `⚠️ Error loading PRs: ${err.message}`);
  } finally {
    btn.classList.remove("loading");
  }
}

async function loadRepos() {
  try {
    const data = await apiFetch("/repos");
    state.repos = data.repos || [];
  } catch (err) {
    console.warn("Could not load repos:", err.message);
  }
}

// ─────────────────────────────────────────────────────────────
// Filtering
// ─────────────────────────────────────────────────────────────
function filteredBranches() {
  const repo   = v("branchRepoFilter");
  const health = v("branchHealthFilter");
  const author = v("branchAuthorFilter").toLowerCase();
  const search = v("branchSearch").toLowerCase();

  return state.branches.filter(b => {
    if (repo   && b.repo   !== repo)                              return false;
    if (health && b.health !== health)                            return false;
    if (author && !b.last_commit_author?.toLowerCase().includes(author)) return false;
    if (search && !b.name?.toLowerCase().includes(search))       return false;
    return true;
  });
}

function filteredPRs() {
  const repo   = v("prRepoFilter");
  const health = v("prHealthFilter");
  const draft  = v("prDraftFilter");
  const author = v("prAuthorFilter").toLowerCase();
  const search = v("prSearch").toLowerCase();

  return state.prs.filter(p => {
    if (repo   && p.repo   !== repo)                        return false;
    if (health && p.health !== health)                      return false;
    if (draft === "true"  && !p.draft)                      return false;
    if (draft === "false" && p.draft)                       return false;
    if (author && !p.author?.toLowerCase().includes(author)) return false;
    if (search && !p.title?.toLowerCase().includes(search)) return false;
    return true;
  });
}

// ─────────────────────────────────────────────────────────────
// Sorting
// ─────────────────────────────────────────────────────────────
function sorted(arr, col, dir) {
  return [...arr].sort((a, b) => {
    let av = a[col] ?? "", bv = b[col] ?? "";
    if (typeof av === "number" && typeof bv === "number") {
      return dir === "asc" ? av - bv : bv - av;
    }
    av = String(av).toLowerCase();
    bv = String(bv).toLowerCase();
    return dir === "asc" ? av.localeCompare(bv) : bv.localeCompare(av);
  });
}

// ─────────────────────────────────────────────────────────────
// Render — Branches
// ─────────────────────────────────────────────────────────────
function renderBranches() {
  const rows   = sorted(filteredBranches(), state.branchSort.col, state.branchSort.dir);
  const paged  = paginate(rows, state.branchPage, PAGE_SIZE);
  const tbody  = document.getElementById("branchTbody");

  if (!rows.length) {
    setTbody("branchTbody", 8, "No branches match the current filters.");
    renderPagination("branchPagination", 0, 0, () => {});
    return;
  }

  tbody.innerHTML = paged.map(b => `
    <tr>
      <td>${esc(b.repo)}</td>
      <td><span class="truncate" title="${esc(b.name)}">${esc(b.name)}${b.protected ? ' <span class="badge badge-protected">protected</span>' : ""}</span></td>
      <td>${esc(b.last_commit_author || "—")}</td>
      <td>${fmtDate(b.last_commit_date)}</td>
      <td>${b.days_since_commit ?? "—"}</td>
      <td><span class="badge badge-${b.health}">${b.health}</span></td>
      <td><span class="truncate" title="${esc(b.last_commit_message)}">${esc(b.last_commit_message || "—")}</span></td>
      <td><a href="${esc(b.html_url)}" target="_blank" rel="noreferrer">Open ↗</a></td>
    </tr>`).join("");

  updateSortHeaders("branchTable", state.branchSort);
  renderPagination("branchPagination", rows.length, state.branchPage, p => {
    state.branchPage = p;
    renderBranches();
  });
}

// ─────────────────────────────────────────────────────────────
// Render — PRs
// ─────────────────────────────────────────────────────────────
function renderPRs() {
  const rows  = sorted(filteredPRs(), state.prSort.col, state.prSort.dir);
  const paged = paginate(rows, state.prPage, PAGE_SIZE);
  const tbody = document.getElementById("prTbody");

  if (!rows.length) {
    setTbody("prTbody", 10, "No pull requests match the current filters.");
    renderPagination("prPagination", 0, 0, () => {});
    return;
  }

  tbody.innerHTML = paged.map(p => `
    <tr>
      <td>${esc(p.repo)}</td>
      <td>#${p.number}</td>
      <td><span class="truncate" title="${esc(p.title)}">${esc(p.title)}${p.draft ? ' <span class="badge badge-draft">draft</span>' : ""}</span></td>
      <td>${esc(p.author || "—")}</td>
      <td>${fmtDate(p.created_at)}</td>
      <td>${fmtDate(p.updated_at)}</td>
      <td>${p.days_since_update ?? "—"}</td>
      <td><span class="badge badge-${p.health}">${p.health}</span></td>
      <td><code>${esc(p.base_branch || "—")}</code></td>
      <td><a href="${esc(p.html_url)}" target="_blank" rel="noreferrer">Open ↗</a></td>
    </tr>`).join("");

  updateSortHeaders("prTable", state.prSort);
  renderPagination("prPagination", rows.length, state.prPage, p => {
    state.prPage = p;
    renderPRs();
  });
}

// ─────────────────────────────────────────────────────────────
// KPIs
// ─────────────────────────────────────────────────────────────
function updateKPIs() {
  const stale     = state.branches.filter(b => b.health === "stale").length;
  const aging     = state.branches.filter(b => b.health === "aging").length;
  const abandoned = state.prs.filter(p => p.health === "abandoned").length;

  set("kpiRepos",     state.repos.length);
  set("kpiBranches",  state.branches.length);
  set("kpiStale",     stale);
  set("kpiAging",     aging);
  set("kpiPRs",       state.prs.length);
  set("kpiAbandoned", abandoned);
}

// ─────────────────────────────────────────────────────────────
// Tabs
// ─────────────────────────────────────────────────────────────
function setupTabs() {
  document.querySelectorAll(".tab-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      const tab = btn.dataset.tab;
      document.getElementById("tab-branches").style.display = tab === "branches" ? "" : "none";
      document.getElementById("tab-prs").style.display      = tab === "prs"      ? "" : "none";
    });
  });
}

// ─────────────────────────────────────────────────────────────
// Filter wiring
// ─────────────────────────────────────────────────────────────
function setupBranchFilters() {
  ["branchRepoFilter","branchHealthFilter","branchAuthorFilter","branchSearch"]
    .forEach(id => {
      document.getElementById(id).addEventListener("input", () => {
        state.branchPage = 1;
        renderBranches();
      });
    });
  document.getElementById("refreshBranches").addEventListener("click", () => loadBranches(true));
}

function setupPRFilters() {
  ["prRepoFilter","prHealthFilter","prDraftFilter","prAuthorFilter","prSearch"]
    .forEach(id => {
      document.getElementById(id).addEventListener("input", () => {
        state.prPage = 1;
        renderPRs();
      });
    });
  document.getElementById("refreshPRs").addEventListener("click", () => loadPRs(true));
}

// ─────────────────────────────────────────────────────────────
// Sortable column headers
// ─────────────────────────────────────────────────────────────
function setupSortHeaders() {
  document.querySelectorAll("#branchTable thead th[data-col]").forEach(th => {
    th.addEventListener("click", () => {
      const col = th.dataset.col;
      if (state.branchSort.col === col) {
        state.branchSort.dir = state.branchSort.dir === "asc" ? "desc" : "asc";
      } else {
        state.branchSort = { col, dir: "asc" };
      }
      state.branchPage = 1;
      renderBranches();
    });
  });

  document.querySelectorAll("#prTable thead th[data-col]").forEach(th => {
    th.addEventListener("click", () => {
      const col = th.dataset.col;
      if (state.prSort.col === col) {
        state.prSort.dir = state.prSort.dir === "asc" ? "desc" : "asc";
      } else {
        state.prSort = { col, dir: "asc" };
      }
      state.prPage = 1;
      renderPRs();
    });
  });
}

function updateSortHeaders(tableId, sort) {
  document.querySelectorAll(`#${tableId} thead th[data-col]`).forEach(th => {
    th.classList.remove("sort-asc", "sort-desc");
    if (th.dataset.col === sort.col) {
      th.classList.add(sort.dir === "asc" ? "sort-asc" : "sort-desc");
    }
  });
}

// ─────────────────────────────────────────────────────────────
// Pagination
// ─────────────────────────────────────────────────────────────
function paginate(arr, page, size) {
  const start = (page - 1) * size;
  return arr.slice(start, start + size);
}

function renderPagination(containerId, total, currentPage, onPageChange) {
  const container = document.getElementById(containerId);
  const totalPages = Math.ceil(total / PAGE_SIZE);
  if (totalPages <= 1) { container.innerHTML = ""; return; }

  container.innerHTML = `
    <span>${(currentPage - 1) * PAGE_SIZE + 1}–${Math.min(currentPage * PAGE_SIZE, total)} of ${total}</span>
    <button id="${containerId}Prev" ${currentPage <= 1 ? "disabled" : ""}>← Prev</button>
    <span>Page ${currentPage} / ${totalPages}</span>
    <button id="${containerId}Next" ${currentPage >= totalPages ? "disabled" : ""}>Next →</button>
  `;

  document.getElementById(`${containerId}Prev`)?.addEventListener("click", () => onPageChange(currentPage - 1));
  document.getElementById(`${containerId}Next`)?.addEventListener("click", () => onPageChange(currentPage + 1));
}

// ─────────────────────────────────────────────────────────────
// Repo filter population
// ─────────────────────────────────────────────────────────────
function populateRepoFilter(selectId, items) {
  const select = document.getElementById(selectId);
  const current = select.value;
  const repos = [...new Set(items.map(i => i.repo))].sort();
  select.innerHTML = '<option value="">All Repos</option>' +
    repos.map(r => `<option value="${esc(r)}"${r === current ? " selected" : ""}>${esc(r)}</option>`).join("");
}

// ─────────────────────────────────────────────────────────────
// Utilities
// ─────────────────────────────────────────────────────────────
function v(id) { return document.getElementById(id)?.value ?? ""; }
function set(id, val) { const el = document.getElementById(id); if (el) el.textContent = val; }
function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
function fmtDate(iso) {
  if (!iso) return "—";
  try { return new Date(iso).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }); }
  catch { return iso; }
}
function setTbody(id, cols, msg) {
  document.getElementById(id).innerHTML =
    `<tr><td colspan="${cols}" class="state-msg">${msg}</td></tr>`;
}

// ─────────────────────────────────────────────────────────────
// Boot
// ─────────────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", init);
