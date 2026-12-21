---
name: Văn phòng (điều phối)
description: "Điều phối file văn phòng: Word, PDF, Excel, PowerPoint, biên bản họp thành việc."
description_en: "Office hub: Word, PDF, Excel, PowerPoint, and meeting notes into action items."
group: "Hermes · Office"
---

# Văn phòng - điều phối file

## Khi nào dùng

User gửi hoặc nhờ tạo/sửa file Word, PDF, Excel, PowerPoint, hoặc biến biên bản
thành danh sách việc. Slide HTML đẹp để chiếu thì chuyển `slide-wright`, không dừng ở PPTX tóm tắt.

## Menu chọn (1 skill chính)

| File / việc | Skill chính |
|---|---|
| `.docx` tạo, đọc, sửa, mẫu, rà | `docx` |
| `.pdf` tạo, đọc, gộp, form, OCR | `pdf` |
| `.xlsx` / CSV | `xlsx` |
| `.pptx` tạo/sửa bằng python-pptx | `powerpoint` |
| Biên bản họp → việc | `meeting-action-items` |
| Tài liệu → việc | `document-to-action-items` |
| Thuyết trình Javis OS | `thuyet-trinh-javis-os` |

## Kết hợp (tối đa 2 skill phụ)

- Đọc PDF scan → `pdf` (OCR) rồi skill phân tích đúng lĩnh vực (`tai-chinh`, `phap-che`).
- Excel số liệu → `xlsx` rồi `tai-chinh` nếu cần nhận xét sổ sách.
- User muốn deck đẹp để chiếu → `slide-wright` thay vì chỉ `powerpoint`.
- Hợp đồng trong Word → `docx` để đọc, rồi `phap-che` / `soan-va-tham-dinh-hop-dong`.

## Quy trình

1. Xác định loại file và việc: tạo mới, đọc, sửa, hay chuyển đổi.
2. Nạp skill đúng định dạng. Không dùng `docx` cho PDF.
3. Giữ file gốc; bản sửa lưu bản mới khi user chưa bảo ghi đè.
4. Trả đường dẫn file trong vault.

## Bẫy

- Đoán nội dung file mà không mở file.
- Xuất PPTX khi user muốn trình chiếu HTML đẹp.
- OCR thiếu trang rồi kết luận cả văn bản.

## Kiểm chứng

- Đúng định dạng file.
- Có đường dẫn mở được.
- Việc từ họp/tài liệu là danh sách hành động, không chỉ đoạn tóm tắt.
