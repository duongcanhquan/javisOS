---
name: Đọc trạng thái thật
description: "Đọc trạng thái thật từ POS, Pancake, Zalo, Omicall đã kết nối. Thiếu nguồn thì nói thiếu, không bịa số."
description_en: "Read live status from connected POS, Pancake, Zalo, Omicall. Report missing sources; never invent numbers."
group: Năng suất
---

# Đọc trạng thái thật

## Khi nào dùng

User hỏi tình hình shop, doanh thu hôm nay, đơn mới, tồn kho, tin chưa trả lời,
hội thoại Pancake, cuộc gọi nhỡ, ticket Omicall, hoặc "có gì đang kẹt".
Không dùng cho nghiên cứu thị trường hay viết SOP.

## Chuẩn bị

1. Gọi `javis_connections`. Chỉ đọc nguồn đang sống.
2. Lấy kỳ theo giờ Việt Nam (UTC+7): mặc định **hôm nay**, so với **hôm qua** nếu user không nói kỳ khác.
3. Chỉ đọc. Không gửi tin, không tạo đơn, không gọi ra, không sửa ticket.

## Cách chạy

Với mỗi nguồn đã kết nối, gọi tool đọc. Nguồn chưa đấu thì ghi "(chưa kết nối …)" và bỏ qua, không bịa.

**POS / bán hàng**
- `pancake-pos`: `pos_shop` action list, `pos_statistics` cho doanh thu/đơn, `pos_order` action list đơn mới.
- KiotViet, Sapo, Haravan, Nhanh, TTS Dropship: nếu có trong kết nối thì `javis_search_tools` rồi gọi tool đọc đơn/doanh thu của đúng nguồn đó.

**Hội thoại**
- `pancake-chat` (cài từ VMOS Store nếu chưa có thẻ): `pancake_conversations_list`, `pancake_stats_page`, `pancake_messages_get` khi cần xem 1 hội thoại.
- Zalo Agent MCP: `zalo_list_threads`, `zalo_get_messages` / `zalo_get_history`.
- Botcake: đọc khách/tag nếu đã kết nối.

**Tổng đài Omicall**
- `search_calls` cuộc gọi trong kỳ, nhấn cuộc nhỡ.
- `search_tickets` / `ticket_statistics` ticket mở.
- `search_conversations` hội thoại đa kênh chưa xử lý.
- `count_unread_notifications` nếu cần số thông báo.

Nhiều shop hoặc nhiều page: hỏi tên nếu user chưa nói; không nói thì dùng tài khoản mặc định.

## Định dạng đầu ra

Viết ngắn, số thật, so kỳ trước khi có đủ hai kỳ.

```markdown
### Trạng thái · <ngày dd/mm>

**Bán hàng**
- Doanh thu / số đơn (nguồn)

**Hội thoại chờ**
- Pancake / Zalo / Botcake: số hội thoại chưa trả lời + 2-3 ý đáng chú ý

**Tổng đài**
- Cuộc gọi nhỡ, ticket mở (Omicall)

**Nguồn chưa đấu**
- ...
```

## Bẫy

- Không bịa doanh thu, tin nhắn hay cuộc gọi.
- Không gửi tin Zalo/Pancake/Omicall dù kết nối đang Toàn quyền.
- Không tạo đơn POS.
- Tool lỗi hoặc hết phiên: nói đúng lỗi, không lấy số cũ trong trí nhớ.

## Kiểm chứng

- Mỗi số có tên nguồn.
- Nguồn thiếu được nêu, không im lặng bỏ qua.
- Không có hành động ghi.
