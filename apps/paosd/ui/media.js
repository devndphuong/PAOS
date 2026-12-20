// Chọn ảnh/clip của bạn cho video: tải lên, XEM TRƯỚC, sắp theo thứ tự chọn (ADR-0040).
import { api, h, toast, bytes } from "./lib.js";

const picked = []; // tên file theo đúng thứ tự sẽ xuất hiện trong video
const rawUrl = (name) => `/v1/media/${encodeURIComponent(name)}/raw`;

export const pickedMedia = () => [...picked];
const redraws = new Set(); // mỗi màn có một khung chọn ảnh, cùng danh sách đã chọn
// Gọi sau khi giao việc (dọn form) hoặc khi "Sửa & chạy lại" (nạp ảnh của việc cũ).
export function setPickedMedia(names) {
  picked.splice(0, picked.length, ...names);
  for (const redraw of redraws) redraw();
}

export function mediaPicker() {
  const grid = h("div", { class: "thumbs" });
  const library = h("div", { class: "thumbs" });
  const summary = h("summary", {}, "Ảnh/clip đã tải trước đây");
  const status = h("span", { class: "hint" });
  const input = h("input", { type: "file", multiple: true, accept: ".jpg,.jpeg,.png,.webp,.mp4,.mov,.webm,.m4v" });
  let items = [];

  const card = (m) => {
    const order = picked.indexOf(m.name);
    const preview = m.kind === "clip"
      ? h("video", { src: rawUrl(m.name), muted: true, controls: true, preload: "metadata" })
      : h("img", { src: rawUrl(m.name), alt: m.name, loading: "lazy" });
    const toggle = () => { if (order >= 0) picked.splice(order, 1); else picked.push(m.name); draw(); };
    return h("figure", { class: order >= 0 ? "thumb sel" : "thumb" }, preview,
      h("figcaption", {}, h("span", { class: "ell", title: m.name }, m.name), h("small", {}, `${m.kind === "clip" ? "clip" : "ảnh"} · ${bytes(m.bytes)}`)),
      h("div", { class: "row between" },
        h("button", { class: order >= 0 ? "btn primary" : "btn", onclick: toggle }, order >= 0 ? `Bỏ cảnh ${order + 1}` : "Chọn"),
        h("button", { class: "btn danger", title: "Xóa hẳn khỏi máy", onclick: async () => {
          if (!confirm(`Xóa hẳn "${m.name}" khỏi kho trên máy?`)) return;
          try { await api(`/v1/media/${encodeURIComponent(m.name)}`, { method: "DELETE" }); await reload(); } catch (e) { toast(e.message, "err"); }
        } }, "Xóa")));
  };

  const draw = () => {
    const visual = items.filter((m) => m.kind === "photo" || m.kind === "clip");
    const byName = new Map(visual.map((m) => [m.name, m]));
    for (let i = picked.length - 1; i >= 0; i--) if (!byName.has(picked[i])) picked.splice(i, 1);
    grid.replaceChildren(...picked.map((n) => card(byName.get(n))));
    const rest = visual.filter((m) => !picked.includes(m.name));
    library.replaceChildren(...rest.map(card));
    summary.textContent = `Ảnh/clip đã tải trước đây (${rest.length})`;
    status.textContent = picked.length
      ? `Đã chọn ${picked.length} cảnh — video dùng đúng ảnh/clip này theo thứ tự.`
      : "Chưa chọn gì — video sẽ dùng thẻ chữ.";
  };

  const reload = async () => {
    try { items = await api("/v1/media"); draw(); } catch (e) { status.textContent = `Không đọc được kho: ${e.message}`; }
  };
  redraws.add(draw);

  input.addEventListener("change", async () => {
    for (const file of input.files) {
      status.textContent = `Đang tải lên ${file.name}…`;
      try {
        const saved = await api(`/v1/media/${encodeURIComponent(file.name)}`, { method: "PUT", body: file });
        picked.push(saved.name);
      } catch (e) { toast(`${file.name}: ${e.message}`, "err"); }
    }
    input.value = "";
    await reload();
    window.dispatchEvent(new CustomEvent("media-changed"));
  });

  reload();
  return h("div", { class: "media-picker" },
    h("h4", {}, "Ảnh sản phẩm / clip người thật của bạn (tùy chọn)"),
    h("p", { class: "hint" }, "PAOS không tự quay hay tạo người thật. Đưa vào ảnh sản phẩm và clip có người; khi giao việc, chúng được chép vào thư mục hinh-anh của việc đó."),
    input, status, grid, h("details", {}, summary, library));
}
