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
import * as studio from "./studio.js";
import * as flow from "./flow.js";
import * as film from "./film.js";
import * as create from "./create.js";
import * as review from "./review.js";
import * as read from "./read.js";
import * as toon from "./toon.js";
import * as brands from "./brands.js";
import * as channels from "./channels.js";
import * as lessons from "./lessons.js";
import * as publish from "./publish.js";
import * as insights from "./insights.js";
import * as post from "./post.js";
import * as result from "./result.js";
import * as manager from "./manager.js";
import { mountBell } from "./notify.js";

const SCREENS = { manager, channels, post, result, publish, insights, lessons, brands, create, toon, read, review, film, flow, studio, overview, processes, explain, projects, knowledge, memory, events, system, settings };
const root = document.getElementById("view");
const statusEl = document.getElementById("status");
let timer = null;
let generation = 0;

// Đang gõ vào ô nhập thì KHÔNG vẽ lại (làm mới tự động sẽ xóa chữ đang gõ).
const typing = () => root.contains(document.activeElement) && ["TEXTAREA", "INPUT", "SELECT"].includes(document.activeElement.tagName);

// Đang phát video/âm thanh thì không làm mới.
const playing = () => [...root.querySelectorAll("video, audio")].some((m) => !m.paused && !m.ended);

async function show(auto = false) {
  if (auto === true && (typing() || playing())) { timer = setTimeout(() => show(true), 1000); return; }
  const [name, arg] = (location.hash.slice(1) || "manager").split("/");
  const screen = SCREENS[name] ?? overview;
  if (auto === true && screen.changed && !(await screen.changed().catch(() => true))) {
    timer = setTimeout(() => show(true), screen.refreshMs);
    return;
  }
  for (const a of document.querySelectorAll("#nav a")) {
    const mine = a.dataset.screen === (name === "result" ? "post" : name);
    a.classList.toggle("active", mine);
    if (mine && a.closest("details")) a.closest("details").open = true;
  }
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

// PAOS vừa cập nhật thì trang đang mở vẫn chạy giao diện cũ. Chuyển màn là lúc tải lại an toàn,
// vì không có chữ nào đang gõ dở; chưa chuyển màn thì hiện nút để bạn tự bấm.
let build = null, stale = false;
async function checkBuild() {
  const seen = await fetch("/v1/health").then((r) => r.json()).catch(() => ({}));
  if (!seen.build) return;
  const now = `${seen.build}:${seen.ui}`;
  build ??= now;
  if (now === build || stale) return;
  stale = true;
  document.body.append(h("button", { class: "toast note-pop ok", onclick: () => location.reload() }, h("b", {}, "PAOS vừa cập nhật"), h("span", {}, "Bấm để dùng bản mới")));
}
checkBuild(); setInterval(checkBuild, 15000);

addEventListener("hashchange", () => (stale ? location.reload() : show()));
brands.mountPicker(document.getElementById("brand-pick")).catch(() => {});
mountBell(document.getElementById("bell"));
show();

// Nút tắt TOÀN BỘ: mọi paosd ở mọi cổng + Ollama (POST /v1/shutdown-all, ADR-0040).
document.getElementById("power").addEventListener("click", async () => {
  if (!confirm("Tắt TOÀN BỘ PAOS (mọi cổng, cả Ollama)? Việc đang chạy sẽ dừng. Bật lại bằng: paosctl app")) return;
  try {
    const res = await fetch("/v1/shutdown-all", { method: "POST", headers: { "x-paos-action": "shutdown-all" } });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
  } catch (e) { alert(`Không tắt được: ${e.message}. Hãy chạy file TatPAOS.cmd.`); return; }
  clearTimeout(timer); generation++;
  root.replaceChildren(h("div", { class: "empty" }, h("h2", {}, "Đang tắt toàn bộ PAOS"),
    h("p", {}, "Sau vài giây không còn gì chạy ở cổng nào. Để bật lại, chạy file BatPAOS.cmd hoặc lệnh:"), h("code", {}, "paosctl app")));
  statusEl.textContent = "● đã tắt"; statusEl.className = "status err";
});
