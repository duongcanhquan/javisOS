---
name: "Nhân bản giọng tiếng Việt"
description: "Nhân bản giọng tiếng Việt từ 10-15 giây mẫu: F5-TTS-Vietnamese (phi thương mại) hoặc Edge-TTS + OpenVoice. Chạy máy có GPU, cần đồng ý."
description_en: "Vietnamese voice cloning from a 10-15s sample: F5-TTS-Vietnamese (non-commercial) or Edge-TTS + OpenVoice. GPU machine, consent required."
group: "Video & Motion"
license: MIT
metadata:
  version: "1.0"
  upstream: "https://github.com/nguyenthienhy/F5-TTS-Vietnamese"
---

# Nhân bản giọng tiếng Việt

## Khi nào dùng

- "Đọc bài giảng bằng giọng của thầy/cô X", "clone giọng giảng viên", "giọng thật thay giọng máy".
- Làm engine giọng cho skill `video-bai-giang` (`voice.py --engine f5|openvoice`).

Giọng máy chuẩn, không nhân bản: dùng Edge-TTS sẵn có (mặc định của `video-bai-giang`). Giọng thương mại chất lượng
cao: ElevenLabs (khoá ở trang Khóa API). App giọng nói đầy đủ trên máy: `voicestudio`.

## Luật cứng

- **Chỉ nhân bản giọng khi chính chủ đồng ý rõ ràng.** Không có đồng ý: dừng, giải thích, đề nghị giọng Edge.
- **F5-TTS-Vietnamese là CC-BY-NC-SA 4.0: chỉ phi thương mại** (dạy học nội bộ, trường công, nghiên cứu). Bán khoá
  học, quảng cáo, dịch vụ thu tiền: KHÔNG dùng F5, chuyển sang OpenVoice (MIT) hoặc ElevenLabs.
- Video dùng giọng nhân bản nên ghi rõ "giọng đọc tạo bằng AI".
- Không cài trên VPS tenant 1GB: model cần vài GB RAM, CPU chạy rất chậm. Cài trên máy có GPU NVIDIA
  (hoặc Mac chip Apple) của người dùng, nơi chạy `video-bai-giang`.

## Hai đường

| | F5-TTS-Vietnamese | Edge-TTS + OpenVoice v2 |
|---|---|---|
| Cách làm | Model đọc thẳng bằng giọng mẫu | Edge đọc đúng chữ, OpenVoice đổi màu giọng |
| Giống giọng mẫu | Tốt (cả ngữ điệu) | Màu giọng giống, nhịp và ngữ điệu vẫn của Edge |
| Giấy phép | Model phi thương mại | MIT, dùng thương mại được (Edge là dịch vụ không chính thức) |
| Cài | ~4GB, `setup-f5.sh` | ~2GB, `setup-openvoice.sh` |
| Tốc độ (Mac M, 4 đoạn) | ~77 giây kể cả nạp model | ~45 giây |

Đo thử ngày 28/12/2026 (giọng mẫu nam 157Hz, Edge gốc nữ 232Hz, chấm bằng Whisper small): F5 ra 147Hz, sai từ 9%;
OpenVoice ra 147Hz, sai từ 32% (Edge gốc cùng câu 20%). Kết luận: **F5 rõ chữ hơn**, OpenVoice làm mờ chữ đi một
chút. Mặc định chọn F5 khi được dùng phi thương mại.

## Cài (một lần, trên máy sẽ dựng video)

```bash
bash scripts/setup-f5.sh          # F5-TTS-Vietnamese -> $JAVIS_STATE_DIR/vendor/voice-clone/f5
bash scripts/setup-openvoice.sh   # OpenVoice v2      -> $JAVIS_STATE_DIR/vendor/voice-clone/openvoice
```

Cần `uv`, `git`. Script đã vá sẵn các lỗi phụ thuộc gặp lúc cài thật (pyarrow/numpy, torchaudio/TorchCodec,
av không có wheel Apple Silicon, setuptools thiếu pkg_resources, link S3 checkpoint OpenVoice chết).

## Giọng mẫu

- 10-15 giây, một người nói, phòng yên, không nhạc nền, không vọng. WAV mono (24kHz là đẹp).
- F5 cần `--ref-text` là **đúng nguyên văn** lời trong file mẫu; sai chữ là giọng ra vấp.
- Lưu trong `exports/video/<slug>/nguon/giong-mau.wav` của bài, hoặc một chỗ chung người dùng chỉ định.

## Dùng

Qua `video-bai-giang` (đường chính):

```bash
python3 ../video-bai-giang/scripts/voice.py exports/video/<slug> --engine f5 \
  --ref giong-mau.wav --ref-text "xin chào các bạn sinh viên ..."
python3 ../video-bai-giang/scripts/voice.py exports/video/<slug> --engine openvoice --ref giong-mau.wav
```

Lẻ (không qua bài giảng): `f5_batch.py --jobs jobs.json --ref ... --ref-text ...` chạy bằng
`$JAVIS_STATE_DIR/vendor/voice-clone/f5/.venv/bin/python`; `openvoice_convert.py --src edge.wav --ref mau.wav --out ra.wav`
chạy bằng python của venv openvoice.

## Pitfalls

- F5 học trên chữ thường: script tự hạ chữ. Số và ký hiệu phải viết thành chữ trong lời đọc.
- F5 có thể nuốt một từ ngắn trong câu dài (đo thử: "mô hình" thành "hình"). Câu dài trên ~25 từ nên tách.
- F5 đọc nhanh hơn Edge (~30%): chỉnh `--speed 0.9` nếu thấy gấp.
- OpenVoice: đặc trưng giọng nền Edge được lưu đệm theo tên giọng sau lần đầu có đoạn ≥ 8 giây.
