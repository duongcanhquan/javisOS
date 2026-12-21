---
name: Thiết kế (điều phối)
description: "Điều phối thiết kế: landing, UI app, sơ đồ, slide, infographic. Chọn 1 skill chính."
description_en: "Design hub: landing, app UI, diagrams, slides, infographic. Pick one primary skill."
group: "Thiết kế & Web"
---

# Thiết kế - điều phối

## Khi nào dùng

User nói thiết kế, làm file thiết kế, landing, giao diện, mockup, sơ đồ, infographic,
deck trình chiếu, hoặc "làm giúp trang/file đẹp". Dùng skill này TRƯỚC khi nhảy vào
một skill thiết kế cụ thể.

## Menu chọn (1 skill chính)

| User cần | Skill chính | Không dùng khi |
|---|---|---|
| Trang giới thiệu / sales / waitlist HTML | `landing-page` | UI trong app |
| UI sản phẩm trong app, layout distinctive | `frontend-design` | Landing bán hàng |
| Polish spacing / hierarchy trang có sẵn | `baseline-ui` hoặc `improve-ui` | Làm mới từ brief trống |
| Sơ đồ kiến trúc, flowchart, journey, chart editorial | `diagram-design` | Trang UI |
| Slide / pitch / trình chiếu HTML đẹp | `slide-wright` | Chỉ cần file PPTX thô → `van-phong` + `powerpoint` |
| Prototype / deck / Xiaohongshu / App Store / motion HTML | `huashu-design` | Cần ship app production |
| Infographic một trang | `baoyu-infographic` | Sơ đồ kỹ thuật → `diagram-design` |
| Ghi DESIGN.md từ repo/site | `create-design-md` | Chưa có sản phẩm để đọc |
| HTML sang Webcake `.pke` | `html-to-webcake` | Chưa có HTML |
| Tư vấn nhanh 2-3 phương án, chưa xuất file | `tu-van-thiet-ke-nhanh` | User đã bảo làm file |

UI a11y / meta / motion: nạp `ui-skills-root` rồi chọn `fixing-accessibility` /
`fixing-metadata` / `fixing-motion-performance`.

## Kết hợp (tối đa 2 skill phụ)

- Landing xong cần SEO → thêm `kiem-tra-seo`.
- Pitch cần nội dung chiến lược → `proposal-chien-luoc` rồi `slide-wright`.
- Landing cần `.pke` → `html-to-webcake` sau khi HTML đã chốt.
- Video từ thiết kế → chuyển `lam-video`, không nhét pipeline video vào skill này.

Không nạp cùng lúc `frontend-design` + `landing-page` + `huashu-design`.

## Quy trình

1. Chốt sản phẩm: landing / UI / sơ đồ / slide / infographic / tư vấn.
2. Mơ hồ thì hỏi 1 câu (JAVIS_ASK nếu lựa chọn kín).
3. Nạp skill chính, làm theo skill đó (cổng catalog / 3 hướng nếu skill yêu cầu).
4. Thêm skill phụ chỉ khi bảng kết hợp khớp.
5. Soát đầu ra với brief: đúng loại file, đúng khổ, có đường dẫn.

## Bẫy

- Đoán landing thành UI app hoặc ngược lại.
- Vẽ SVG tạm khi user cần sơ đồ editorial.
- Hứa Figma/PSD khi không có tool thiết kế file nguồn.
- Bỏ cổng chọn layout của `landing-page` hoặc 3 hướng của `huashu-design`.

## Kiểm chứng

- Đã chọn đúng 1 skill chính theo bảng.
- File nằm đúng thư mục skill đó (`exports/landing/`, `exports/slides/`, …).
- Brief còn thiếu mục bắt buộc thì đã hỏi, chưa xuất bản dở.
