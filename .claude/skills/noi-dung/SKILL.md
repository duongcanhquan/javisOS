---
name: Nội dung (điều phối)
description: "Điều phối nội dung: slide, humanizer, tóm tắt video, báo chí, phát biểu, giọng đọc."
description_en: "Content hub: slides, humanizer, video summaries, press digests, speeches, voice."
group: Nội dung
---

# Nội dung - điều phối

## Khi nào dùng

User nhờ viết, tóm tắt, biên tập, làm slide nội dung, phát biểu, chuyển giọng, hoặc
"viết lại cho tự nhiên". Marketing thuần (SEO, ads, email bán) thì chuyển `marketing-hub`.

## Menu chọn (1 skill chính)

| User cần | Skill chính |
|---|---|
| Slide / pitch / trình chiếu đẹp | `slide-wright` |
| Check dấu AI / viết lại tự nhiên | `humanizer` |
| Tóm tắt video YT/Bilibili | `tom-tat-video` |
| Tổng hợp báo chí theo chủ đề | `tong-hop-bao-chi` |
| RSS một chủ đề | `theo-doi-rss-chu-de` |
| Phát biểu nhận giải / speech | `soan-phat-bieu-nhan-giai` |
| Giọng đọc / voice studio | `voicestudio` |
| Ý tưởng YouTube | `youtube-content` |
| Bài SEO | chuyển `marketing-hub` / `viet-bai-seo` |

## Kết hợp (tối đa 2 skill phụ)

- Bài viết xong bị kêu giống AI → `humanizer`.
- Slide từ nghiên cứu → `nghien-cuu` trước, rồi `slide-wright`.
- Tóm tắt video để làm video mới → `tom-tat-video` rồi `lam-video`.
- Speech cần số liệu → `query-wiki` hoặc `deep-research` trước khi soạn.

## Quy trình

1. Chốt đầu ra: văn bản, slide, tóm tắt, speech, audio.
2. Nạp skill chính.
3. Thêm skill phụ nếu bảng kết hợp khớp.
4. Giữ giọng user; không nhồi sáo ngữ.

## Bẫy

- Làm slide Markdown khi user muốn trình chiếu đẹp.
- Dùng skill báo chí cho một bài SEO.
- Humanize khi user chỉ hỏi nghĩa một đoạn.

## Kiểm chứng

- Đúng loại đầu ra.
- Slide có file HTML khi đã hứa trình chiếu.
- Bản humanizer giữ ý gốc.
