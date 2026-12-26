// Twiggy Genie front end: plain JavaScript, no build step.
// Talks to: /api/eval/token, /api/auth/*, /api/me, /api/cart, /api/orders, /api/chat (streaming).

const $ = (sel) => document.querySelector(sel);
const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const DIETS = [["veg", "Vegetarian"], ["jain", "Jain"], ["eggetarian", "Eggetarian"], ["nonveg", "Non-veg"]];
const ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish"];
const SUGGESTIONS = [
  "Order something spicy under ₹300 that arrives in 30 minutes",
  "Get me a light Jain lunch",
  "Chicken biryani for two",
  "A dessert under ₹150",
  "Something nice",
];
const LIFECYCLE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];

let token = localStorage.getItem("twiggy_token");
let busy = false;

// ---------------------------------------------------------------- helpers
async function api(path, opts = {}) {
  const res = await fetch(path, {
    ...opts,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.message || data.detail?.[0]?.msg || data.detail || `HTTP ${res.status}`);
  return data;
}
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const rupees = (n) => `₹${n}`;

// ---------------------------------------------------------------- auth screen
function profileFieldsHTML() {
  return `
    <label>Diet <select name="diet">${DIETS.map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select></label>
    <label>City <select name="city">${CITIES.map((c) => `<option>${c}</option>`).join("")}</select></label>
    <label>Budget (₹) <input name="budget" type="number" value="500" min="0"></label>
    <div class="allergen-box"><span class="muted small" style="width:100%">Allergies</span>
      ${ALLERGENS.map((a) => `<label><input type="checkbox" name="allergens" value="${a}">${a.replace("_", " ")}</label>`).join("")}
    </div>`;
}
document.querySelectorAll(".profile-fields").forEach((el) => (el.innerHTML = profileFieldsHTML()));

document.querySelectorAll(".tab").forEach((t) =>
  t.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === t));
    ["demo", "login", "signup"].forEach((n) => $(`#form-${n}`).classList.toggle("hidden", n !== t.dataset.tab));
    $("#auth-error").textContent = "";
  })
);

function readForm(form) {
  const fd = new FormData(form);
  const out = Object.fromEntries([...fd.entries()].filter(([k]) => k !== "allergens"));
  if (form.querySelector('[name="allergens"]')) out.allergens = fd.getAll("allergens");
  if (out.budget !== undefined) out.budget = Number(out.budget || 0);
  return out;
}

async function handleAuth(e, path) {
  e.preventDefault();
  $("#auth-error").textContent = "";
  try {
    const { token: t } = await api(path, { method: "POST", body: readForm(e.target) });
    token = t;
    localStorage.setItem("twiggy_token", t);
    await enterApp();
  } catch (err) {
    $("#auth-error").textContent = err.message;
  }
}
$("#form-demo").addEventListener("submit", (e) => handleAuth(e, "/api/eval/token"));
$("#form-login").addEventListener("submit", (e) => handleAuth(e, "/api/auth/login"));
$("#form-signup").addEventListener("submit", (e) => handleAuth(e, "/api/auth/signup"));

$("#btn-logout").addEventListener("click", () => {
  localStorage.removeItem("twiggy_token");
  token = null;
  location.reload();
});
$("#btn-reset").addEventListener("click", async () => {
  await api("/api/chat/reset", { method: "POST" });
  $("#messages").innerHTML = "";
  greet();
});

// ---------------------------------------------------------------- app
async function enterApp() {
  let me;
  try {
    me = await api("/api/me");
  } catch {
    localStorage.removeItem("twiggy_token");
    token = null;
    $("#auth").classList.remove("hidden");
    return;
  }
  $("#auth").classList.add("hidden");
  $("#app").classList.remove("hidden");
  const allergies = me.allergens.length ? `no ${me.allergens.join(", ").replaceAll("_", " ")}` : "no allergies";
  $("#profile-pill").textContent = `${me.diet} · ${allergies} · ${me.city} · budget ₹${me.budget}`;
  $("#suggestions").innerHTML = SUGGESTIONS.map((s) => `<button class="chip">${esc(s)}</button>`).join("");
  document.querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => send(c.textContent)));
  greet();
  renderCart(await api("/api/cart"));
  refreshOrders();
}

function greet() {
  addMsg("bot", "Hi! I'm Genie 🧞 Tell me what you feel like eating: a dish, a cuisine, a budget or how fast you need it.");
}

function addMsg(kind, text) {
  const el = document.createElement("div");
  el.className = `msg ${kind}`;
  el.textContent = text;
  $("#messages").appendChild(el);
  scroll();
  return el;
}
const scroll = () => ($("#messages").scrollTop = $("#messages").scrollHeight);

