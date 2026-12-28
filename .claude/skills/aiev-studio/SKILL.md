---
name: "AIEV Studio"
description: "AIEVv2: studio edit video AI tự host (Whisper + HyperFrames + Remotion), phụ đề karaoke tiếng Việt, auto cut, dịch/lồng tiếng. Cài và điều phối."
description_en: "AIEVv2 self-hosted AI video studio (Whisper + HyperFrames + Remotion): Vietnamese karaoke captions, auto cut, dubbing. Install and route."
group: "Video & Motion"
license: MIT
metadata:
  version: "1.0"
  upstream: "https://github.com/notivn/AIEVv2"
---

# AIEV Studio (AIEVv2)

## Dùng để làm gì

[notivn/AIEVv2](https://github.com/notivn/AIEVv2) (MIT) là một **web app tự host** biến video quay thô thành video
motion: faster-whisper bóc lời có timestamp từng từ, Claude lên kế hoạch dựng, HyperFrames dựng scene chữ động
(HTML + GSAP), Remotion lắp timeline và xuất MP4. Có phụ đề karaoke tiếng Việt, auto cut video dài thành nhiều
short, text to video, dịch và lồng tiếng, trình sửa timeline, xuất XML sang Premiere / DaVinci.

Đây là app riêng (Next.js cổng 6868 + Express cổng 6869), **không** phải thư viện. Javis không vendor mã app vào
image hay vault: clone vào `$JAVIS_STATE_DIR/vendor/AIEVv2` rồi chạy trên máy có màn hình / máy trạm.

## Khi nào dùng

- "AIEV", "AIEVv2", "studio edit video AI", "biến video quay thành video motion có giao diện"
- Người dùng muốn **dashboard** để duyệt draft, sửa timeline bằng tay, render queue

**Không dùng** khi chỉ cần một lệnh cắt/phụ đề/9:16 → `ffmpeg-skill`; sửa talking-head có cut list → `video-editing-skill`;
đắp motion bằng code trong chat → `hyperframes`. Điều phối chung → `lam-video` trước.

## Chuẩn bị

1. Engine có **Bash** (Claude Code / Codex / Grok Build / Antigravity).
2. Chạy `bash scripts/ensure-aiev.sh` từ thư mục skill này: clone/cập nhật và báo thiếu `node` / `ffmpeg` / Chrome.
3. Yêu cầu upstream: Node 22+ (khuyên 24 LTS), FFmpeg, Google Chrome, Claude Code đã đăng nhập **hoặc**
   `ANTHROPIC_API_KEY`; tùy chọn `GEMINI_API_KEY` (ảnh, TTS, dịch), Python 3.11-3.14 + faster-whisper.
4. Thiếu khóa nào thì nói thẳng cái gì thiếu và tính năng nào sẽ tắt. Không tự điền khóa của người khác.

## Cách chạy

```bash
cd "$AIEV_HOME"            # in ra từ ensure-aiev.sh
./start/start.sh           # Linux; macOS: start/start.command; Windows: start\start.bat
# mở http://localhost:6868 ; dừng: ./start/stop.sh
```

Script upstream tự kiểm tra môi trường, `npm install` lần đầu, build, tạo `.env`, chạy server + web.

## Lưu ý trên VPS Javis

- App mở cổng 6868/6869 trên máy chạy nó. **Không** tự mở cổng ra Internet hay sửa proxy/Traefik của Javis;
  muốn truy cập từ xa thì người dùng tự quyết (tunnel của upstream hoặc proxy riêng).
- Render HyperFrames/Remotion ăn nhiều CPU/RAM; container tenant 1 GB không đủ. Chạy trên máy trạm hoặc VPS riêng.
- File MP4 nằm ở `outputs/` của AIEV. Muốn đưa vào brain thì copy sang `exports/video/<slug>/` rồi nhúng link.

## Pitfalls

- Python 3.15 quá mới cho faster-whisper; macOS dùng `brew install python@3.13`.
- Không có `--gl angle` Remotion dựng hình bằng phần mềm, rất chậm.
