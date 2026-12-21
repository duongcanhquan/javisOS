---
name: Tài chính (điều phối)
description: "Điều phối tài chính: hóa đơn, sổ kép, báo cáo, kế hoạch kỳ, tài chính MKT. Không bịa số."
description_en: "Finance hub: invoices, double-entry books, statements, period plans, marketing finance. No invented figures."
group: Tài chính
---

# Tài chính - điều phối

## Khi nào dùng

User nói hóa đơn, kế toán, sổ sách, báo cáo tài chính, dòng tiền, công nợ, P&L,
ngân sách marketing, hoặc chứng khoán. Dùng skill này trước khi chọn skill chuyên môn.

## Menu chọn (1 skill chính)

| User cần | Skill chính | Không làm |
|---|---|---|
| Đọc / trích hóa đơn, chứng từ | `doc-hoa-don` | Tự ghi sổ khi chưa có số |
| Định khoản, P&L, CĐKT, LCTT, tuổi nợ | `so-ke-toan-kep` | Bịa số dư |
| Đọc hiểu BCTC đã có | `doc-bao-cao-tai-chinh` | Lập BCTC từ trí nhớ |
| Kế hoạch đóng sổ, tiền, thuế 30-90 ngày | `ke-hoach-ke-toan` | Kế hoạch KD/MKT |
| Hiệu quả chi marketing, CAC, ROAS nội bộ | `phan-tich-tai-chinh-mkt` | Số ads giả |
| Cổ phiếu / thị trường | `tro-ly-thi-truong-chung-khoan` | Tư vấn mua bán chắc thắng |
| Giá bán / gói giá | `dat-gia-ban` hoặc `chien-luoc-gia` | Lẫn với sổ kế toán |

Workflow đủ bộ sổ: `ke-toan-chuan` khi user muốn chạy cả chuỗi, không chỉ một câu hỏi.

## Kết hợp (tối đa 2 skill phụ)

- Hóa đơn → đọc xong mới đề xuất định khoản `so-ke-toan-kep`.
- BCTC → đọc `doc-bao-cao-tai-chinh`; cần kế hoạch kỳ thì thêm `ke-hoach-ke-toan`.
- Ads: lấy số MCP nếu đã kết nối, rồi `phan-tich-tai-chinh-mkt`.
- Đề án có phần tài chính: `nghien-cuu` lo thị trường; skill này chỉ phần số nội bộ.

## Quy trình

1. Hỏi hoặc tìm nguồn số: file, sổ, MCP. Không có số thì nói thiếu, không ước.
2. Chọn 1 skill chính theo bảng.
3. Làm theo skill đó. Giữ đơn vị tiền, kỳ, nguồn.
4. Kết luận ngắn: số chính, lệch so với kỳ trước nếu có, chỗ chưa đủ chứng từ.

## Bẫy

- Bịa doanh thu, thuế, số dư.
- Dùng skill chứng khoán cho câu hỏi kế toán nội bộ.
- Ghi đè sổ khi user chỉ nhờ đọc.

## Kiểm chứng

- Mọi số có nguồn file/MCP hoặc ghi "(chưa có chứng từ)".
- Đúng skill với loại việc (đọc hóa đơn khác lập kế hoạch kỳ).