function addTrace() {
  const el = document.createElement("div");
  el.className = "trace";
  el.innerHTML = `<details open><summary>🔧 tool calls</summary><div class="rows"></div></details>`;
  $("#messages").appendChild(el);
  return el.querySelector(".rows");
}

// ---------------------------------------------------------------- chat (streaming)
$("#chat-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = $("#chat-input").value.trim();
  if (text) send(text);
});

async function send(text) {
  if (busy) return;
  busy = true;
  $("#send-btn").disabled = true;
  $("#chat-input").value = "";
  addMsg("user", text);
  let bubble = null, trace = null;

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({ message: text }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).message || `HTTP ${res.status}`);

    // Read the Server-Sent Events stream: lines like `data: {...}` separated by blank lines.
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let idx;
      while ((idx = buffer.indexOf("\n\n")) >= 0) {
        const line = buffer.slice(0, idx).trim();
        buffer = buffer.slice(idx + 2);
        if (!line.startsWith("data:")) continue;
        const ev = JSON.parse(line.slice(5));

        if (ev.type === "text") {
          if (!bubble) bubble = addMsg("bot", "");
          bubble.textContent += ev.delta;
          scroll();
        } else if (ev.type === "tool_call") {
          bubble = null; // text after tools goes in a new bubble
          if (!trace) trace = addTrace();
          trace.insertAdjacentHTML("beforeend",
            `<div class="call">→ ${esc(ev.name)}(${esc(JSON.stringify(ev.args))})</div>`);
          scroll();
        } else if (ev.type === "tool_result") {
          trace?.insertAdjacentHTML("beforeend",
            `<div class="res ${ev.ok ? "ok" : "bad"}">${ev.ok ? "✓" : "✗"} ${esc(ev.summary)}</div>`);
          scroll();
        } else if (ev.type === "cart") {
          renderCart(ev.cart);
        } else if (ev.type === "order") {
          refreshOrders();
        } else if (ev.type === "done") {
          const s = ev.stats;
          const el = document.createElement("div");
          el.className = "stats";
          el.textContent = `${s.tool_calls} tool calls · ${s.latency_s}s · ${s.prompt_tokens + s.completion_tokens} tokens`;
          $("#messages").appendChild(el);
          scroll();
        } else if (ev.type === "error") {
          addMsg("error", ev.message);
        }
      }
    }
  } catch (err) {
    addMsg("error", err.message);
  } finally {
    busy = false;
    $("#send-btn").disabled = false;
    $("#chat-input").focus();
  }
}

// ---------------------------------------------------------------- cart + orders panels
function renderCart(cart) {
  if (!cart || !cart.items?.length) {
    $("#cart").innerHTML = `<p class="muted small">Empty. Ask Genie for something tasty.</p>`;
    return;
  }
  $("#cart").innerHTML = `
    <div class="muted small">${esc(cart.restaurant?.name ?? "")}</div>
    ${cart.items.map((i) => `
      <div class="line"><span>${i.quantity} × ${esc(i.name)} <span class="tag">${i.veg_type} · 🌶${i.spice_level}</span></span>
      <span>${rupees(i.line_total)}</span></div>`).join("")}
    <div class="total"><span>Subtotal</span><span>${rupees(cart.subtotal)}</span></div>
    ${cart.eta_minutes ? `<div class="muted small">ETA about ${cart.eta_minutes} min</div>` : ""}`;
}

let orderTimer = null;
async function refreshOrders() {
  const { orders } = await api("/api/orders").catch(() => ({ orders: [] }));
  if (!orders.length) {
    $("#orders").innerHTML = `<p class="muted small">No orders yet.</p>`;
    return;
  }
  $("#orders").innerHTML = orders.slice(0, 5).map((o) => {
    const step = LIFECYCLE.indexOf(o.status);
    return `<div class="order">
      <div class="line"><span>${esc(o.restaurant.name)}</span><span>${rupees(o.total)}</span></div>
      <div class="steps">${LIFECYCLE.map((_, i) => `<span class="${i <= step ? "on" : ""}"></span>`).join("")}</div>
      <span class="status">${o.status.replaceAll("_", " ")}</span>
      ${o.status !== "DELIVERED" && o.status !== "CANCELLED" ? `<span class="muted small"> · ${o.minutes_remaining} min left</span>` : ""}
      <div class="muted small">${esc(o.order_id)}</div>
    </div>`;
  }).join("");
  // live tracking: poll while any order is still on its way
  clearTimeout(orderTimer);
  if (orders.some((o) => !["DELIVERED", "CANCELLED"].includes(o.status))) orderTimer = setTimeout(refreshOrders, 10000);
}

// ---------------------------------------------------------------- start
if (token) enterApp();
else $("#auth").classList.remove("hidden");
