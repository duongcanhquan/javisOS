"""API trang Nhạc trưởng.

Không import main. Não thật đi qua deps.noi. Chạy thử dùng người giả trong nhac_truong.
"""
from __future__ import annotations

import asyncio
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

import nhac_truong as nt

router = APIRouter()


@dataclass
class Deps:
    brain_root: Callable[[str], str]
    doc_agent: Optional[Callable[[str, str], tuple]] = None
    noi: Optional[Callable] = None


_DEPS: Optional[Deps] = None
_DANG: dict = {}


def register(app, deps: Deps) -> None:
    global _DEPS
    _DEPS = deps
    app.include_router(router)


def _kho(brain: str) -> nt.Kho:
    return nt.Kho(_DEPS.brain_root(brain or "brain"))


_LOI_MAT_TIEN = (
    "Việc dừng giữa chừng vì tiến trình không còn "
    "(thường là máy chủ vừa khởi động lại). Phần đã nói vẫn giữ. "
    "Chạy tiếp làm tiếp từ chỗ dừng. Chạy lại sẽ làm từ đầu."
)


def _dong_neu_mat(kho: nt.Kho, vid: str, song: bool) -> dict:
    """File còn dang_chay mà process này không còn task thì chốt dừng, khỏi để trang xoay mãi."""
    viec = kho.doc_viec(vid)
    if song or viec.get("trang_thai") != "dang_chay":
        return viec
    viec["loi_chay"] = _LOI_MAT_TIEN
    return nt._cham(kho, viec, "dung")


def _khoa_viec(brain: str, vid: str) -> str:
    """Một ổ khoá cho cả trang và chat, kể cả khi một bên gửi tên brain, bên kia gửi đường dẫn."""
    try:
        goc = Path(_kho(brain).goc).resolve()
    except Exception:
        goc = brain or "brain"
    return f"{goc}:{vid}"


def bat_chay(brain: str, vid: str, tu_dau: bool = False) -> str:
    """Chạy thật ở nền, cùng đường với nút trên trang. tu_dau thì làm từ đầu. Trả 'dang_chay' nếu đã chạy."""
    if _DEPS is None:
        raise nt.LoiNhacTruong("Nhạc trưởng chưa sẵn sàng.")
    khoa = _khoa_viec(brain, vid)
    dang = _DANG.get(khoa)
    if dang is not None and not dang.done():
        return "dang_chay"
    kho = _kho(brain)
    kho.doc_viec(vid)

    async def _nen():
        try:
            await nt.chay(
                kho, vid,
                lambda nguoi, prompt: (_DEPS.noi or _noi_that)(brain, nguoi, prompt),
                ra_file=_ra_file_cho(brain),
                tu_dau=tu_dau,
                bao=_bao_cong,
            )
        except Exception as e:
            _danh_loi(kho, vid, e)

    _DANG[khoa] = asyncio.create_task(_nen())
    return "bat"


def _ra_file_cho(brain: str):
    """Ảnh hoặc video thật, cất trong việc. Lỗi trả về cho trang, không nuốt im."""

    async def ra(viec_id, phong_slug, loai, ten, mo_ta, ti_le, script):
        import script_video
        goc = Path(_kho(brain).goc)
        thu = goc / "nhac-truong" / "viec" / viec_id / "hang" / phong_slug
        thu.mkdir(parents=True, exist_ok=True)
        ten_tep = nt.slugify(ten) or "mon"
        if loai == "video":
            res = await script_video.render_script_video(
                script=script or mo_ta or ten,
                title=ten or "Video",
                vault_root=str(goc),
                aspect="landscape",
                with_images=True,
                image_quality="low",
                require_images=False,
                filename=f"nt-{viec_id}-{phong_slug}"[:40],
            )
            if not res.get("ok") or not res.get("path"):
                return {"ok": False, "error": res.get("error") or "Không ra video."}
            dest = thu / f"{ten_tep}.mp4"
            shutil.copy2(res["path"], dest)
            return {"ok": True, "file": dest.relative_to(goc).as_posix(), "ten": ten}
        path, _nguon = await script_video._gen_anh_canh(
            mo_ta or ten, str(goc), ti_le or "landscape", "low", "", thu, 1,
        )
        if not path:
            return {"ok": False, "error": "Không tạo được ảnh."}
        src = Path(path)
        dest = thu / f"{ten_tep}{src.suffix.lower() or '.jpg'}"
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        return {"ok": True, "file": dest.relative_to(goc).as_posix(), "ten": ten}

    return ra


