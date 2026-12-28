/* Thêm MCP bằng link (port upstream 0.690.0 lên form cũ của bản này).

       node tests/js/test_mcp_them_bang_link.js

   Form "Thêm MCP server" giữ nguyên bố cục; chỉ thêm: dò link trước khi lưu (/mcp/probe), một dòng gợi ý, tự điền
   tên, và nút Thêm mở trang đăng nhập khi máy chủ dùng OAuth. Thẻ kết nối tự thêm đang đỏ vì 401 có nút Đăng nhập. */
const fs = require("fs");
const path = require("path");
const JS = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "console.js"), "utf8");

let fails = 0;
function check(name, cond) {
  console.log((cond ? "ok   " : "FAIL ") + name);
  if (!cond) fails++;
}

const a = JS.indexOf("function openMcpForm(el, server) {");
const form = JS.slice(a, JS.indexOf("// ---- Trang Kênh", a));
check("the form keeps its fields: name, transport, URL, command, headers",
  ["id=\"mName\"", "id=\"mTransport\"", "id=\"mUrl\"", "id=\"mCmd\"", "id=\"mCred\""].every((s) => form.includes(s)));
check("only a new connection is probed, after the link stops changing",
  /if \(!edit\) \{\s*\$\("#mUrl"\)\.oninput/.test(form) && form.includes('postJson("/mcp/probe", { url })'));
check("a slow answer for a link typed over is dropped", form.includes('if ($("#mUrl").value.trim() !== url) return;'));
check("the name fills itself only while the owner left it empty", form.includes('if (probe.name && !$("#mName").value.trim())'));
check("a server that wants a key asks for it before saving",
  /followProbe && probe\.kind === "key"\) \{ \$\("#mErr"\)\.textContent = PROBE_TEXT\.key/.test(form));
const tab = form.indexOf('window.open("", "_blank")');
const firstAwait = form.indexOf("= await ", form.indexOf('$("#mSave").onclick'));
check("the sign-in tab opens inside the click, before any await", tab > 0 && tab < firstAwait);
check("then the connection switches to OAuth and the sign-in starts",
  form.indexOf('postJson("/mcp/update", { id: r.id, auth: "oauth" })') < form.indexOf('postJson("/connect/oauth/start", { id: r.id })'));
check("a failed save closes the blank tab", form.includes('if (signInTab && signInTab !== "blocked") signInTab.close();'));
check("editing a signed-in connection keeps OAuth unless a header is pasted",
  form.includes('body.auth = edit && server.auth === "oauth" && !cred ? "oauth" : "header";'));

const fix = JS.slice(JS.indexOf('el.querySelectorAll(".conn-fix")'), JS.indexOf("async function reconnectAccount("));
check("a self-added link connection red for a sign-in gets Sign in, also while off",
  fix.includes('(c.connector_id || "custom") === "custom" && !!c.url && rec && !rec.ok && rec.kind === "auth"')
  && fix.includes("!(c.enabled || own)"));
check("other connections keep their Reconnect button", fix.includes("reconnectAccount(el, c, byId[c.connector_id])"));
check("Sign in on the card opens the tab first and asks the callback to switch it on",
  /const w = window\.open\("", "_blank"\);[\s\S]*postJson\("\/connect\/oauth\/start", \{ id: c\.id, enable: true \}\)/.test(fix));
check("no OAuth there: the edit form opens with the reason", fix.includes("openMcpForm(el, Object.assign({}, c,"));

if (fails) { console.error(fails + " check(s) failed"); process.exit(1); }
console.log("ALL PASS");
