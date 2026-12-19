# paos.document

Plugin thứ hai đi qua loader thật (ADR-0032/0033): Agent + Workflow + 2 Capability + Provider.

- `doc.parse@1`: đọc .txt/.md; PDF/ảnh -> `has_text_layer=false`.
- `doc.ocr@1`: STUB tất định (đọc `<file>.ocr.txt` cạnh file nếu có). Chưa có engine OCR thật.
- Workflow `document.process@1`: parse (+OCR nếu cần) -> tóm tắt qua `text.generate@1`.
- Quyền `fs.read` chỉ là KHAI BÁO (BL-025); chưa cưỡng chế.
