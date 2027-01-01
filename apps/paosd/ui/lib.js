// Lớp dùng chung: gọi API Kernel (/v1/*, cùng origin), dựng DOM an toàn, hộp thoại "vì sao".
// Chỉ dùng textContent — KHÔNG gán HTML thô từ dữ liệu API (chống XSS).

export const brandNow = () => decodeURIComponent(/(?:^|; )paos_brand=([^;]*)/.exec(document.cookie)?.[1] || "brand_default");
/** Khóa lưu nháp trên trình duyệt, riêng cho từng thương hiệu. */
export const draftKey = (name) => (brandNow() === "brand_default" ? name : `${name}:${brandNow()}`);

export async function api(path, options) {
  const res = await fetch(path, options);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (body.code === "BRAND_MISSING") location.reload(); // đã lưu trữ: máy chủ vừa bỏ cookie
      detail = JSON.stringify(body.detail ?? detail);
    } catch { /* giữ statusText */ }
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

export function pill(text, kind = "") { return h("span", { class: `pill ${kind || text}` }, text); }

export function table(headers, rows) {
  return h("div", { class: "tablewrap" }, h("table", {}, h("tr", {}, ...headers.map((t) => h("th", {}, t))), ...rows));
}

export function intro(title, text) { return [h("h2", {}, title), h("p", { class: "lede" }, text)]; }

export function shortTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString("vi-VN");
}

export function bytes(n) {
  if (n == null) return "—";
  const u = ["B", "KB", "MB", "GB"]; let i = 0; let v = n;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(i ? 1 : 0)} ${u[i]}`;
}

export function duration(sec) {
  if (sec < 60) return `${sec}s`;
  if (sec < 3600) return `${Math.floor(sec / 60)}m ${sec % 60}s`;
  return `${Math.floor(sec / 3600)}h ${Math.floor((sec % 3600) / 60)}m`;
}

export async function postJson(path, body) {
  return api(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body ?? {}) });
}

/** Xóa hẳn: hỏi lại, xóa, rồi nói đúng thứ đã xóa và thứ phải giữ (ADR-0076). */
export async function erase(path, question, done, body) {
  if (!confirm(`${question}\n\nXóa cả tệp trên máy này, không lấy lại được.`)) return;
  const options = body ? { method: "DELETE", headers: { "content-type": "application/json" }, body: JSON.stringify(body) } : { method: "DELETE" };
  try {
    const { kept = [] } = await api(path, options);
    toast(kept.length ? `Đã xóa. Giữ lại ${kept.length} mục: ${kept[0]}` : "Đã xóa hẳn");
  } catch (e) { toast(e.message, "err"); return; }
  await done();
}

export function toast(text, kind = "ok") {
  const el = h("div", { class: `toast ${kind}` }, text);
  document.body.append(el);
  setTimeout(() => el.remove(), 4000);
}
