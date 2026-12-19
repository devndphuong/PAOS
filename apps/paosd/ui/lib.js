// Lớp dùng chung: gọi API Kernel (/v1/*, cùng origin), dựng DOM an toàn, hộp thoại "vì sao".
// Chỉ dùng textContent — KHÔNG gán HTML thô từ dữ liệu API (chống XSS).

export async function api(path, options) {
  const res = await fetch(path, options);
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = JSON.stringify((await res.json()).detail ?? detail); } catch { /* giữ statusText */ }
    throw new Error(`${res.status} ${detail}`);
  }
  return res.json();
}

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c == null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export function empty(text) { return h("div", { class: "empty" }, text); }

export function fmtDuration(startIso, endIso) {
  if (!startIso) return "—";
  const ms = (endIso ? new Date(endIso) : new Date()) - new Date(startIso);
  const s = Math.max(0, Math.round(ms / 1000));
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
}

export function money(amount, currency) {
  return `${Number(amount).toLocaleString("vi-VN", { maximumFractionDigits: 4 })} ${currency}`;
}

// UX-03: mọi con số bấm được để xem VÌ SAO. `explain` trả về phần tử nội dung của hộp thoại.
export function whyNumber(label, title, explain) {
  return h("button", { class: "why num", title: "Bấm để xem vì sao", onclick: async () => {
    const body = document.getElementById("why-body");
    body.replaceChildren(h("h3", {}, title), h("p", { class: "hint" }, "Đang tải…"));
    document.getElementById("why").showModal();
    try {
      body.replaceChildren(h("h3", {}, title), await explain());
    } catch (e) {
      body.replaceChildren(h("h3", {}, title), h("p", {}, `Không giải thích được: ${e.message}`));
    }
  } }, label);
}

export function kv(obj) {
  return h("pre", {}, JSON.stringify(obj, null, 2));
}
