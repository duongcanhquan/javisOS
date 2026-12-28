#!/usr/bin/env bash
# Trung chuyển video lớn qua Google Drive: kéo về chỗ tạm, xử lý, trả lên Drive, xoá bản trên máy.
#
#   video-drive.sh check                          ổ trống + Drive đã nối chưa
#   video-drive.sh pull  <slug> <gdrive:đường>    kéo file/thư mục về $WORK/<slug>/in (chặn nếu thiếu chỗ)
#   video-drive.sh push  <slug> [gdrive:đích]     đẩy $WORK/<slug>/out lên Drive, khớp xong mới xoá local
#   video-drive.sh clean <slug>                   xoá hẳn $WORK/<slug>
#   video-drive.sh list                           các việc đang chiếm chỗ
#
# $WORK = $JAVIS_STATE_DIR/video-work. Javis tự dọn thư mục này sau media.work_days (mặc định 2 ngày).
set -euo pipefail

STATE="${JAVIS_STATE_DIR:-$HOME/.javis}"
WORK="$STATE/video-work"
export RCLONE_CONFIG="${RCLONE_CONFIG:-$STATE/rclone.conf}"
DEST_ROOT="${JAVIS_VIDEO_DRIVE_DEST:-gdrive:Javis/video-out}"
# Cần chỗ cho bản gốc + bản xuất + file tạm của ffmpeg: lấy 2.5 lần dung lượng nguồn.
HE_SO="${JAVIS_VIDEO_SPACE_FACTOR:-2.5}"

loi() { echo "LỖI: $*" >&2; exit 1; }

slug_ok() {
  [[ "${1:-}" =~ ^[a-z0-9][a-z0-9._-]{0,80}$ ]] || loi "slug phải là chữ thường không dấu, số, - . _ (ví dụ: phong-su-12-2026)"
}

can_rclone() {
  command -v rclone >/dev/null || loi "máy này chưa có rclone"
  [ -f "$RCLONE_CONFIG" ] || loi "chưa nối Google Drive (thiếu $RCLONE_CONFIG). Vào trang Kết nối > Google Drive để nối."
}

trong_bytes() {
  mkdir -p "$WORK"
  df -Pk "$WORK" | awk 'NR==2 {print $4 * 1024}'
}

hien_mb() { awk -v b="$1" 'BEGIN {printf "%.0f MB", b / 1048576}'; }

cmd="${1:-}"; shift || true
case "$cmd" in
  check)
    echo "Chỗ làm việc: $WORK"
    echo "Ổ còn trống: $(hien_mb "$(trong_bytes)")"
    if command -v rclone >/dev/null && [ -f "$RCLONE_CONFIG" ]; then
      echo "Drive: $(rclone listremotes 2>/dev/null | tr '\n' ' ')"
    else
      echo "Drive: CHƯA NỐI"
    fi
    command -v ffmpeg >/dev/null && echo "ffmpeg: có" || echo "ffmpeg: KHÔNG CÓ"
    ;;

  pull)
    slug="${1:-}"; src="${2:-}"
    slug_ok "$slug"; [ -n "$src" ] || loi "thiếu đường dẫn Drive, ví dụ gdrive:Quay/thô/clip01.mp4"
    can_rclone
    can=$(rclone size --json "$src" | python3 -c 'import json,sys; print(json.load(sys.stdin)["bytes"])') \
      || loi "không đọc được $src trên Drive"
    [ "$can" -gt 0 ] || loi "$src rỗng hoặc không tồn tại"
    con=$(trong_bytes)
    toi_thieu=$(awk -v b="$can" -v k="$HE_SO" 'BEGIN {printf "%.0f", b * k}')
    if [ "$con" -lt "$toi_thieu" ]; then
      loi "nguồn $(hien_mb "$can"), cần khoảng $(hien_mb "$toi_thieu") nhưng ổ chỉ còn $(hien_mb "$con"). Xử lý trên máy cá nhân hoặc cắt nguồn nhỏ hơn."
    fi
    mkdir -p "$WORK/$slug/in" "$WORK/$slug/out"
    rclone copy "$src" "$WORK/$slug/in" --transfers 2 --stats-one-line --stats 30s
    echo "Đã kéo $(hien_mb "$can") về $WORK/$slug/in"
    echo "Ghi thành phẩm vào $WORK/$slug/out rồi chạy: $0 push $slug"
    ;;

  push)
    slug="${1:-}"; slug_ok "$slug"; can_rclone
    out="$WORK/$slug/out"
    dest="${2:-$DEST_ROOT/$slug}"
    [ -d "$out" ] && [ -n "$(ls -A "$out" 2>/dev/null)" ] || loi "$out trống, chưa có thành phẩm để đẩy"
    rclone copy "$out" "$dest" --transfers 2 --stats-one-line --stats 30s
    # Chỉ xoá bản trên máy khi Drive đã có đủ, khớp kích thước từng file.
    rclone check "$out" "$dest" --one-way --size-only >/dev/null 2>&1 \
      || loi "Drive chưa khớp với $out, GIỮ NGUYÊN bản trên máy để thử lại"
    rm -rf "$WORK/$slug"
    echo "Đã đẩy lên $dest và xoá bản trên máy."
    ;;

  clean)
    slug="${1:-}"; slug_ok "$slug"
    rm -rf "${WORK:?}/$slug"
    echo "Đã xoá $WORK/$slug"
    ;;

  list)
    [ -d "$WORK" ] || { echo "Không có việc nào."; exit 0; }
    du -sh "$WORK"/*/ 2>/dev/null || echo "Không có việc nào."
    ;;

  *)
    sed -n '2,10p' "$0"; exit 2 ;;
esac
