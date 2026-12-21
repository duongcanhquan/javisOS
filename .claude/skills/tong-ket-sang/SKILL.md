---
name: tong-ket-sang
description: "Tổng kết sáng: mail, lịch, POS, Zalo, Pancake, Omicall nếu đã kết nối. Thiếu nguồn thì nói thiếu."
description_en: "Morning brief: mail, calendar, plus POS, Zalo, Pancake, Omicall when connected. Missing sources are named."
group: Năng suất
---

# Tổng kết sáng

## Khi nào dùng

- Nhắc hẹn 8h sáng hàng ngày (label `Tổng kết sáng 8h`).
- User hỏi "tóm tắt sáng nay", "email hôm qua + lịch hôm nay", "brief buổi sáng".

Báo cáo nhắc hệ thống mặc định (`chat_id=zalo`) chỉ gửi **Zalo**. Dùng `chat_id=all` nếu muốn cả Telegram.

## Chuẩn bị

1. Gọi `javis_connections`. Kiểm tra **Gmail** (hoặc Google Workspace) và **Google Calendar** (hoặc Lịch trong Workspace). Có thêm POS, Pancake hội thoại, Zalo, Omicall, Botcake thì đọc luôn. Thiếu thì nói thẳng thiếu gì, không bịa.
2. Lấy ngày theo giờ Việt Nam (UTC+7): **hôm qua**, **hôm nay**, **ngày mai**.
3. Chỉ **đọc**. Không gửi mail, không sửa/xoá sự kiện, không tạo đơn, không gửi tin Zalo/Pancake/Omicall.

## Cách chạy

1. **Email hôm qua:** tìm thư công việc nhận/gửi trong ngày hôm qua (ưu tiên hộp thư công việc nếu user có nhiều tài khoản). Gom theo chủ đề / người gửi.
2. **Việc:** từ email + lịch + Tasks/Kanban nếu có - tách **cần làm** và **đã xử lý** (đã trả lời, đã xong, đã huỷ).
3. **Lịch hôm nay:** sự kiện trong ngày, giờ bắt đầu-kết thúc, địa điểm/link nếu có.
4. **Lịch ngày mai (remind trước):** sự kiện quan trọng cần chuẩn bị từ hôm nay.
5. **Vận hành nếu đã kết nối:** làm theo skill `doc-trang-thai` cho POS (doanh thu/đơn hôm qua), Pancake/Zalo (hội thoại chờ), Omicall (cuộc gọi nhỡ, ticket mở).

Thiếu nguồn nào thì ghi rõ "(chưa đấu …)" ở đúng mục đó, vẫn trả các mục còn lại.

## Định dạng đầu ra

Viết như tin nhắn ngắn (Telegram/Zalo), tiếng Việt, không bảng, không gạch ngang dài (em dash).

```markdown
### Tổng kết sáng · <ngày hôm nay, dd/mm>

**Email hôm qua**
- ... (3-8 ý; không có thì "Không có thư đáng chú ý")

**Việc cần làm**
- ...

**Đã xử lý**
- ... (không có thì bỏ mục)

**Lịch hôm nay**
- HH:MM - tên sự kiện

**Nhắc trước · ngày mai**
- HH:MM - tên sự kiện (hoặc "Ngày mai trống lịch")

**Bán hàng / hội thoại / tổng đài** (chỉ khi đã kết nối)
- POS: doanh thu và số đơn hôm qua
- Pancake / Zalo: hội thoại chưa trả lời
- Omicall: cuộc gọi nhỡ, ticket mở

**Gợi ý 1-3 việc ưu tiên hôm nay**
- ...
```

## Bẫy

- Không bịa thư hay cuộc họp. Không thấy tool / lỗi quyền → nói thật.
- Không gửi mail hay đổi lịch dù có quyền full.
- Tránh tường chữ: mỗi mục vài gạch đầu dòng, in đậm số giờ và hạn chót.