def _html_hang(viec: dict, brain: str) -> str:
    hang = viec.get("hang") or {}
    khoi = []
    for slug in viec.get("phong") or list(hang):
        for it in hang.get(slug) or []:
            ten = _html(it.get("ten") or "Món")
            if it.get("file"):
                src = (
                    "/nhac-truong/viec/" + quote(viec.get("id") or "")
                    + "/tep?brain=" + quote(brain) + "&p=" + quote(it["file"])
                )
                if it.get("loai") == "video":
                    khoi.append(f'<figure><video controls src="{src}"></video><figcaption>{ten}</figcaption></figure>')
                else:
                    khoi.append(f'<figure><img alt="{ten}" src="{src}"><figcaption>{ten}</figcaption></figure>')
            elif it.get("loi"):
                khoi.append(f"<p>{ten}: {_html(it.get('loi') or '')}</p>")
    if not khoi:
        return ""
    return '<h2>Hàng đã nộp</h2>' + "".join(khoi)


def _err(e: Exception, code: int = 400):
    return JSONResponse({"ok": False, "error": str(e)}, status_code=code)


@router.get("/nhac-truong/phong")
async def ds_phong(brain: str = "brain"):
    return {"ok": True, "phong": _kho(brain).ds_phong()}


@router.post("/nhac-truong/phong")
async def tao_phong(request: Request):
    body = await request.json()
    try:
        phong = nt.tao_phong(_kho(body.get("brain") or "brain"), body.get("ten") or "",
                             body.get("tieu_chi") or "", body.get("cach_lam") or "")
    except nt.LoiNhacTruong as e:
        return _err(e)
    return {"ok": True, "phong": phong}


@router.delete("/nhac-truong/phong/{slug}")
async def xoa_phong(slug: str, brain: str = "brain"):
    try:
        _kho(brain).xoa_phong(slug)
    except nt.LoiNhacTruong as e:
        return _err(e)
    return {"ok": True}


@router.post("/nhac-truong/phong/{slug}")
async def sua_phong(slug: str, request: Request):
    body = await request.json()
    try:
        kho = _kho(body.get("brain") or "brain")
        phong = nt.sua_phong(
            kho, slug,
            tieu_chi=body.get("tieu_chi") if "tieu_chi" in body else None,
            cach_lam=body.get("cach_lam") if "cach_lam" in body else None,
            ten=body.get("ten") if "ten" in body else None,
            loai=body.get("loai") if "loai" in body else None,
        )
    except nt.LoiNhacTruong as e:
        return _err(e)
    return {"ok": True, "phong": phong}


@router.post("/nhac-truong/phong/{slug}/nguoi")
async def them_nguoi(slug: str, request: Request):
    body = await request.json()
    try:
        kho = _kho(body.get("brain") or "brain")
        nguoi = nt.them_nguoi(
            kho, slug,
            body.get("ten") or "", body.get("tinh_cach") or "",
            body.get("skills") or "", body.get("vai") or "thanh_vien",
            body.get("agent") or "", body.get("vi_tri") or "",
            avatar=body.get("avatar") or "",
        )
    except nt.LoiNhacTruong as e:
        return _err(e)
    return {"ok": True, "nguoi": nguoi, "phong": kho.doc_phong(slug)}


@router.delete("/nhac-truong/phong/{slug}/nguoi/{ns}")
async def xoa_nguoi(slug: str, ns: str, brain: str = "brain"):
    try:
        nt.xoa_nguoi(_kho(brain), slug, ns)
    except nt.LoiNhacTruong as e:
        return _err(e)
    return {"ok": True}


