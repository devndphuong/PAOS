// Định tuyến theo hash + làm mới. UI chỉ gọi API /v1/* (doc 04 §1), không đụng DB (P-M8-4).
import { h } from "./lib.js";
import * as processes from "./processes.js";
import * as explain from "./explain.js";
import * as projects from "./projects.js";
import * as knowledge from "./knowledge.js";
import * as overview from "./overview.js";
import * as memory from "./memory.js";
import * as events from "./events.js";
import * as system from "./system.js";
import * as settings from "./settings.js";

const SCREENS = { overview, processes, explain, projects, knowledge, memory, events, system, settings };
const root = document.getElementById("view");
const statusEl = document.getElementById("status");
let timer = null;
let generation = 0;

// Đang gõ vào ô nhập thì KHÔNG vẽ lại (làm mới tự động sẽ xóa chữ đang gõ).
const typing = () => root.contains(document.activeElement) && ["TEXTAREA", "INPUT", "SELECT"].includes(document.activeElement.tagName);

async function show(auto = false) {
  if (auto === true && typing()) { timer = setTimeout(() => show(true), 1000); return; }
  const [name = "overview", arg] = location.hash.slice(1).split("/");
  const screen = SCREENS[name] ?? overview;
  for (const a of document.querySelectorAll("#nav a")) a.classList.toggle("active", a.dataset.screen === name);
  const mine = ++generation;
  const ctx = { arg, refresh: () => show() };
  try {
    const out = document.createElement("div");
    await screen.render(out, ctx);
    if (mine === generation) { root.replaceChildren(...out.childNodes); }
    statusEl.textContent = "● paosd đang chạy"; statusEl.className = "status ok";
  } catch (e) {
    if (mine === generation) root.replaceChildren(h("p", { class: "empty" }, `Lỗi: ${e.message}`));
    statusEl.textContent = "● mất kết nối paosd"; statusEl.className = "status err";
  }
  clearTimeout(timer);
  if (screen.refreshMs && !screen.isPaused?.()) timer = setTimeout(() => show(true), screen.refreshMs);
}

addEventListener("hashchange", () => show());
show();

// Nút tắt hệ thống: dừng êm paosd (POST /v1/restart?stop_only=true), rồi báo cách bật lại.
document.getElementById("power").addEventListener("click", async () => {
  if (!confirm("Tắt PAOS? Các việc đang chạy sẽ dừng. Bật lại bằng lệnh: paosctl app")) return;
  try { await fetch("/v1/restart?stop_only=true", { method: "POST" }); } catch { /* đã tắt */ }
  clearTimeout(timer); generation++;
  root.replaceChildren(h("div", { class: "empty" }, h("h2", {}, "PAOS đã tắt"),
    h("p", {}, "Toàn bộ dữ liệu đã được ghi an toàn. Để bật lại, chạy trong PowerShell:"), h("code", {}, "paosctl app")));
  statusEl.textContent = "● đã tắt"; statusEl.className = "status err";
});
