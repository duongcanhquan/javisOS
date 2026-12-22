---
name: open-code-review-delegate
description: "Review code bằng chính model của Javis, không cần API key riêng: ocr chọn file và ruleset, Javis đọc diff rồi nhận xét theo dòng."
description_en: "Review code with Javis's own model, no separate API key: ocr picks files and rules, the agent reads the diff and reports line-level findings."
group: "AI & Hệ thống"
license: Apache-2.0
metadata:
  author: alibaba
  upstream: "https://github.com/alibaba/open-code-review"
  version: "1.1"
---

# Review code kiểu ủy quyền (open-code-review-delegate)

## Dùng để làm gì

`ocr` chỉ làm phần cơ học: liệt kê file cần soi, loại file không cần, trả ruleset cho từng nhóm file. **Javis** là bên đọc diff và viết nhận xét, nên không cần API key riêng cho ocr.

Kết quả: nhận xét theo dòng (path, dòng, mức critical/high/medium/low, nhóm bug/security/performance...) kèm bảng độ phủ file.

Bản đầy đủ của upstream nằm ở `references/upstream-skill.md`.

## Khi nào dùng

- «review code», «soi thay đổi», «quét toàn bộ code» mà **chưa cấu hình model cho ocr**
- Muốn dùng gói và model đang có của Javis thay vì trả thêm một nhà cung cấp.

Có sẵn model riêng cho ocr và muốn pipeline đầy đủ (có reflection, định vị dòng): dùng `open-code-review`.
**Chưa cài ocr:** hỏi user rồi mới chạy `npm i -g @alibaba-group/open-code-review`. Không cài được thì dừng và nói rõ, không tự ý đổi sang `ocr review` hay đòi API key.

## Cách chạy

1. **Xem phạm vi**

```bash
ocr delegate preview --format json [--from <ref> [--to <ref>]] [--commit <sha>] [--exclude '<mẫu>']
```

Không truyền gì là review thay đổi đang làm. Output gồm `reviewable_files` và danh sách file bị loại kèm lý do.

2. **Lấy ruleset** (gom theo nội dung, truyền cùng cờ phạm vi như bước 1)

```bash
ocr delegate rule --format json <path1> <path2> ...
```

3. **Đọc diff từng file**, dùng `git --no-pager ... --no-ext-diff --no-textconv --no-color`:
   - Workspace: `git diff HEAD -- <path>`; file untracked thì đọc thẳng file
   - Commit: `git show <sha> -- <path>`
   - Nhánh: `git diff <merge_base>..<to> -- <path>`
   - Diff lớn: ghi ra file tạm ngoài repo bằng `--output=<đường dẫn tuyệt đối>` rồi đọc đủ

4. **Soi từng file** theo ruleset nhóm của nó. Với mỗi file hỏi: caller hoặc luồng người dùng nào hành xử khác đi? Đừng dừng sau lỗi high đầu tiên.

## Báo cáo

- Mỗi nhận xét: `path`, `start_line`, `end_line`, `category`, `severity`, `content`.
- Nhóm theo mức: critical và high luôn báo, medium kèm ngữ cảnh, low chỉ khi thật có giá trị. Bỏ nhận xét nghi là dương tính giả.
- Bảng độ phủ: `total_files`, `reviewed_files`, `skipped_files` (mỗi file bỏ qua phải có lý do), `coverage_rate`. **Mọi file trong `reviewable_files` phải được soi hoặc bỏ qua có lý do**, không im lặng bỏ sót.
- Thay đổi hành vi đáng kể thì nêu riêng: luồng nào bị ảnh hưởng, trước và sau khác gì.

## Bẫy

- Chế độ này không chạy agent, định vị và reflection của ocr: chất lượng phụ thuộc vào việc Javis đọc kỹ.
- Repo lớn: chia lô theo ruleset và dung lượng diff, đừng nhồi hết một lượt.
- `--background` tối đa 8000 ký tự sau khi lọc: tóm tắt lại, đừng cắt cụt.
- Chỉ **sửa code** khi user nói «review rồi sửa».

## Kiểm chứng

- [ ] Đã chạy `ocr delegate preview` và lấy ruleset
- [ ] Độ phủ file ghi rõ, file bỏ qua có lý do
- [ ] Mỗi nhận xét có path, dòng, mức, nhóm
