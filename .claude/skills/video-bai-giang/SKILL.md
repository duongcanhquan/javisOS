---
name: "Video bài giảng 16:9"
description: "Dựng video bài giảng 16:9 từ lecture.json bằng Remotion: slide động, giọng đọc Edge/F5/OpenVoice, thời lượng khớp audio, xuất MP4."
description_en: "Build 16:9 lecture videos from lecture.json with Remotion: animated slides, Edge/F5/OpenVoice narration, audio-synced timing, MP4."
group: "Video & Motion"
license: MIT
metadata:
  version: "1.0"
  upstream: "https://github.com/remotion-dev/remotion"
---

# Video bài giảng 16:9

## Khi nào dùng

- "Làm video bài giảng", "biến slide/giáo án thành video có giọng đọc", "video cho LMS 1920x1080".
- Đã có nội dung bài (đề cương, giáo án, deck) và cần video ngang có giọng thuyết minh, mỗi slide một ý.
- Deck Slidev: chạy skill `slidev` trước để ra `lecture.json`, rồi quay lại đây từ bước 3.

Không dùng cho short dọc 9:16 (`remotion-topic-explainer`), video quay thô cần cắt (`ffmpeg-skill`).

## Giấy phép (nói rõ với người dùng)

- **Remotion** miễn phí cho cá nhân, công ty tối đa 3 người, tổ chức phi lợi nhuận. Công ty có lợi nhuận lớn hơn
  phải mua Company License (remotion.dev/license).
- Giọng **F5-TTS-Vietnamese** chỉ phi thương mại (CC-BY-NC-SA 4.0). Xem skill `nhan-ban-giong-viet`.

## Cấu trúc một bài

```
exports/video/<slug>/
  nguon/                 dữ liệu (nhẹ, giữ lâu)
    lecture.json
    audio/               voice.py ghi vào
    images/              ảnh minh hoạ
  <slug>.mp4             thành phẩm (tự xoá sau 7 ngày nếu nặng: đẩy Drive bằng skill video-lon)
  stills/                ảnh soát bố cục
```

`lecture.json` (đủ trường ở `references/lecture-json.md`):

```json
{
  "title": "Nhập môn AI", "course": "AI cơ bản - Bài 1", "presenter": "Giảng viên ...",
  "theme": {"bg": "#0f172a", "fg": "#f8fafc", "muted": "#94a3b8", "accent": "#38bdf8"},
  "voice": {"engine": "edge", "voice": "vi-VN-HoaiMyNeural"},
  "slides": [
    {"id": "s01", "layout": "title", "title": "...", "subtitle": "...", "narration": "lời đọc"},
    {"id": "s02", "layout": "bullets", "title": "...", "bullets": ["...", "..."], "narration": "..."}
  ]
}
```

Layout: `title`, `section`, `bullets` (tối đa 6 ý, mỗi ý tối đa 2 dòng), `image` (ảnh + chú thích), `quote`,
`fullimage` (ảnh tràn khung, dùng cho slide Slidev/PowerPoint đã xuất PNG).

## Quy trình

Scripts ở `scripts/` của skill này. Lần đầu `render.sh` tự cài khung Remotion dùng chung vào
`$JAVIS_STATE_DIR/vendor/bai-giang-remotion` (vài phút, ~300MB, một lần cho mọi bài).

1. **Soạn `nguon/lecture.json`** từ nội dung người dùng: mỗi slide MỘT ý, `narration` viết như lời nói
   (câu ngắn, số viết bằng chữ, không ký hiệu). Gửi dàn slide + lời đọc cho người dùng duyệt trước khi đọc giọng.
2. **Đọc giọng**: `python3 scripts/voice.py exports/video/<slug>`
   - mặc định Edge-TTS (`vi-VN-HoaiMyNeural` nữ, `vi-VN-NamMinhNeural` nam), không cần cài gì.
   - giọng giảng viên: `--engine f5 --ref giong-mau.wav --ref-text "đúng lời trong file mẫu"` hoặc
     `--engine openvoice --ref giong-mau.wav`. Cần skill `nhan-ban-giong-viet` đã cài, và **đồng ý** của giảng viên.
   - sửa lời một slide rồi chạy lại: chỉ slide đó được đọc lại.
3. **Soát bố cục**: `bash scripts/render.sh still exports/video/<slug> <giây>` cho vài slide, NHÌN ảnh,
   sửa chữ tràn / ảnh xấu trước khi dựng thật.
4. **Duyệt nhịp**: `bash scripts/render.sh draft exports/video/<slug>` (960x540, nhanh), gửi link xem thử.
5. **Xuất**: `bash scripts/render.sh mp4 exports/video/<slug>` ra `exports/video/<slug>/<slug>.mp4`.
6. Trả lời: link `[video](exports/video/<slug>/<slug>.mp4)`, thời lượng, số slide, giọng đã dùng. Video
   trên ~20MB: nhắc sẽ tự xoá sau 7 ngày, đề nghị đẩy Drive bằng skill `video-lon`.

Xem trước và chỉnh trực tiếp trên trình duyệt (máy có màn hình): `bash scripts/render.sh studio <thư mục>`.

## Cách khung chạy

- Thời lượng mỗi slide đo từ CHÍNH file audio lúc render (mediabunny, `calculateMetadata`) + 0.7 giây nghỉ;
  slide không lời đọc dài 5 giây (hoặc `durationSec`).
- Các ý trong `bullets` hiện lần lượt trong 60% đầu thời lượng đọc của slide.
- Chữ có vùng an toàn 128px hai bên, cắt dòng thừa bằng line-clamp nên không tràn khung.
- Phông Be Vietnam Pro (Google Fonts), đủ dấu tiếng Việt.

## Pitfalls

- VPS tenant 1GB: render 1080p cần ~1.5-2GB RAM và Chrome headless; bài dài nên render trên máy mạnh hoặc
  render `draft` trên VPS. Dựng 30 giây video mất ~15 giây trên Mac M-series.
- Edge-TTS là dịch vụ không chính thức: bản dưới 7.4.3 bị Microsoft chặn (403) từ cuối 12/2026; script tự thử
  lại khi bị cắt kết nối, vẫn lỗi thì đợi vài phút.
- Thư mục `nguon/` là public dir của Remotion và bị chép vào bản dựng mỗi lần render: KHÔNG để video nặng trong đó.
- Ảnh trong `images/` nên ≤ 2000px; ảnh 8K làm render chậm hẳn.
