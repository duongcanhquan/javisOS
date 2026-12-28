# Catalog pipeline làm video

Chọn **một** pipeline chính. Có thể kết hợp phụ (vd motion-anything nhúng vào html-video).

| ID | Tên | Repo / skill | Hợp khi | Cần có |
|---|---|---|---|---|
| `paperdesign` | Vox paper-collage | skill `paperdesign` ([vox-director](https://github.com/Alisa0808/vox-director)) | Explainer, scrapbook, quảng cáo collage, talking-head A-roll, ảnh sản phẩm C-roll | `ATLASCLOUD_API_KEY`, ffmpeg, Pillow |
| `pixcelvideo` | Short video đầy đủ | skill `pixcelvideo` + `javis_render_script_video` (ảnh ChatGPT + TTS); Pixelle tuỳ chọn | Topic/script → ảnh AI + VO → mp4 | ChatGPT OAuth (ảnh) + ffmpeg + Edge-TTS; RunningHub chỉ nếu dùng Pixelle image_* |
| `postcard-video` | Postcard cinematic | skill `postcard-video` ([video-shotcraft](https://github.com/Vincentwei1021/video-shotcraft)) | Promo/launch/demo UI ngắn 15-45s, recipe shot + SFX/BGM Remotion | CLI+Bash, Node 20+, ffmpeg; clone upstream qua `scripts/ensure-shotcraft.sh`; URL/screenshot sản phẩm |
| `remotion` | Remotion (React) | skill `remotion-best-practices` ([remotion-dev/skills](https://github.com/remotion-dev/skills)) | Motion UI, data viz, caption frame-perfect, video tham số hoá | Node, Remotion project, (render) ffmpeg |
| `remotion-topic-explainer` | Topic explainer 9:16 | skill `remotion-topic-explainer` ([remotion-cuongit-template](https://github.com/Cuongyd196/remotion-cuongit-template)) | Short 50-60s dọc giải thích công nghệ/khái niệm + TTS | Node, clone vendor qua ensure-template, ffmpeg |
| `lemo-opuscar` | Code film styles | skill `lemo-opuscar` ([lemo-opuscar](https://github.com/lemomo-ai/lemo-opuscar), MIT) | Phim ngắn vẽ bằng code theo 51 style, không model video | Node 20+, ffmpeg, Python 3.11+; sparse clone vendor |
| `openmontage` | OpenMontage studio | skill `openmontage` ([OpenMontage](https://github.com/calesthio/OpenMontage), AGPL) | Production video đa pipeline / tool registry / agentic studio | Clone ngoài Javis + Python/ffmpeg/(Node); **không vendor AGPL** |
| `html-video` | HTML → MP4 | [OmmiStudio](https://github.com/duongcanhquan/OmmiStudio) + [nexu html-video](https://github.com/nexu-io/html-video) | Template sẵn, brand pack, short marketing HTML kinetic | Node 20+, pnpm setup, Playwright Chromium, ffmpeg |
| `motion-css` | CSS kinetic | [motion-anything](https://github.com/nexu-io/motion-anything) (qua OmmiStudio) | Chữ/kinetic typography nhúng HTML hoặc video | Cùng stack html-video |
| `html-still` | HTML → ảnh/PDF | [html-anything](https://github.com/nexu-io/html-anything) | Thumbnail, slide, poster tĩnh (không phải video) | OmmiStudio / nexu |
| `bang-motion` | Bang Motion | skill `bang-motion` ([bang-motion](https://github.com/bangtutorial/bang-motion), MIT) | Opener/promo/bumper/kinetic type/explainer HTML như video (không slide) | CLI+Bash, browser; xuất MP4 qua scripts skill |
| `huashu-art-motion` | Huashu Art Motion | skill `huashu-art-motion` ([huashu-art-motion](https://github.com/alchaincyf/huashu-art-motion), MIT) | Nghệ thuật động / explainer style code, storyboard+QA | Python, ffmpeg; script trong skill root |
| `huashu-design` | Huashu Design | skill `huashu-design` ([huashu-design](https://github.com/alchaincyf/huashu-design), MIT) | Prototype/deck/infographic/Xiaohongshu/App Store/motion HTML (3 hướng trước) | Browser; script skill; không phải app production |
| `manim-video` | Manim CE | skill `manim-video` (Hermes, MIT) | Video toán/thuật toán kiểu 3Blue1Brown | Python 3.10+, manim, LaTeX, ffmpeg |
| `ffmpeg-skill` | Sửa video local | skill `ffmpeg-skill` ([ffmpeg-skill](https://github.com/kajisho5/ffmpeg-skill), MIT) + MCP `FFmpeg Skill` | Đã có footage: cắt lặng/ừm, -14 LUFS, ducking, phụ đề karaoke, 9:16 bám mặt, short từ bài nói | Node 20+, ffmpeg; `setup speech` cho phụ đề từ giọng |
| `video-editing-skill` | Talking-head | skill `video-editing-skill` ([video-editing-skill](https://github.com/social-media-skills/video-editing-skill), MIT) | Video nói quay thô: bóc lời, bỏ vấp/take hỏng, punch-in, SRT, chapter, cut list duyệt trước | ffmpeg, Pillow, faster-whisper (hoặc key Groq/OpenAI) |
| `hyperframes` | HyperFrames | skill `hyperframes` + `hyperframes-cli` + `hyperframes-registry` ([hyperframes](https://github.com/heygen-com/hyperframes), Apache-2.0) | Đắp motion graphics HTML+GSAP lên footage/timeline, caption, title, chart, 450 block | Node 22.19+, ffmpeg, Chrome |
| `video-bai-giang` | Video bài giảng 16:9 | skill `video-bai-giang` (Remotion) | Video ngang 1920x1080 nhiều slide có giọng thuyết minh, thời lượng khớp audio, cho LMS | Node 18+; khung dùng chung cài một lần; Remotion License cho công ty trên 3 người |
| `slidev` | Slidev | skill `slidev` ([slidevjs/slidev](https://github.com/slidevjs/slidev), MIT) | Deck Markdown xuất PDF/PPTX/web; deck có ghi chú thành video bài giảng | Node 20+, Chromium (script tự cài) |
| `nhan-ban-giong-viet` | Nhân bản giọng Việt | skill `nhan-ban-giong-viet` (F5-TTS-Vietnamese / OpenVoice v2) | Giọng đọc bằng giọng thật của giảng viên | Máy có GPU; F5 chỉ phi thương mại; cần đồng ý của chủ giọng |
| `video-lon` | Video lớn | skill `video-lon` | Footage nặng: trung chuyển Google Drive (kéo về, dựng, trả lên, xoá) hoặc dựng trên máy cá nhân theo đường dẫn | rclone + Drive đã nối (trang Kết nối); script tự chặn khi ổ thiếu chỗ |
| `aiev-studio` | AIEVv2 studio | skill `aiev-studio` ([AIEVv2](https://github.com/notivn/AIEVv2), MIT) | Cần web app dựng video AI có timeline, karaoke tiếng Việt, auto cut, dịch/lồng tiếng | Node 22+, ffmpeg, Chrome, Claude; clone vendor qua `ensure-aiev.sh`; máy trạm, không chạy trong tenant 1 GB |
| `manual` | Prompt-pack | Không render | Chưa có API/key/binary; user tự gen bên ngoài | Không |

## Luật chọn nhanh

1. User nói **Vox / collage / paperdesign / scrapbook** → `paperdesign`.
2. User nói **Pixelle / pixcelvideo / short tự động / topic ra mp4 có VO** → `pixcelvideo`
   (viết kịch bản → **`javis_render_script_video`**; Pixelle chỉ nếu API :8000 đang sống).
3. User nói **postcard / shotcraft / video-shotcraft / promo cinematic recipe** → `postcard-video`.
4. User nói **Remotion / React video / data trên timeline** (không chỉ định shotcraft / CuongIT / topic explainer) → `remotion`. Bỏ nghiên cứu web và cổng brief. Nạp `remotion-best-practices`, render ngay bằng `npx remotion render` (`run_command` trên Antigravity, Bash trên Claude/Codex). Không gọi `javis_render_script_video`.
5. User nói **topic explainer / Remotion CuongIT / video dọc kiến thức 50-60s** → `remotion-topic-explainer` (ensure template vendor; TTS Edge mặc định).
6. User nói **Lemo / Opuscar / phim style code / không model video / Impasto / Ukiyo-e / Satellite Briefing** → `lemo-opuscar` (sparse clone vendor; treatment trước demo).
7. User nói **OpenMontage / Monty / studio video agentic / 12 pipeline** → `openmontage` (clone host; không copy AGPL vào Javis).
8. User nói **Bang Motion / opener HTML / promo GSAP / kinetic typography web / bumper** → `bang-motion`.
9. User nói **Huashu art / nghệ thuật động / 36 style / hoa thuc art-motion** → `huashu-art-motion`.
10. User nói **Huashu design / prototype HTML / deck PPTX / Xiaohongshu / App Store shot** → `huashu-design` (luôn 3 hướng trước).
11. User nói **Manim / 3Blue1Brown / toán hoạt hình** → `manim-video`.
12. User nói **Ommi / LYON Studio / template HTML / brand pack** → `html-video` (+ `motion-css` nếu cần chữ kinetic).
12a. User **đã có file video** và muốn cắt lặng / bỏ ừm / chuẩn hoá tiếng / phụ đề / reframe 9:16 / Reels-TikTok-Shorts → `ffmpeg-skill` (một lệnh, tự kiểm file). Không cần cổng brief 5 mục: thiếu nền tảng thì hỏi một câu.
12b. User nói **talking-head / video nói quay thô / best take / cut list** → `video-editing-skill`; muốn đắp motion sau đó → thêm `hyperframes`.
12c. User nói **HyperFrames / motion graphics lên video quay / GSAP timeline** → `hyperframes` (nạp `hyperframes-cli`, `hyperframes-registry` khi cần).
12d. User nói **AIEV / AIEVv2 / studio dựng video có giao diện** → `aiev-studio`.
12f. **Video bài giảng ngang 16:9** nhiều slide có giọng thuyết minh (LMS, khoá học, giáo án thành video) → `video-bai-giang`. Có sẵn deck Slidev → `slidev` rồi `video-bai-giang`. Muốn **giọng thật của giảng viên** → thêm `nhan-ban-giong-viet` (hỏi đồng ý + mục đích thương mại hay không trước).
12e. Nguồn video **lớn hơn giới hạn chat** (trên ~15MB), nằm trên **Google Drive** hoặc **đường dẫn máy cá nhân** → nạp `video-lon` TRƯỚC để chọn đường (trung chuyển Drive hoặc xử lý tại chỗ), rồi mới dùng pipeline ở trên. Không bao giờ bảo tải footage thô qua chat.
13. Chỉ cần **ảnh/slide** → `html-still`, đừng mở pipeline video.
14. Thiếu key/binary bắt buộc → `manual` + nêu rõ thiếu gì; hoặc đổi pipeline còn chạy được.

## OmmiStudio (repo của chủ)

Local studio bọc 5 repo nexu: `html-anything`, `html-video`, `motion-anything`, `open-design`, `nexu`.

- UI: `http://localhost:5173` · API: `:3001`
- Setup: `pnpm install && pnpm setup && pnpm dev`
- MP4 cần ffmpeg + Playwright Chromium sau `pnpm setup`

Khi chọn `html-video`: viết brief + chọn template + brand tokens; không bịa API Ommi nếu chưa có máy chạy studio.

## Paperdesign - cổng bắt buộc

1. Duyệt beat map trước khi gen ảnh.
2. Style bake-off rồi user (hoặc agent ghi rõ giả định) chọn theme.
3. Look nằm ở bước ảnh; motion sau.
