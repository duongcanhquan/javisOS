---
name: "Video lớn"
description: "Xử lý video dung lượng lớn không qua chat: trung chuyển Google Drive (kéo về, dựng, trả lên, xoá) hoặc dựng trên máy cá nhân theo đường dẫn."
description_en: "Handle large videos without chat upload: Google Drive transit (pull, edit, push back, delete) or edit on the user's own machine by local path."
group: "Video & Motion"
license: MIT
metadata:
  version: "1.0"
---

# Video lớn

## Khi nào dùng

- Người dùng có footage nặng (vài trăm MB tới vài GB) cần cắt, ghép, phụ đề, nén, làm bản dọc.
- Người dùng hỏi "gửi video lớn kiểu gì", "đưa đường dẫn Drive / đường dẫn trên máy cho Javis xử lý".
- Bất kỳ pipeline video nào trong `lam-video` mà nguồn đầu vào vượt giới hạn tải lên của chat.

## Luật cứng

- **Không bao giờ** bảo người dùng tải video lớn qua khung chat (tài liệu tối đa 15MB, cả thư mục 100MB) và
  **không** chép footage thô vào brain (`attachments/`, `sources/`...). Brain là tri thức, không phải kho phim.
- Thành phẩm dựng xong trên VPS phải rời VPS: đẩy lên Drive hoặc để người dùng tải về. Javis **tự xoá**
  video/âm thanh/GIF từ 20MB trong `exports/` sau **7 ngày**; thư mục chỗ tạm `video-work` sau **2 ngày**.
- Muốn giữ một thư mục thành phẩm lâu hơn: tạo file rỗng `.javis-keep` trong thư mục đó. Nói rõ điều này với
  người dùng, đừng tự đặt.
- Chỉ đổi chế độ chia sẻ trên Drive (link công khai) khi người dùng yêu cầu rõ.

## Chọn đường

| Tình huống | Đường |
|---|---|
| Javis chạy trên VPS, đã nối Google Drive | A. Trung chuyển Drive |
| File nằm trên máy cá nhân, người dùng có Javis local / Claude Code / Cursor trên máy đó | B. Xử lý tại chỗ theo đường dẫn |
| File quá lớn so với ổ VPS (script báo thiếu chỗ) | B |
| Chưa nối Drive và không có agent trên máy cá nhân | Hướng dẫn nối Drive (trang Kết nối > Google Drive) |

VPS **không đọc được** đường dẫn trên máy cá nhân (`/Users/...`, `C:\...`). Người dùng gửi đường dẫn máy mình cho
Javis trên VPS thì giải thích ngay điều đó và chuyển sang đường A hoặc B, đừng thử mở.

## A. Trung chuyển Google Drive (Javis trên VPS)

Mẹo cho người dùng: cài **Google Drive for desktop** trên máy cá nhân, thả footage vào một thư mục Drive. File tự
lên Drive; thành phẩm Javis trả về `Javis/video-out/<slug>` cũng tự hiện về máy họ. Người dùng chỉ cần nói đường
dẫn trong Drive, ví dụ `Quay/thô/clip01.mp4`.

Script: `scripts/video-drive.sh` (chạy từ thư mục skill này, cần rclone + cấu hình Drive của Javis).

1. `bash scripts/video-drive.sh check`: xem ổ trống, Drive đã nối chưa, có ffmpeg không.
2. `bash scripts/video-drive.sh pull <slug> "gdrive:Quay/thô/clip01.mp4"`: kéo về
   `$JAVIS_STATE_DIR/video-work/<slug>/in`. Script **từ chối** nếu ổ không đủ khoảng 2.5 lần dung lượng nguồn.
3. Dựng bằng pipeline phù hợp (`ffmpeg-skill`, MCP `ffmpeg-mcp`, `hyperframes`, `remotion-*`...), đọc từ `in/`,
   ghi thành phẩm vào `$JAVIS_STATE_DIR/video-work/<slug>/out`. Muốn xem trước trong chat thì xuất thêm một bản
   nhẹ (720p, dưới 20MB) vào `exports/video/<slug>/` của brain rồi nhúng link.
4. `bash scripts/video-drive.sh push <slug>`: đẩy `out/` lên `gdrive:Javis/video-out/<slug>` (đổi đích bằng tham
   số thứ 2), kiểm khớp kích thước rồi mới xoá cả thư mục việc trên VPS. Không khớp thì giữ nguyên để thử lại.
5. Báo người dùng: đường dẫn thành phẩm trên Drive, dung lượng, thời lượng. Không kể quy trình.

Hỏng giữa chừng: `bash scripts/video-drive.sh clean <slug>`. Xem việc đang chiếm chỗ: `... list`.

## B. Xử lý trên máy cá nhân theo đường dẫn

Khi người dùng có agent chạy NGAY trên máy chứa file (Javis cài local, Claude Code, Cursor, Codex):

1. Nhận đường dẫn tuyệt đối, kiểm tra tồn tại bằng `ffprobe` trước khi làm gì.
2. Dựng tại chỗ bằng `npx -y ffmpeg-skill@5.5.2` hoặc ffmpeg trực tiếp. Không chép nguồn đi đâu cả.
3. Ghi thành phẩm cạnh file gốc (thư mục `<tên>-javis/`) hoặc nơi người dùng chỉ định, trả về đường dẫn.

## Pitfalls

- `rclone size` trên thư mục Drive rất lớn có thể chậm vài chục giây, chấp nhận được, đừng bỏ bước kiểm ổ.
- Footage điện thoại thường là HEVC 10-bit: chuyển sang H.264 8-bit khi xuất để xem được mọi nơi.
- Đừng để thành phẩm cuối trong `exports/` rồi hứa "giữ ở đây": sau 7 ngày nó bị dọn.
