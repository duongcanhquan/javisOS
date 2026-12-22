// Kho cai dat: VE THAT luoi Store khi co goi da cai ban moi.
//
//     node tests/js/test_kho_ve_luoi.js
//
// Vi sao file nay ton tai:
//
// 0.56.110 them cac loi goi tw() vao packs.js (bang "Cap nhat tat ca") ma khong khai bao
// ham tw. test_kho_cai_dat.js va test_kho_ban_moi.js van xanh: chung goi coBanMoi/nutThe/theKho
// chu khong ve luoi. 0.56.112 lam danh muc ve duoc, roi veLuoi nem ReferenceError: tw is not
// defined, va nguoi dung thay "Danh muc da ve nhung khong ve duoc".
//
// Test nay NAP packs.js, GOI render() voi /packs va /packs/store gia, va doi luoi hien ra.
// Khong co jsdom: DOM la ban gia toi thieu, du de getElementById("pkKho") tra ve host.
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..", "..");
const fails = [];
function check(name, cond, them) {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && them ? "  [" + them + "]" : ""));
  if (!cond) fails.push(name);
}

const SRC = fs.readFileSync(path.join(ROOT, "dashboard", "packs.js"), "utf8");
check("packs.js khai bao function tw", /function tw\s*\(/.test(SRC));

function goi(o) {
  return Object.assign({
    id: "javis.x", kind: "connector", name: { vi: "X" }, description: { vi: "mo ta" },
    tier: "data", verified: true, nguon: "kho", author: { name: "Javis" },
    installed: true, installed_version: "1.0.0", version: "1.0.1",
  }, o);
}

function moiTruong() {
  const host = {
    innerHTML: "",
    isConnected: true,
    querySelectorAll: () => [],
    querySelector: () => null,
  };
  const el = { innerHTML: "" };
  const doc = {
    getElementById(id) {
      if (id === "pkKho" && String(el.innerHTML).indexOf('id="pkKho"') >= 0) return host;
      return null;
    },
    querySelector: () => null,
    querySelectorAll: () => [],
    createElement: () => ({ style: {}, classList: { add() {}, remove() {} },
                            querySelectorAll: () => [], appendChild() {} }),
    body: { appendChild() {} },
  };
  return { host, el, doc };
}

function nap(storePacks) {
  const { host, el, doc } = moiTruong();
  const win = {
    ic: () => "",
    Alpine: { store: () => ({ go() {} }) },
    t: (k, v) => {
      if (k === "store.updates_count") return String((v && v.count) || 0) + " goi da cai";
      if (k === "store.updates_tail") return "co ban moi trong kho.";
      if (k === "store.update_all.btn") return "Cap nhat tat ca";
      return k;
    },
  };
  const fetchGia = (url) => {
    const u = String(url || "");
    let payload;
    if (u.indexOf("/packs/store") === 0) {
      payload = { ok: true, packs: storePacks, fetched_at: Math.floor(Date.now() / 1000) };
    } else if (u.indexOf("/packs") === 0) {
      payload = { ok: true, packs: [], dir: "/tmp/packs", max_mb: 25 };
    } else {
      payload = { ok: true };
    }
    return Promise.resolve({
      ok: true, status: 200,
      json: () => Promise.resolve(payload),
      text: () => Promise.resolve(JSON.stringify(payload)),
    });
  };
  const alpineCu = globalThis.Alpine;
  globalThis.Alpine = win.Alpine;
  new Function("window", "document", "fetch", SRC)(win, doc, fetchGia);
  globalThis.Alpine = alpineCu;
  return { P: win.JavisPacks || {}, host, el };
}

async function choVe(host, ms) {
  const t0 = Date.now();
  while (Date.now() - t0 < (ms || 1000)) {
    const html = String(host.innerHTML || "");
    if (html && html.indexOf("Đang tải danh mục") < 0) return html;
    await new Promise(r => setTimeout(r, 10));
  }
  return String(host.innerHTML || "");
}

(async () => {
  // Hai goi da cai, kho co ban moi: dung duong ve bang "Cap nhat tat ca" (goi tw 3 lan).
  const hai = nap([
    goi({ id: "javis.meta-ads-graph", name: { vi: "Meta Ads" } }),
    goi({ id: "javis.tiktok-ads", name: { vi: "TikTok Ads" } }),
  ]);
  check("packs.js phoi ra render", typeof hai.P.render === "function");
  let loiRender = null;
  try { await hai.P.render(hai.el); } catch (e) { loiRender = e; }
  check("render() khong nem loi luc bat dau ve", !loiRender);
  if (loiRender) console.log("     ->", loiRender.message);

  const htmlHai = await choVe(hai.host);
  check("luoi khong bao 'khong ve duoc'",
    htmlHai.indexOf("không vẽ được") < 0 && htmlHai.indexOf("tw is not defined") < 0,
    htmlHai.slice(0, 180));
  check("luoi co bang bao ban moi", htmlHai.indexOf("kho-bao-moi") >= 0, htmlHai.slice(0, 180));
  check("bang bao goi tw va hien so goi", htmlHai.indexOf("2 goi da cai") >= 0, htmlHai.slice(0, 220));
  check("tu hai goi tro len thi co nut Cap nhat tat ca",
    htmlHai.indexOf("data-kho-update-all") >= 0 && htmlHai.indexOf("Cap nhat tat ca") >= 0);

  // Mot goi: van goi tw cho so dem, nhung khong hien nut Cap nhat tat ca.
  const mot = nap([goi({ id: "javis.meta-ads-graph", name: { vi: "Meta Ads" } })]);
  await mot.P.render(mot.el);
  const htmlMot = await choVe(mot.host);
  check("mot goi ban moi van ve duoc luoi",
    htmlMot.indexOf("không vẽ được") < 0 && htmlMot.indexOf("kho-bao-moi") >= 0,
    htmlMot.slice(0, 180));
  check("mot goi thi khong hien nut Cap nhat tat ca", htmlMot.indexOf("data-kho-update-all") < 0);

  // Khong co ban moi: bang tw khong chay, luoi van phai ve.
  const du = nap([goi({
    id: "javis.meta-ads-graph", name: { vi: "Meta Ads" },
    installed_version: "1.0.1", version: "1.0.1",
  })]);
  await du.P.render(du.el);
  const htmlDu = await choVe(du.host);
  check("khong co ban moi van ve duoc luoi",
    htmlDu.indexOf("không vẽ được") < 0 && htmlDu.indexOf("cat-grid") >= 0,
    htmlDu.slice(0, 180));
  check("khong co ban moi thi khong co bang bao", htmlDu.indexOf("kho-bao-moi") < 0);

  console.log("");
  if (fails.length) {
    console.log("FAIL - test_kho_ve_luoi: " + fails.length + " loi: " + fails.join("; "));
    process.exit(1);
  }
  console.log("OK - test_kho_ve_luoi: tat ca pass");
})().catch((e) => {
  console.log("FAIL - test_kho_ve_luoi: " + e);
  process.exit(1);
});
