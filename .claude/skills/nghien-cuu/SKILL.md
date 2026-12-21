---
name: Nghiên cứu (điều phối)
description: "Điều phối nghiên cứu đề án: deep-research, thị trường, arXiv, xuất gói. Chọn đúng độ sâu."
description_en: "Research hub: deep-research, market study, arXiv, export pack. Pick the right depth."
group: Nghiên cứu
---

# Nghiên cứu - điều phối

## Khi nào dùng

User nói nghiên cứu, đề án, research, khảo sát chủ đề, tìm hiểu thị trường, tổng hợp
nguồn, hoặc cần báo cáo có dẫn chứng trước khi viết proposal / kế hoạch / video.

## Menu chọn (1 skill chính)

| User cần | Skill chính | Việc kèm |
|---|---|---|
| Đào một chủ đề trên web, báo cáo có nguồn | `deep-research` | Tavily / WebSearch |
| Thị trường, JTBD, TAM/SAM/SOM, đối thủ, đề án KD | `nghien-cuu-thi-truong` | Nạp thêm `deep-research` |
| Paper học thuật | `arxiv` | `grounded-citations` nếu cần trích chuẩn |
| Theo dõi tin đối thủ | `competitor-news-monitor` | Không thay nghiên cứu một lần |
| Voice cộng đồng / MXH | `lang-nghe-mxh` | Sau `agent-reach` nếu dùng CLI |
| Tóm tắt video YouTube/Bilibili | `tom-tat-video` | Không thay vòng web |
| Tử vi / lá số | `tu-vi-ziwei` | Không dùng cho đề án KD |
| Đã có research 01-09, cần PDF/PPTX | `xuat-goi-nghien-cuu` | `slide-wright` nếu cần chiếu |
| Hỏi lại tri thức đã có trong wiki | `query-wiki` | Đừng nghiên cứu lại từ đầu |

## Kết hợp (tối đa 2 skill phụ)

- Đề án kinh doanh: `nghien-cuu-thi-truong` + `deep-research`; thêm `phap-che` nếu brief đụng luật.
- Video: `deep-research` rồi trả về `lam-video`, không tự render ở skill này.
- Proposal: nghiên cứu xong mới `proposal-chien-luoc`.
- Cần số nội bộ: gọi MCP POS/Ads nếu đã kết nối; không bịa.

Việc dài nhiều vai (nghiên cứu → khảo sát → proposal → xuất gói) → workflow
`nghien-cuu-thi-truong-chuyen-sau`, không nhồi hết vào một lượt chat nếu user muốn gói giao nộp.

## Quy trình

1. Đọc MEMORY + wiki liên quan (`query-wiki`) trước khi ra web.
2. Chốt độ sâu: trả lời nhanh / deep-research / đề án thị trường / gói giao nộp.
3. Mơ hồ thì hỏi 1 câu.
4. Nạp skill chính, làm theo skill đó.
5. Mọi số liệu có nguồn. Thiếu nguồn thì ghi chưa đo.
6. Hỏi user có xuất gói / slide không; không tự chạy workflow dài khi chat chỉ hỏi một ý.

## Bẫy

- Nhảy `nghien-cuu-thi-truong` khi user chỉ hỏi một fact.
- Bịa TAM hoặc quote MXH.
- Bỏ wiki nội bộ rồi ra web tìm lại thứ đã có.
- Xuất PDF khi findings chưa có.

## Kiểm chứng

- Đúng độ sâu so với câu hỏi.
- Có nguồn hoặc ghi rõ thiếu nguồn.
- Đề án KD có insight dùng được cho bước sau, không chỉ danh sách link.
