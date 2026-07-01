// Smart Expense Tracker — frontend logic
// Talks to API Gateway (window.APP_CONFIG.apiBaseUrl), tokens from Cognito.

const CFG = window.APP_CONFIG || { apiBaseUrl: "http://localhost:5000" };
const API = CFG.apiBaseUrl;

const state = {
  accessToken: localStorage.getItem("let_access_token") || null,
  idToken: localStorage.getItem("let_id_token") || null,
  email: localStorage.getItem("let_email") || null,
  pendingEmail: null,
  expenses: [],
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

function toast(msg, isError = false) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.toggle("error", isError);
  el.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove("show"), 3200);
}

function setMsg(id, text, kind) {
  const el = document.getElementById(id);
  el.textContent = text || "";
  el.className = "form-msg" + (kind ? " " + kind : "");
}

async function api(path, { method = "GET", body, auth = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (auth && state.accessToken) headers["Authorization"] = `Bearer ${state.accessToken}`;
  const resp = await fetch(`${API}${path}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = {};
  try { data = await resp.json(); } catch (_) { /* no body */ }
  if (!resp.ok) throw new Error(data.error || `Request failed (${resp.status})`);
  return data;
}

// ---------------------------------------------------------------- AUTH UI
function showTab(tab) {
  $$(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  $$(".ledger-form").forEach((f) => f.classList.toggle("hidden", f.dataset.panel !== tab));
}
$$(".tab-btn").forEach((btn) => btn.addEventListener("click", () => showTab(btn.dataset.tab)));

$("#signup-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  setMsg("signup-msg", "", "");
  const name = $("#signup-name").value.trim();
  const email = $("#signup-email").value.trim();
  const password = $("#signup-password").value;
  try {
    await api("/auth/signup", { method: "POST", auth: false, body: { name, email, password } });
    state.pendingEmail = email;
    setMsg("signup-msg", "Account created. Check your email for a code.", "success");
    showTab("confirm");
  } catch (err) {
    setMsg("signup-msg", err.message, "error");
  }
});

$("#confirm-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  setMsg("confirm-msg", "", "");
  const code = $("#confirm-code").value.trim();
  try {
    await api("/auth/confirm", { method: "POST", auth: false, body: { email: state.pendingEmail, code } });
    setMsg("confirm-msg", "Verified. You can log in now.", "success");
    showTab("login");
    $("#login-email").value = state.pendingEmail || "";
  } catch (err) {
    setMsg("confirm-msg", err.message, "error");
  }
});

$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  setMsg("login-msg", "", "");
  const email = $("#login-email").value.trim();
  const password = $("#login-password").value;
  try {
    const data = await api("/auth/login", { method: "POST", auth: false, body: { email, password } });
    state.accessToken = data.access_token;
    state.idToken = data.id_token;
    state.email = email;
    localStorage.setItem("let_access_token", state.accessToken);
    localStorage.setItem("let_id_token", state.idToken);
    localStorage.setItem("let_email", email);
    enterApp();
  } catch (err) {
    setMsg("login-msg", err.message, "error");
  }
});

$("#logout-btn").addEventListener("click", async () => {
  try { await api("/auth/logout", { method: "POST" }); } catch (_) { /* ignore */ }
  localStorage.removeItem("let_access_token");
  localStorage.removeItem("let_id_token");
  localStorage.removeItem("let_email");
  state.accessToken = null;
  $("#app-screen").classList.add("hidden");
  $("#auth-screen").classList.remove("hidden");
  showTab("login");
});

// ---------------------------------------------------------------- APP
function enterApp() {
  $("#auth-screen").classList.add("hidden");
  $("#app-screen").classList.remove("hidden");
  $("#user-email").textContent = state.email || "";
  $("#exp-date").valueAsDate = new Date();
  loadAll();
}

async function loadAll() {
  await Promise.all([loadExpenses(), loadTotal(), loadTopItem()]);
}

async function loadExpenses() {
  try {
    const data = await api("/expenses");
    state.expenses = data.expenses || [];
    renderRows();
  } catch (err) {
    toast(err.message, true);
  }
}

async function loadTotal() {
  try {
    const data = await api("/expenses/total");
    $("#total-amount").textContent = Number(data.total_spent).toFixed(2);
    $("#total-count").textContent = `${data.expense_count} ${data.expense_count === 1 ? "entry" : "entries"}`;
    renderCategoryBars(data.by_category || {}, data.total_spent || 0);
  } catch (err) {
    toast(err.message, true);
  }
}

async function loadTopItem() {
  try {
    const data = await api("/expenses/most-expensive");
    if (data.expense) {
      $("#top-item-title").textContent = data.expense.title;
      $("#top-item-amount").textContent = `${Number(data.expense.amount).toFixed(2)} — ${data.expense.category}`;
    } else {
      $("#top-item-title").textContent = "—";
      $("#top-item-amount").textContent = "No entries yet";
    }
  } catch (err) {
    toast(err.message, true);
  }
}

function renderCategoryBars(byCategory, total) {
  const wrap = $("#category-bars");
  wrap.innerHTML = "";
  const entries = Object.entries(byCategory).sort((a, b) => b[1] - a[1]).slice(0, 5);
  if (!entries.length) {
    wrap.innerHTML = `<p class="sub-label">No spending yet.</p>`;
    return;
  }
  entries.forEach(([cat, amount]) => {
    const pct = total > 0 ? Math.round((amount / total) * 100) : 0;
    const row = document.createElement("div");
    row.className = "cat-bar-row";
    row.innerHTML = `
      <span class="cat-bar-label">${cat}</span>
      <span class="cat-bar-track"><span class="cat-bar-fill" style="width:${pct}%"></span></span>
      <span class="cat-bar-value">${Number(amount).toFixed(2)}</span>
    `;
    wrap.appendChild(row);
  });
}

function renderRows() {
  const tbody = $("#expense-rows");
  if (!state.expenses.length) {
    tbody.innerHTML = `<tr class="empty-row"><td colspan="5">No entries yet. Post your first one on the left.</td></tr>`;
    return;
  }
  tbody.innerHTML = state.expenses.map((exp) => `
    <tr data-id="${exp.expense_id}">
      <td>${exp.date}</td>
      <td>${escapeHtml(exp.title)}${exp.note ? `<br><span class="sub-label">${escapeHtml(exp.note)}</span>` : ""}</td>
      <td><span class="row-category">${escapeHtml(exp.category)}</span></td>
      <td class="row-amount">${Number(exp.amount).toFixed(2)}</td>
      <td><button class="delete-btn" data-id="${exp.expense_id}">Delete</button></td>
    </tr>
  `).join("");

  tbody.querySelectorAll(".delete-btn").forEach((btn) => {
    btn.addEventListener("click", () => deleteExpense(btn.dataset.id));
  });
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

$("#expense-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  setMsg("expense-msg", "", "");
  const body = {
    title: $("#exp-title").value.trim(),
    amount: parseFloat($("#exp-amount").value),
    category: $("#exp-category").value,
    date: $("#exp-date").value,
    note: $("#exp-note").value.trim(),
  };
  try {
    await api("/expenses", { method: "POST", body });
    $("#expense-form").reset();
    $("#exp-date").valueAsDate = new Date();
    toast("Entry posted to the ledger.");
    loadAll();
  } catch (err) {
    setMsg("expense-msg", err.message, "error");
  }
});

async function deleteExpense(id) {
  try {
    await api(`/expenses/${id}`, { method: "DELETE" });
    toast("Entry removed.");
    loadAll();
  } catch (err) {
    toast(err.message, true);
  }
}

$("#refresh-btn").addEventListener("click", loadAll);

// ---------------------------------------------------------------- BOOT
if (state.accessToken) {
  enterApp();
}
