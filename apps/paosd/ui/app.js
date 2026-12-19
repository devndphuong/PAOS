// Định tuyến theo hash + làm mới. UI chỉ gọi API /v1/* (doc 04 §1), không đụng DB (P-M8-4).
import { h } from "./lib.js";
import * as processes from "./processes.js";
import * as explain from "./explain.js";
import * as projects from "./projects.js";
import * as knowledge from "./knowledge.js";

const SCREENS = { processes, explain, projects, knowledge };
const root = document.getElementById("view");
const statusEl = document.getElementById("status");
let timer = null;
let generation = 0;

async function show() {
  const [name = "processes", arg] = location.hash.slice(1).split("/");
  const screen = SCREENS[name] ?? processes;
  for (const a of document.querySelectorAll("#nav a")) a.classList.toggle("active", a.dataset.screen === name);
  const mine = ++generation;
  const ctx = { arg, refresh: show };
  try {
    const out = document.createElement("div");
    await screen.render(out, ctx);
    if (mine === generation) { root.replaceChildren(...out.childNodes); }
    statusEl.textContent = "paosd ●"; statusEl.className = "status ok";
  } catch (e) {
    if (mine === generation) root.replaceChildren(h("p", { class: "empty" }, `Lỗi: ${e.message}`));
    statusEl.textContent = "mất kết nối ●"; statusEl.className = "status err";
  }
  clearTimeout(timer);
  if (screen.refreshMs) timer = setTimeout(show, screen.refreshMs);
}

addEventListener("hashchange", show);
show();
