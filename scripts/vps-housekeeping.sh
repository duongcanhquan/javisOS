#!/usr/bin/env bash
# Dọn rác TẦNG MÁY CHỦ cho mọi VPS Javis (máy tổ chức, standalone, H2Q). Idempotent.
#
#   MODE=audit bash vps-housekeeping.sh   chỉ đo, không xoá gì
#   MODE=clean bash vps-housekeeping.sh   dọn rồi đo lại
#
# Dọn: image Docker không container nào dùng, build cache, network thừa, log container > LOG_MAX_MB,
#      journal systemd, cache apt/npm/pip/uv của root, file tạm > 7 ngày trong /tmp.
# KHÔNG BAO GIỜ đụng: container (kể cả đang tắt/park), volume (não, state), file trong brain.
# Video nặng trong brain do Javis tự dọn (media_gc, chạy ngay khi container khởi động).
set -uo pipefail

MODE="${MODE:-audit}"
LOG_MAX_MB="${LOG_MAX_MB:-200}"
MEDIA_RE='.*\.(mp4|mov|mkv|webm|avi|m4v|mxf|wav|m4a|mp3|aac|flac|gif)$'

mb() { awk -v b="${1:-0}" 'BEGIN {printf "%.0f MB", b / 1048576}'; }
trong() { df -BM / | awk 'NR==2 {print $4}'; }

echo "=== $(hostname) | chế độ: $MODE | $(date '+%F %T')"
echo "RAM: $(free -m | awk '/Mem:/ {print $3 "/" $2 " MB dùng"}') | đĩa /: $(df -h / | awk 'NR==2 {print $3 "/" $2 " (" $5 "), trống " $4}')"
TRUOC=$(trong)

echo
echo "--- Docker"
docker system df 2>/dev/null || echo "(không có docker)"
echo "container chạy: $(docker ps -q 2>/dev/null | wc -l) | đang tắt (giữ nguyên): $(docker ps -aq -f status=exited 2>/dev/null | wc -l)"

echo
echo "--- Phiên bản Javis từng container + lần dọn media gần nhất"
for c in $(docker ps --format '{{.Names}}' 2>/dev/null | grep -E '^javis' | grep -vE '^javis-(proxy|park)$|-guard$'); do
  v=$(docker exec "$c" cat /app/VERSION 2>/dev/null | head -1)
  [[ "$v" =~ ^[0-9]+\.[0-9]+ ]] || continue
  gc=$(docker logs --since 168h "$c" 2>&1 | grep -F '[media gc]' | tail -1)
  echo "  $c: $v ${gc:+| $gc}"
done

echo
echo "--- Log container lớn hơn ${LOG_MAX_MB}MB"
big_logs=$(find /var/lib/docker/containers -name '*-json.log' -size +"${LOG_MAX_MB}"M 2>/dev/null)
if [ -n "$big_logs" ]; then
  while read -r f; do echo "  $(du -h "$f" | cut -f1)  $f"; done <<<"$big_logs"
else
  echo "  không có"
fi

echo
echo "--- Volume lớn nhất"
du -sh /var/lib/docker/volumes/*/ 2>/dev/null | sort -rh | head -8

echo
echo "--- Video/âm thanh từ 20MB trong volume (Javis tự dọn sau 7 ngày, chỉ báo ở đây)"
find /var/lib/docker/volumes -xdev -type f -size +20M -regextype posix-extended -iregex "$MEDIA_RE" \
  -printf '%s %TY-%Tm-%Td %p\n' 2>/dev/null | sort -rn | head -10 \
  | awk '{s = $1; d = $2; $1 = $2 = ""; sub(/^ +/, ""); printf "  %6.0f MB  %s  %s\n", s/1048576, d, $0}'
tong_media=$(find /var/lib/docker/volumes -xdev -type f -size +20M -regextype posix-extended -iregex "$MEDIA_RE" \
  -printf '%s\n' 2>/dev/null | awk '{s+=$1} END {print s+0}')
echo "  tổng: $(mb "$tong_media")"

echo
echo "--- Rác hệ thống"
command -v journalctl >/dev/null && echo "journal: $(journalctl --disk-usage 2>/dev/null | grep -oE '[0-9.]+[KMG]' | head -1)"
echo "apt cache: $(du -sh /var/cache/apt 2>/dev/null | cut -f1)"
for d in /root/.npm /root/.cache/pip /root/.cache/uv /root/.cache/ms-playwright; do
  [ -d "$d" ] && echo "$d: $(du -sh "$d" 2>/dev/null | cut -f1)"
done
echo "/tmp file > 7 ngày: $(find /tmp -xdev -type f -mtime +7 2>/dev/null | wc -l) tệp"

echo
echo "--- Cổng đang mở ra ngoài"
ss -tlnH 2>/dev/null | awk '{print $4}' | grep -vE '^(127\.|\[::1\]|localhost)' | sort -u | tr '\n' ' '
echo

if [ "$MODE" != "clean" ]; then
  echo
  echo "=== XEM TRƯỚC xong, chưa xoá gì."
  exit 0
fi

echo
echo "=== DỌN"
# CẤM container prune / volume prune: máy tenant đang park sẽ mất container, não nằm trong volume.
docker image prune -af 2>/dev/null | tail -1
docker builder prune -af 2>/dev/null | tail -1
docker network prune -f >/dev/null 2>&1 || true
if [ -n "$big_logs" ]; then
  while read -r f; do truncate -s 0 "$f" && echo "đã cắt log: $f"; done <<<"$big_logs"
fi
if command -v journalctl >/dev/null; then
  journalctl --vacuum-size=300M --vacuum-time=14d >/dev/null 2>&1 || true
fi
command -v apt-get >/dev/null && apt-get clean >/dev/null 2>&1 || true
rm -rf /root/.npm/_cacache /root/.cache/pip 2>/dev/null || true
command -v uv >/dev/null && uv cache clean >/dev/null 2>&1 || true
find /tmp -xdev -type f -mtime +7 -delete 2>/dev/null || true
find /var/log -type f \( -name '*.gz' -o -name '*.[0-9]' \) -mtime +14 -delete 2>/dev/null || true

SAU=$(trong)
echo
echo "Đĩa trống: trước $TRUOC, sau $SAU"
docker system df 2>/dev/null | head -5
echo "=== DỌN xong."
