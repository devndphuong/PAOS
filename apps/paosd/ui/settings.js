// Màn "Cài đặt & lưu trữ": xem/đổi nơi lưu dữ liệu (ADR-0038). Mọi thứ chỉ ở máy bạn.
import { intro, api, h, postJson, toast, pill } from "./lib.js";

const LABEL = { data_dir: "Thư mục lưu dữ liệu", docs_dir: "Thư mục tài liệu tra cứu", port: "Cổng giao diện", searxng_url: "Địa chỉ SearXNG" };
const SRC = { env: "biến môi trường", file: "file cấu hình", default: "mặc định" };
const DERIVED = { database: "Cơ sở dữ liệu", artifacts: "Sản phẩm (video, kịch bản…)", plugins: "Plugin đã cài", exports: "Thư mục gốc" };
let editing = false; // đang sửa thì không vẽ lại
export const isPaused = () => editing;

async function waitBack(port) {
  for (let i = 0; i < 40; i++) {
    await new Promise((r) => setTimeout(r, 750));
    try {
      const r = await fetch(`${location.protocol}//127.0.0.1:${port}/v1/health`, { mode: "no-cors" });
      if (r) return true;
    } catch { /* chưa lên */ }
  }
  return false;
}

const act = (method, path, body) => api(path, { method, headers: { "content-type": "application/json", "x-paos-action": "chatgpt" }, body: body ? JSON.stringify(body) : undefined });
let busy = ""; // việc ChatGPT đang chạy, để lần vẽ lại sau không mất trạng thái
let reply = "";

async function chatgpt() {
  const s = await api("/v1/chatgpt").catch(() => null);
  if (!s) return h("span");
  const run = (label, work) => async () => {
    if (busy) return;
    busy = label; reply = "";
    status.textContent = `${label}…`;
    try { reply = (await work()) ?? ""; } catch (e) { reply = e.message; toast(e.message, "err"); }
    busy = "";
    status.textContent = reply;
  };
  const status = h("p", { class: "hint", "aria-live": "polite" }, busy ? `${busy}…` : reply || (s.last_error ? `Lần dùng gần nhất: ${s.last_error}` : ""));
  const box = h("input", { type: "checkbox", id: "gpt-all" });
  box.checked = s.all_screens;
  box.addEventListener("change", () => act("PUT", "/v1/chatgpt", { all_screens: box.checked }).catch((e) => toast(e.message, "err")));
  const login = h("button", { class: s.signed_in ? "btn" : "btn primary", onclick: run("Đang mở trang đăng nhập", async () => { await act("POST", "/v1/chatgpt/login"); return "Đăng nhập ở trang OpenAI vừa mở trong trình duyệt. Trạng thái ở đây tự cập nhật."; }) }, s.signed_in ? "Đăng nhập lại" : "Đăng nhập ChatGPT");
  return h("div", { class: "panel" }, h("h3", {}, "ChatGPT ", !s.installed ? pill("chưa cài", "warn") : s.signed_in ? pill("đã kết nối", "ok") : pill("chưa đăng nhập", "warn")),
    h("p", { class: "hint" }, "Dùng tài khoản ChatGPT của bạn, gói Free cũng được. PAOS không dùng khóa API nên không phát sinh tiền; hết lượt miễn phí thì dừng và chuyển sang mô hình trên máy."),
    h("div", { class: "row wrap" }, s.installed ? login : h("button", { class: "btn primary", onclick: run("Đang cài Codex CLI (khoảng 500 MB)", async () => { await act("POST", "/v1/chatgpt/install"); return "Đã cài xong, giờ bấm Đăng nhập ChatGPT."; }) }, "Cài công cụ kết nối"),
      s.signed_in ? h("button", { class: "btn", onclick: run("Đang hỏi thử", async () => `ChatGPT trả lời: ${(await act("POST", "/v1/chatgpt/test")).text}`) }, "Hỏi thử một câu") : ""),
    status,
    h("label", { class: "row", for: "gpt-all" }, box, h("span", {}, "Cho mọi màn của PAOS dùng ChatGPT thay mô hình trên máy")),
    h("p", { class: "hint" }, "Khi bật, nội dung bạn nhập ở các màn đó (truyện, tài liệu, ý tưởng…) được gửi tới OpenAI. Đang tắt thì chỉ màn Hội thoại hoạt hình dùng, khi bạn chọn ChatGPT ở đó."));
}