@router.post("/nhac-truong/phong/{slug}/nguoi/{ns}")
async def sua_nguoi(slug: str, ns: str, request: Request):
    body = await request.json()
    try:
        kho = _kho(body.get("brain") or "brain")
        nguoi = nt.sua_nguoi(
            kho, slug, ns,
            tinh_cach=body.get("tinh_cach") if "tinh_cach" in body else None,
            skills=body.get("skills") if "skills" in body else None,
            vai=body.get("vai") if "vai" in body else None,
            vi_tri=body.get("vi_tri") if "vi_tri" in body else None,
            ten=body.get("ten") if "ten" in body else None,
        )
    except nt.LoiNhacTruong as e:
        return _err(e)
    return {"ok": True, "nguoi": nguoi, "phong": kho.doc_phong(slug)}


@router.post("/nhac-truong/phong/{slug}/nguoi/{ns}/thu-tu")
async def doi_cho(slug: str, ns: str, request: Request):
    body = await request.json()
    try:
        kho = _kho(body.get("brain") or "brain")
        phong = nt.doi_cho(kho, slug, ns, body.get("huong") or "")
    except nt.LoiNhacTruong as e:
        return _err(e)
    return {"ok": True, "phong": phong}


@router.get("/nhac-truong/viec")
async def ds_viec(brain: str = "brain"):
    return {"ok": True, "viec": _kho(brain).ds_viec()}


@router.get("/nhac-truong/van-phong")
async def van_phong(brain: str = "brain"):
    """Trạng thái phòng ban chung: người, bàn, sổ, hàng đợi — ngoài từng việc."""
    kho = _kho(brain)
    try:
        vp = nt.dong_bo_van_phong(kho)
    except Exception:
        vp = nt.doc_van_phong(kho)
    return {
        "ok": True,
        "van_phong": vp,
        "canh": list(nt.CANH_HOP),
        "mau": list(nt.MAU_HOP),
        "avatar_preset": list(nt.AVATAR_PRESET),
        "phong_cach": [
            {"id": k, "ten": v.get("ten") or k, "canh": v["canh"], "mau": v["mau"]}
            for k, v in nt.PHONG_CACH.items()
        ],
    }


@router.post("/nhac-truong/van-phong/look")
async def van_phong_look(request: Request):
    body = await request.json()
    try:
        vp = nt.luu_look(
            _kho(body.get("brain") or "brain"),
            canh=body.get("canh") or "",
            mau=body.get("mau") or "",
            phong_cach=body.get("phong_cach") or "",
        )
    except nt.LoiNhacTruong as e:
        return _err(e)
    return {"ok": True, "van_phong": vp}


@router.post("/nhac-truong/viec")
async def tao_viec(request: Request):
    body = await request.json()
    try:
        viec = nt.tao_viec(
            _kho(body.get("brain") or "brain"),
            body.get("tieu_de") or "", body.get("brief") or "",
            body.get("phong") or [], body.get("vong") or nt.VONG_MAC_DINH,
            tai_lieu=body.get("tai_lieu"), xep=body.get("xep") if isinstance(body.get("xep"), dict) else None,
            bat_cong=bool(body.get("bat_cong")),
        )
    except nt.LoiNhacTruong as e:
        return _err(e)
    return {"ok": True, "viec": viec}


@router.post("/nhac-truong/viec/{vid}/sua")
async def sua_viec(vid: str, request: Request):
    body = await request.json()
    try:
        viec = nt.sua_viec(
            _kho(body.get("brain") or "brain"), vid,
            body.get("tieu_de") or "", body.get("brief") or "",
            body.get("phong") or [], body.get("vong") or nt.VONG_MAC_DINH,
            tai_lieu=body.get("tai_lieu") if "tai_lieu" in body else None,
            xep=body.get("xep") if isinstance(body.get("xep"), dict) else None,
            bo_xep=bool(body.get("bo_xep")),
            bat_cong=body.get("bat_cong") if "bat_cong" in body else None,
        )
    except nt.LoiNhacTruong as e:
        return _err(e)
    return {"ok": True, "viec": viec}


