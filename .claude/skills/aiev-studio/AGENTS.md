# AIEV Studio - Agent Guide

Upstream: [notivn/AIEVv2](https://github.com/notivn/AIEVv2) (**MIT**).

| Skill | Job |
|-------|-----|
| `aiev-studio` | Cài/doctor + điều phối web app AIEVv2 (Whisper + HyperFrames + Remotion) |
| `lam-video` | Cổng brief + chọn pipeline |
| `ffmpeg-skill` / `video-editing-skill` / `hyperframes` | Làm thẳng trong chat, không cần app |

**Không** vendor app vào image Javis. Clone qua `scripts/ensure-aiev.sh` → `$JAVIS_STATE_DIR/vendor/AIEVv2`.
