# lecture.json

| Trường | Kiểu | Ghi chú |
|---|---|---|
| `title` | string | Tên bài, dùng cho slide `title` khi slide không có title riêng |
| `course` | string | Hiện ở chân slide trái; không có thì dùng `title` |
| `presenter` | string | Hiện dưới tiêu đề slide `title` |
| `theme` | object | `bg`, `fg`, `muted`, `accent` (mã màu); thiếu trường nào lấy mặc định nền tối xanh |
| `voice` | object | `engine` (edge/f5/openvoice), `voice`, `rate` ("+10%"), `ref`, `refText`; voice.py tự ghi |
| `slides` | array | Danh sách slide theo thứ tự |

## Slide

| Trường | Dùng cho layout | Ghi chú |
|---|---|---|
| `id` | mọi | `s01`, `s02`... duy nhất; tên file audio theo id |
| `layout` | mọi | `title` `section` `bullets` `image` `quote` `fullimage` |
| `title` | title, section, bullets, image | Tối đa 2-3 dòng |
| `subtitle` | title, section | |
| `bullets` | bullets | Tối đa 6 ý; 3 ý chữ 50px, 4-5 ý 42px, 6 ý 36px |
| `image` | image, fullimage | Đường dẫn trong `nguon/` (vd `images/so-do.png`) hoặc URL https |
| `caption` | image | Chú thích cạnh ảnh, tối đa 6 dòng |
| `quote`, `author` | quote | |
| `narration` | mọi | Lời đọc. Rỗng = slide im lặng 5 giây |
| `audio`, `audioKey`, `durationSec` | mọi | voice.py tự ghi; đừng sửa tay (`durationSec` chỉ dùng khi không có audio) |

## Viết lời đọc cho TTS

- Câu ngắn, mỗi câu một ý. Dấu phẩy, dấu chấm là chỗ nghỉ.
- Số, ký hiệu viết bằng chữ: "hai mươi phần trăm", không "20%". F5 đọc số kém hơn Edge.
- Từ viết tắt tiếng Anh viết theo cách đọc mong muốn: "ây ai" hoặc giữ "AI" tuỳ giọng, nghe thử một slide trước.