export async function render(root) {
  const cfg = await api("/v1/config");
  const gpt = await chatgpt();
  const inputs = {};
  const rows = cfg.items.map((it) => {
    const input = h("input", { value: it.value ?? "", placeholder: String(it.default || "(trống)"), class: "wide", spellcheck: "false" });
    input.addEventListener("input", () => { editing = true; });
    inputs[it.key] = input;
    return h("div", { class: "field" }, h("label", {}, LABEL[it.key] ?? it.key, " ", pill(SRC[it.source], it.source === "env" ? "warn" : "info")),
      input, h("div", { class: "hint" }, it.description, it.source === "env" ? ` Đang bị biến môi trường ${it.env} ghi đè — sửa ở đây sẽ không có tác dụng cho tới khi bạn bỏ biến đó.` : ""));
  });
  const save = async (restart) => {
    const values = Object.fromEntries(Object.entries(inputs).map(([k, el]) => [k, el.value.trim()]));
    try {
      await api("/v1/config", { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ values }) });
      editing = false;
      if (!restart) { toast("Đã lưu. Khởi động lại paosd để áp dụng."); location.reload(); return; }
      toast("Đang khởi động lại paosd…");
      await postJson("/v1/restart");
      const port = values.port || location.port || 8787;
      if (await waitBack(port)) location.href = `${location.protocol}//127.0.0.1:${port}/#settings`;
      else toast("paosd chưa lên lại — chạy: paosctl app", "err");
    } catch (e) { toast(`Không lưu được: ${e.message}`, "err"); }
  };
  const open = async (target) => { try { await postJson("/v1/open-folder", { target }); } catch (e) { toast(e.message, "err"); } };
  const derived = h("div", { class: "panel" }, h("h3", {}, "Dữ liệu thực sự nằm ở đâu"),
    ...Object.entries(cfg.derived).map(([k, v]) => h("div", { class: "where" }, h("b", {}, DERIVED[k] ?? k, ": "), h("code", {}, v), " ", cfg.exists[k] ? null : pill("chưa tạo", "warn"))),
    h("div", { class: "row", style: "margin-top:12px" }, h("button", { class: "btn", onclick: () => open("data") }, "📂 Mở thư mục dữ liệu"), h("button", { class: "btn", onclick: () => open("artifacts") }, "📂 Mở thư mục sản phẩm")));
  const warn = cfg.restart_needed ? h("div", { class: "note warn" }, `Cấu hình đã lưu trỏ tới một nơi khác với nơi paosd đang dùng (${cfg.running.data_dir}). Bấm “Lưu & khởi động lại” để chuyển sang nơi mới.`) : null;
  root.replaceChildren(...intro("Cài đặt & lưu trữ", "Chọn nơi PAOS lưu video, kịch bản, cơ sở dữ liệu. Ví dụ: D:\\Dl\\PAOS\\DB. Chỉ nghe ở máy bạn (127.0.0.1). Dữ liệu chỉ rời máy khi bạn dùng ChatGPT ở mục bên dưới."),
    warn ?? h("span"),
    h("div", { class: "panel" }, ...rows,
      h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => save(true) }, "Lưu & khởi động lại"), h("button", { class: "btn", onclick: () => save(false) }, "Chỉ lưu"),
        h("span", { class: "hint" }, `File cấu hình: ${cfg.config_file}`))),
    h("div", { class: "note" }, "Lưu ý: đổi thư mục dữ liệu sẽ bắt đầu với dữ liệu TRỐNG ở nơi mới — dữ liệu cũ vẫn nguyên ở thư mục cũ (không bị xóa hay tự chuyển). Muốn mang theo, dùng paosctl export rồi paosctl import."),
    gpt, derived);
}
export const refreshMs = 4000;
