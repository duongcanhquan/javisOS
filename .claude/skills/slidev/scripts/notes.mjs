// In ra JSON {canvasWidth, slides: [{title, note}]} cho các slide SẼ ĐƯỢC XUẤT (bỏ slide hide/disabled),
// cùng thứ tự với ảnh PNG mà `slidev export` tạo ra. canvasWidth dùng để tính --scale cho đúng 1920px.
import { createRequire } from "node:module";
import path from "node:path";
import { pathToFileURL } from "node:url";

const file = path.resolve(process.argv[2]);
const require = createRequire(path.join(process.cwd(), "package.json"));
const { load } = await import(pathToFileURL(require.resolve("@slidev/parser/fs")).href);

const data = await load(path.dirname(file), file);
const head = data.headmatter ?? {};
const slides = data.slides
  .filter((s) => !(s.frontmatter?.hide || s.frontmatter?.disabled))
  .map((s) => ({ title: s.title ?? "", note: (s.note ?? "").trim() }));
process.stdout.write(JSON.stringify({ canvasWidth: Number(head.canvasWidth) || 980, slides }));