@router.get("/nhac-truong/viec/{vid}")
async def doc_viec(vid: str, brain: str = "brain"):
    try:
        viec = _kho(brain).doc_viec(vid)
    except nt.LoiNhacTruong as e:
        return _err(e, 404)
    dang = _DANG.get(_khoa_viec(brain, vid))
    song = bool(dang is not None and not dang.done())
    if not song:
        viec = _dong_neu_mat(_kho(brain), vid, song)
    out = dict(viec)
    out["song"] = song and viec.get("trang_thai") == "dang_chay"
    return {"ok": True, "viec": out}


def _html(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


@router.get("/nhac-truong/viec/{vid}/ket-qua", response_class=HTMLResponse)
async def trang_ket_qua(vid: str, brain: str = "brain"):
    """Trang in. Trình duyệt lưu thành PDF."""
    try:
        viec = _kho(brain).doc_viec(vid)
    except nt.LoiNhacTruong as e:
        return HTMLResponse(f"<p>{_html(str(e))}</p>", status_code=404)
    tieu = viec.get("tieu_de") or "Kết quả"
    than = nt.bien_ban(viec)
    vid_h = _html(vid)
    page = (
        "<!doctype html><html lang=\"vi\"><head><meta charset=\"utf-8\">"
        f"<title>{_html(tieu)}</title><style>"
        "body{font:15px/1.5 system-ui,sans-serif;margin:32px auto;max-width:720px;color:#111}"
        "h1{font-size:22px}pre{white-space:pre-wrap;font:inherit}"
        "a{color:#0b57d0}.nut{margin-top:16px}img,video{max-width:100%;height:auto;border-radius:8px}"
        "figure{margin:12px 0}figcaption{font-size:13px;color:#444}@media print{.nut{display:none}}"
        "</style></head><body>"
        f"<h1>{_html(tieu)}</h1>"
        f"<p>Biên bản trong brain: nhac-truong/viec/{vid_h}.md</p>"
        f"{_html_hang(viec, brain)}"
        f"<pre>{nt.html_lien(than)}</pre>"
        "<p class=\"nut\"><button onclick=\"print()\">Lưu PDF</button></p>"
        "<script>addEventListener('load',function(){setTimeout(function(){print()},300)})</script>"
        "</body></html>"
    )
    return HTMLResponse(page)


@router.get("/nhac-truong/viec/{vid}/tep")
async def tep_hang(vid: str, p: str = "", brain: str = "brain"):
    goc = Path(_kho(brain).goc).resolve()
    thu = (goc / "nhac-truong" / "viec" / vid / "hang").resolve()
    duong = (goc / (p or "")).resolve()
    if thu not in duong.parents or not duong.is_file():
        return JSONResponse({"ok": False, "error": "Không có file."}, status_code=404)
    return FileResponse(duong)


@router.delete("/nhac-truong/viec/{vid}")
async def xoa_viec(vid: str, brain: str = "brain"):
    khoa = _khoa_viec(brain, vid)
    dang = _DANG.get(khoa)
    if dang is not None and not dang.done():
        return JSONResponse({"ok": False, "error": "Việc đang chạy."}, status_code=409)
    try:
        nt.xoa_viec(_kho(brain), vid, force=True)
    except nt.LoiNhacTruong as e:
        return _err(e)
    return {"ok": True}


@router.post("/nhac-truong/viec/{vid}/chay")
async def chay_viec(vid: str, request: Request):
    body = {}
    try:
        body = await request.json()
    except Exception:
        body = {}
    brain = body.get("brain") or "brain"
    thu = bool(body.get("thu"))
    tu_dau = bool(body.get("tu_dau"))
    khoa = _khoa_viec(brain, vid)
    dang = _DANG.get(khoa)
    if dang is not None and not dang.done():
        return JSONResponse({"ok": False, "error": "Việc đang chạy."}, status_code=409)
    kho = _kho(brain)
    try:
        kho.doc_viec(vid)
    except nt.LoiNhacTruong as e:
        return _err(e, 404)

    if thu:
        try:
            ly = nt.chan_chay_thu(kho.doc_viec(vid))
            if ly:
                raise nt.LoiNhacTruong(ly)
            viec = await nt.chay(kho, vid, nt.noi_thu, ra_file=_ra_file_cho(brain), tu_dau=tu_dau)
        except nt.LoiNhacTruong as e:
            return _err(e)
        return {"ok": True, "viec": viec}

    bat_chay(brain, vid, tu_dau=tu_dau)
    return {"ok": True, "trang_thai": "dang_chay"}


async def _bao_cong(viec: dict) -> None:
    """Báo Telegram khi tới cổng duyệt. Im nếu chưa nối bot."""
    try:
        import config as cfgmod
        tg = cfgmod.read_settings().get("telegram") or {}
        raw = str(tg.get("chat_id") or "")
        ids = [x.strip() for x in raw.replace(";", ",").split(",") if x.strip()]
        if not (tg.get("enabled") and tg.get("token") and ids):
            return
        import httpx
        text = nt.tin_cong(viec)[:500]
        nut = nt.nut_duyet(viec)
        async with httpx.AsyncClient(timeout=8) as c:
            for cid in ids:
                payload = {"chat_id": cid, "text": text}
                if nut:
                    payload["reply_markup"] = nut
                r = await c.post(
                    f"https://api.telegram.org/bot{tg['token']}/sendMessage",
                    json=payload,
                )
                try:
                    if (r.json() if r.content else {}).get("ok"):
                        import main
                        await main._luu_tin_telegram_chu(cid, text)
                except Exception:
                    pass
    except Exception:
        return


@router.post("/nhac-truong/phong/{slug}/khuon")
async def dat_khuon(slug: str, request: Request):
    body = await request.json()
    try:
        phong = nt.dat_khuon(
            _kho(body.get("brain") or "brain"), slug,
            body.get("truong") or [], body.get("ten") or "",
        )
    except nt.LoiNhacTruong as e:
        return _err(e)
    return {"ok": True, "phong": phong}


@router.post("/nhac-truong/viec/{vid}/duyet")
async def duyet_viec(vid: str, request: Request):
    body = {}
    try:
        body = await request.json()
    except Exception:
        body = {}
    brain = (body or {}).get("brain") or "brain"
    try:
        nt.duyet(_kho(brain), vid, (body or {}).get("y") or "")
    except nt.LoiNhacTruong as e:
        return _err(e)
    bat_chay(brain, vid, tu_dau=False)
    return {"ok": True, "trang_thai": "dang_chay"}


@router.post("/nhac-truong/viec/{vid}/dung")
async def dung_viec(vid: str, request: Request):
    body = {}
    try:
        body = await request.json()
    except Exception:
        body = {}
    brain = (body or {}).get("brain") or "brain"
    kho = _kho(brain)
    try:
        viec = kho.doc_viec(vid)
    except nt.LoiNhacTruong as e:
        return _err(e, 404)
    viec["huy"] = True
    kho.luu_viec(viec)
    khoa = _khoa_viec(brain, vid)
    task = _DANG.get(khoa)
    if task is not None and not task.done():
        task.cancel()
        return {"ok": True, "trang_thai": "dang_dung"}
    viec["trang_thai"] = "dung"
    viec["huy"] = False
    viec["dang_lam"] = None
    if not (viec.get("ket_qua") or "").strip():
        viec["ket_qua"] = nt.ket_phan(viec)
    kho.luu_viec(viec)
    return {"ok": True, "viec": viec}


@router.post("/nhac-truong/viec/{vid}/chay-them")
async def chay_them(vid: str, request: Request):
    body = {}
    try:
        body = await request.json()
    except Exception:
        body = {}
    brain = body.get("brain") or "brain"
    khoa = _khoa_viec(brain, vid)
    dang = _DANG.get(khoa)
    if dang is not None and not dang.done():
        return JSONResponse({"ok": False, "error": "Việc đang chạy."}, status_code=409)
    kho = _kho(brain)
    thu = bool(body.get("thu"))
    comment = body.get("comment") or ""
    thu_tu = body.get("thu_tu") if isinstance(body.get("thu_tu"), list) else None
    if thu:
        try:
            viec = await nt.chay_them(
                kho, vid, nt.noi_thu, comment, thu_tu,
                body.get("phong_lai") or "", _ra_file_cho(brain),
            )
        except nt.LoiNhacTruong as e:
            return _err(e)
        return {"ok": True, "viec": viec}

    async def _nen():
        try:
            await nt.chay_them(
                kho, vid, lambda nguoi, prompt: (_DEPS.noi or _noi_that)(brain, nguoi, prompt),
                comment, thu_tu, body.get("phong_lai") or "", _ra_file_cho(brain),
            )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            _danh_loi(kho, vid, e)

    _DANG[khoa] = asyncio.create_task(_nen())
    return {"ok": True, "trang_thai": "dang_chay"}


@router.post("/nhac-truong/viec/{vid}/thu-tu")
async def thu_tu_viec(vid: str, request: Request):
    body = await request.json()
    try:
        viec = nt.dat_thu_tu_phong(_kho(body.get("brain") or "brain"), vid, body.get("phong") or [])
    except nt.LoiNhacTruong as e:
        return _err(e)
    return {"ok": True, "viec": viec}


@router.post("/nhac-truong/phong/{slug}/icon")
async def icon_phong(slug: str, request: Request):
    body = await request.json()
    try:
        phong = nt.luu_icon(_kho(body.get("brain") or "brain"), slug, body.get("data") or "")
    except nt.LoiNhacTruong as e:
        return _err(e)
    return {"ok": True, "phong": phong}


@router.post("/nhac-truong/phong/{slug}/nguoi/{ns}/avatar")
async def avatar_nguoi(slug: str, ns: str, request: Request):
    body = await request.json()
    try:
        kq = nt.luu_avatar(
            _kho(body.get("brain") or "brain"), slug, ns, body.get("data") or "",
        )
    except nt.LoiNhacTruong as e:
        return _err(e)
    return {"ok": True, "phong": kq["phong"], "van_phong": kq["van_phong"]}


def _danh_loi(kho, vid: str, e: Exception) -> None:
    """Việc kẹt dang_chay nếu task nền chết giữa chừng. Ghi lỗi để trang thôi xoay."""
    try:
        viec = kho.doc_viec(vid)
    except Exception:
        return
    if viec.get("trang_thai") != "dang_chay":
        return
    viec["trang_thai"] = "loi"
    viec["loi_chay"] = str(e) or "Việc dừng giữa chừng."
    kho.luu_viec(viec)


async def _noi_that(brain: str, nguoi: dict, prompt: str) -> str:
    """Một lượt, mức chỉ đọc. Không tool gửi tin hay chi tiền."""
    from claude_cli import claude_engine
    import aux_engine

    root = _DEPS.brain_root(brain or "brain")
    # Không nhắc lại tên/tính cách/skill — đã có trong prompt user (tránh nhân token).
    sysprompt = (
        "Bạn đang nói trong Nhạc trưởng.\n"
        "Câu NOI ngắn, nêu ý chính. Sửa thì dùng PATCH (chỉ phần lệch). Tạo bản mới thì FILE đủ.\n"
        "Không viết lại cả bài khi chỉ vài điểm lỗi. Hết lượt mà file chưa xong: đúng một dòng CON_TIEP.\n"
        "Không gửi tin, không đăng, không chi tiền, không bảo người khác tự đi làm.\n"
    )
    nguon = nt.loi_nguon(nt.vai_doc(nguoi, prompt))
    if nguon:
        sysprompt += "\n" + nguon + "\n"
    agent = (nguoi.get("agent") or "").strip()
    if agent and _DEPS.doc_agent:
        meta, body = _DEPS.doc_agent(brain, agent)
        if body or meta:
            sysprompt += f"\nVai trợ lý gốc {meta.get('name') or agent}: {meta.get('role') or ''}\n{body}\n"
    c = claude_engine(system_prompt=sysprompt, cwd=root, tag="nhac-truong", allowed_tools=["Read"])
    c.javis_mode = "suggest"
    c.javis_vault = root
    try:
        c = aux_engine.swap(c, mode="suggest", tag="nhac-truong", spec=aux_engine.research_spec())
    except Exception as e:
        raise nt.LoiNoi(f"Chưa gọi được model: {type(e).__name__}") from e
    async def _hoi(cau: str) -> tuple[str, str]:
        tra, loi = "", ""
        async for ev in c.query(cau):
            kind = ev.get("type")
            if kind == "final":
                tra = ev.get("content") or tra
            elif kind == "text" and not tra:
                tra = ev.get("content") or ""
            elif kind == "error":
                loi = ev.get("content") or loi
        return tra, loi

    out, err = await _hoi(prompt)
    if not (out or "").strip():
        raise nt.LoiNoi(err or "Model không trả lời.")
    goi = nt.doc_goi(out)
    duoc = nt.vai_doc(nguoi, prompt)
    if goi and goi["ten"] in duoc and not nt.doc_quyet(out)["quyet"] and not nt.doc_nhan(out):
        ket = await _chay_doc(brain, goi)
        tiep = (
            prompt
            + "\n\nKẾT QUẢ TOOL " + goi["ten"] + ":\n"
            + ket
            + "\nViết bản của lượt này. Không gọi tool lần hai. "
            + "Nếu kết quả nói chưa nối hoặc không có số, ghi rõ chưa có số liệu, không bịa."
        )
        out2, err2 = await _hoi(tiep)
        if (out2 or "").strip():
            return out2
        if err2:
            raise nt.LoiNoi(err2)
    return out


async def _chay_doc(brain: str, goi: dict) -> str:
    """Một tool đọc. Không nối thì nói thẳng, không trả số bịa."""
    ten = goi.get("ten") or ""
    q = (goi.get("q") or "").strip() or "tài liệu liên quan"
    if ten == "phap_che":
        import phap_che
        try:
            kq = phap_che.search(_DEPS.brain_root(brain or "brain"), q, top_k=3)
        except Exception as e:
            return f"Không tra được kho pháp chế: {type(e).__name__}. Không bịa điều luật."
        hits = kq.get("local") or []
        if not hits:
            return "Kho pháp chế không có đoạn khớp. Không bịa điều luật."
        dong = []
        for h in hits[:3]:
            dong.append(f"- {h.get('path') or 'nguon'}: {str(h.get('excerpt') or '')[:400]}")
        return "\n".join(dong)
    if ten == "van_hanh":
        return "Chưa có kết nối CIS/CMS. Không bịa sĩ số hay số lớp."
    if ten == "web":
        return await _doc_mcp("tavily", "web", q, ("search",))
    if ten == "drive":
        return await _doc_mcp("google-workspace", "drive", q, ("drive",))
    return "Tool đọc không có trong danh sách được phép."


async def _doc_mcp(connector_id: str, loai: str, q: str, manh: tuple) -> str:
    import mcp_store
    co = any(
        c.get("connector_id") == connector_id and c.get("enabled")
        for c in mcp_store.list_connections()
    )
    nhan = "Tavily" if loai == "web" else "Google Drive"
    if not co:
        return f"Chưa nối {nhan}. Không bịa số liệu từ nguồn này."
    try:
        import asyncio
        import mcp_client
        conn = next(
            c for c in mcp_store.resolved(enabled_only=True)
            if c.get("connector_id") == connector_id
        )
        spec = mcp_client._conn_spec(conn)
        tools = await asyncio.wait_for(mcp_client.pool.list_tools(spec), 12)
        ten = _chon_tool_doc(tools, manh)
        if not ten:
            return f"Đã nối {nhan} nhưng không thấy tool đọc. Không bịa số liệu."
        raw = await asyncio.wait_for(
            mcp_client.pool.call_tool(spec, ten, {"query": q}), 20)
    except Exception as e:
        return f"Không gọi được {nhan}: {type(e).__name__}. Không bịa số liệu."
    text = str(raw or "").strip()
    if not text or text.startswith("ERROR:"):
        return f"{nhan} không trả nội dung. Không bịa số liệu."
    return text[:1500]


def _chon_tool_doc(tools, manh: tuple) -> str:
    for t in tools or []:
        ten = t.get("name") if isinstance(t, dict) else str(t or "")
        low = ten.lower()
        if not ten or any(k in low for k in ("delete", "create", "update", "send", "trash")):
            continue
        if all(m in low for m in manh) and any(k in low for k in ("search", "list", "find", "get", "read")):
            return ten
        if manh == ("search",) and "search" in low:
            return ten
    return ""
