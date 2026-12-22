---
name: open-code-review
description: "Review diff Git bằng ocr theo ruleset rõ (bug, bảo mật, hiệu năng), model riêng, nhận xét theo dòng. Quét cả repo bằng ocr scan."
description_en: "Review Git diffs with ocr and a clear ruleset (bug, security, perf) on its own model, line-level findings. Scan a whole repo with ocr scan."
group: "AI & Hệ thống"
license: Apache-2.0
metadata:
  author: alibaba
  upstream: "https://github.com/alibaba/open-code-review"
  version: "1.1"
---

# Review code bằng ocr (open-code-review)

## Dùng để làm gì

Soát **thay đổi Git** (working copy, commit, nhánh, PR) hoặc **cả repo** thành nhận xét **theo dòng**:

- **Ruleset** theo loại file (null, XSS, SQL injection, thread-safety, test thiếu...)
- **Mức:** critical / high / medium / low
- **Nhóm:** bug / security / performance / maintainability / test / style / documentation
- `--analysis` thêm bản giải thích hành vi và tác động của thay đổi

Dựa trên [alibaba/open-code-review](https://github.com/alibaba/open-code-review), bản đầy đủ của upstream nằm ở `references/upstream-skill.md`. Ruleset Javis nằm ở `references/ruleset.md`.

## Khi nào dùng

- «review PR», «soi diff», «code review trước merge», «ocr», «quét toàn bộ code», «ruleset review»
- Có `ocr` và đã cấu hình model riêng (Anthropic, OpenAI, Bedrock).

**Không có API key riêng cho ocr:** dùng skill `open-code-review-delegate` (dùng chính model của Javis).
**Không dùng** thay cho brainstorm hoặc lập kế hoạch trước khi viết code. Không dùng để pentest hệ thống ngoài repo đang mở.

## Chuẩn bị

1. Đứng đúng thư mục git repo (hoặc `--repo <đường dẫn>`).
2. Kiểm tra model: `ocr llm test`. Chưa cấu hình thì chạy `ocr config provider` hoặc đặt biến `OCR_LLM_URL`, `OCR_LLM_TOKEN`, `OCR_LLM_MODEL`. Nhờ user tự nhập key, không dán key vào chat.
3. **Chưa cài ocr:** hỏi user rồi mới chạy `npm i -g @alibaba-group/open-code-review`. Không tự cài. Chưa cài hoặc chưa có model thì fallback: tự review theo khung severity và `references/ruleset.md`, nói rõ là không chạy được `ocr`.

## Cách chạy

```bash
# thay đổi đang làm (staged, unstaged, untracked)
ocr review --audience agent --analysis --format json --output ocr_out.json -b "ngữ cảnh nghiệp vụ ngắn"
# nhánh so với main
ocr review --audience agent --analysis --format json --from main -b "..."
# một commit
ocr review --audience agent --format json --commit <sha>
# xem file nào sẽ bị soi, không gọi model
ocr review --preview
# toàn bộ file hiện có, không cần diff
ocr scan --audience agent --format json --output ocr_scan.json --exclude '<mẫu loại trừ>'
# PR GitHub
python3 "$SKILL_DIR/scripts/review_pr.py" <số-PR-hoặc-URL>
```

- Luôn `--audience agent` và `--output <file>`, rồi đọc file đủ, đừng `head` hay `tail`.
- Quét cả repo tốn token: chạy `ocr scan --preview` trước, thêm `--exclude` bỏ vendor, tài sản nhị phân, file sinh tự động, và đặt `--max-tokens-budget`.
- Rule riêng của dự án: `--rule`, rồi `<repo>/.opencodereview/rule.json`, rồi `~/.opencodereview/rule.json`.
- Flag chính xác: `ocr review --help` (đừng bịa flag).

## Quy trình

1. Tóm 2-4 câu **ngữ cảnh** (tính năng, rủi ro) để truyền `-b`.
2. Chạy lệnh phù hợp ở trên, đọc đủ file kết quả.
3. **Kiểm chứng từng nhận xét** trên mã thật trước khi báo cáo. Coi mỗi nhận xét của ocr là một giả thuyết. Nhận xét nào có bằng chứng bác bỏ thì loại.
4. Bỏ `low` kiểu nitpick trừ khi user xin soi style.
5. Chỉ **sửa code** khi user nói «review rồi sửa».

Báo cáo:

```markdown
## Code review
**Phạm vi:** ...   **Ruleset:** ...   **Độ phủ:** X/Y file
**Số issue:** X critical, Y high, Z medium

### Critical
- `file:dòng` [security|bug] - mô tả, bằng chứng đã kiểm, gợi ý sửa
### Chưa chắc chắn
- điều đã kiểm, vì sao chưa kết luận được
```

## Bẫy

- Không bịa lỗ hổng không có trong mã.
- `start_line` và `end_line` cùng bằng 0 nghĩa là ocr không định vị được dòng: đọc file rồi báo ở mức file.
- File vượt giới hạn quét (khoảng 2MB) bị bỏ qua, ghi vào phần độ phủ.
- Engine API không có shell: fallback ruleset, nói rõ không chạy được `ocr`.

## Kiểm chứng

- [ ] Có số liệu critical/high/medium (hoặc «không có issue từ medium trở lên»)
- [ ] Mỗi mục có path, dòng, category
- [ ] Ghi rõ ruleset và độ phủ file
- [ ] Mỗi nhận xét đã được đối chiếu với mã thật
