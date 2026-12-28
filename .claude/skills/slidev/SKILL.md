---
name: "Slidev"
description: "Soạn slide bằng Markdown với Slidev: xuất PDF, PPTX, PNG, web; biến deck có ghi chú thành video bài giảng MP4 có giọng đọc."
description_en: "Author Markdown slides with Slidev: export PDF, PPTX, PNG, web; turn a deck with speaker notes into a narrated MP4 lecture."
group: "Video & Motion"
license: MIT
metadata:
  version: "1.0"
  upstream: "https://github.com/slidevjs/slidev"
---

# Slidev

## Khi nào dùng

- Người dùng nói "Slidev", hoặc muốn soạn slide nhanh bằng Markdown có hiệu ứng, code highlight, công thức.
- Có sẵn `slides.md` (Slidev) cần xuất PDF/PPTX cho LMS, hoặc biến thành **video bài giảng có giọng đọc**.

Deck HTML tự thiết kế theme: `slide-wright`. Deck sư phạm kèm speaker notes dài (MD): `bai-giang-slide`.
Video bài giảng dựng từ nội dung (không cần deck): `video-bai-giang`.

## Cài

`scripts/ensure-slidev.sh` cài Slidev 53.5.2 + theme default/seriph + Chromium vào
`$JAVIS_STATE_DIR/vendor/slidev` một lần (~1 phút). Các script khác tự gọi nó.

## Soạn deck

`exports/slides/<slug>/slides.md`. Quy ước tối thiểu:

```md
---
theme: seriph
title: Kế toán cơ bản
---

# Kế toán cơ bản

Bài 2: Bảng cân đối kế toán

<!--
Lời đọc của slide này. Ghi chú cuối slide = lời giảng viên nói.
-->

---

# Phương trình kế toán

- **Tài sản** = Nợ phải trả + Vốn chủ sở hữu

<!--
Mọi bảng cân đối đều dựa trên một phương trình...
-->
```

- Slide cách nhau bằng `---`; frontmatter riêng slide (`layout: center`, `hide: true`) đặt ngay sau `---`.
- Chi tiết cú pháp, layout, animation: https://sli.dev/guide/syntax (đọc khi cần, đừng đoán).

## Xuất tài liệu

Từ thư mục `$JAVIS_STATE_DIR/vendor/slidev` (chép deck vào `work/<slug>/` trước để Slidev thấy theme đã cài):

```bash
npx slidev export work/<slug>/slides.md --output <đích>.pdf
npx slidev export work/<slug>/slides.md --format pptx-editable --output <đích>.pptx   # PPTX sửa được
npx slidev build  work/<slug>/slides.md --out <đích-web>                              # web tĩnh cho LMS
```

## Deck thành video bài giảng

```bash
bash scripts/slidev-to-lecture.sh exports/slides/<slug>/slides.md exports/video/<slug>
python3 ../video-bai-giang/scripts/voice.py exports/video/<slug>          # thêm --engine f5 ... nếu giọng giảng viên
bash ../video-bai-giang/scripts/render.sh mp4 exports/video/<slug>
```

- Mỗi slide xuất PNG đúng 1920px ngang, ghi chú thành `narration`, slide `hide: true` bị bỏ.
- Slide không ghi chú: im lặng 5 giây.
- Sửa deck rồi chạy lại cả ba lệnh: slide có lời không đổi giữ nguyên audio cũ.
- PNG là trạng thái CUỐI của slide (mọi click đã mở); animation từng bước của Slidev không vào video.

## Pitfalls

- Slidev không tự xuất MP4. Tính năng quay (`@slidev/addon-recording`) là quay tay qua trình duyệt, không dùng.
- Theme ngoài default/seriph: cài thêm vào `$JAVIS_STATE_DIR/vendor/slidev` (`npm i @slidev/theme-<tên>`).
- Deck dùng ảnh tương đối: để ảnh cùng thư mục với `slides.md` (script chép cả thư mục, bỏ `node_modules` và video).
