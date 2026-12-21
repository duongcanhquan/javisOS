---
name: Năng suất (điều phối)
description: "Điều phối năng suất: tổng kết sáng/ngày, review tuần, note, duyệt web việc lặp."
description_en: "Productivity hub: morning/daily briefs, weekly review, notes, browser chores."
group: Năng suất
---

# Năng suất - điều phối

## Khi nào dùng

User hỏi tổng kết sáng, việc hôm nay, tình hình shop, tổng kết chat trong ngày,
review tuần, lưu note, hoặc nhờ làm việc lặp trên trình duyệt. Việc chuyên môn
(video, pháp chế, tài chính) thì chuyển cửa vào nhóm đó.

## Menu chọn (1 skill chính)

| User cần | Skill chính |
|---|---|
| Brief buổi sáng: mail, việc, lịch | `tong-ket-sang` |
| Tình hình shop, POS, Zalo, Pancake, Omicall | `doc-trang-thai` |
| Tổng kết chat / việc trong ngày | `tong-ket-chat-ngay` |
| Review tuần, kế hoạch tuần tới | `weekly-review-planning` |
| Lưu note nguyên văn | `notes` |
| Việc trên web cần trình duyệt | `agent-browser` |
| Báo cáo GitHub trending | `bao-cao-github-trending` |
| Họp Teams → việc | `teams-meeting-pipeline` |

## Kết hợp (tối đa 2 skill phụ)

- Tổng kết sáng thiếu lịch/mail → nói kết nối nào chưa đấu, không bịa.
- Tổng kết sáng hoặc hỏi tình hình shop → nạp `doc-trang-thai` nếu đã có POS/Zalo/Pancake/Omicall.
- Review tuần cần số KD → gọi MCP đã kết nối, rồi mới viết nhận xét.
- Note đáng đưa wiki → `notes` rồi `ingest-source` nếu skill notes yêu cầu.
- Việc lặp mỗi sáng → đề xuất nhắc hẹn; chỉ tạo khi user đồng ý và đủ điều kiện kênh báo.

## Quy trình

1. Chốt kỳ: hôm nay, hôm qua, tuần này.
2. Lấy dữ liệu thật (Gmail, Calendar, hội thoại, MCP). Thiếu thì nói thiếu.
3. Nạp skill chính.
4. Kết quả ngắn: việc, hạn, chỗ kẹt.

## Bẫy

- Bịa lịch hoặc email.
- Tạo loop/nhắc hẹn khi user chỉ hỏi một lần.
- Dùng tổng kết sáng cho câu hỏi nghiên cứu đề án.

## Kiểm chứng

- Đúng kỳ thời gian.
- Số liệu và lịch lấy từ nguồn đã kết nối hoặc ghi rõ thiếu nguồn.
