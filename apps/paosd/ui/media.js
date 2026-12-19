// Chọn ảnh/clip của bạn cho video: tải lên, XEM TRƯỚC, sắp theo thứ tự chọn (ADR-0040).
import { api, h, toast, bytes } from "./lib.js";

const picked = []; // tên file theo đúng thứ tự sẽ xuất hiện trong video
const rawUrl = (name) => `/v1/media/${encodeURIComponent(name)}/raw`;

export const pickedMedia = () => [...picked];

export function mediaPicker() {
  const grid = h("div", { class: "thumbs" });
  const status = h("span", { class: "hint" });
  const input = h("input", { type: "file", multiple: true, accept: ".jpg,.jpeg,.png,.webp,.mp4,.mov,.webm,.m4v" });

  const toggle = (name) => {
    const i = picked.indexOf(name);
    if (i >= 0) picked.splice(i, 1); else picked.push(name);
  };

  const draw = (items) => {
    const known = new Set(items.map((m) => m.name));
    for (let i = picked.length - 1; i >= 0; i--) if (!known.has(picked[i])) picked.splice(i, 1);
    grid.replaceChildren(...items.map((m) => {
      const order = picked.indexOf(m.name);
      const preview = m.kind === "clip"
        ? h("video", { src: rawUrl(m.name), muted: true, controls: true, preload: "metadata" })
        : h("img", { src: rawUrl(m.name), alt: m.name, loading: "lazy" });
      return h("figure", { class: order >= 0 ? "thumb sel" : "thumb" }, preview,
        h("figcaption", {}, h("span", { class: "ell", title: m.name }, m.name), h("small", {}, `${m.kind === "clip" ? "clip" : "ảnh"} · ${bytes(m.bytes)}`)),
        h("div", { class: "row between" },
          h("button", { class: order >= 0 ? "btn primary" : "btn", onclick: () => { toggle(m.name); draw(items); } }, order >= 0 ? `✓ Cảnh ${order + 1}` : "Chọn"),
          h("button", { class: "btn danger", title: "Xóa khỏi kho", onclick: async () => {
            if (!confirm(`Xóa "${m.name}" khỏi kho ảnh/clip?`)) return;
            try { await api(`/v1/media/${encodeURIComponent(m.name)}`, { method: "DELETE" }); await reload(); } catch (e) { toast(e.message, "err"); }
          } }, "Xóa")));
    }));
    status.textContent = picked.length
      ? `Đã chọn ${picked.length} cảnh — video sẽ dùng đúng ảnh/clip này theo thứ tự.`
      : "Chưa chọn gì — video sẽ dùng thẻ chữ.";
  };

  const reload = async () => {
    try { draw(await api("/v1/media")); } catch (e) { status.textContent = `Không đọc được kho: ${e.message}`; }
  };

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
  });

  reload();
  return h("div", { class: "media-picker" },
    h("h4", {}, "Ảnh sản phẩm / clip người thật của bạn (tùy chọn)"),
    h("p", { class: "hint" }, "PAOS không tự quay hay tạo người thật. Đưa vào ảnh sản phẩm và clip có người (bạn quay, hoặc tải từ kho miễn phí); PAOS ghép chúng với giọng đọc và phụ đề, ảnh được phóng/thu nhẹ cho sinh động."),
    input, status, grid);
}
