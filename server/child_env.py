"""Môi trường tiến trình con nhận từ server: mọi thứ, TRỪ khoá riêng của Javis.

Theo upstream 0.713.0 (Harness2#37). Container Javis giữ mật khẩu admin (`JAVIS_ADMIN_PASSWORD`),
token pool của org (`JAVIS_ORG_POOL_TOKEN`) và token Watchtower. Engine CLI (Claude Code, Codex,
Grok, Antigravity) và MCP stdio từng nhận nguyên bản sao môi trường đó: agent chạy `env` lúc gỡ lỗi
là chép chúng vào transcript, gửi sang nhà cung cấp model và nằm lại trong lịch sử chat.

Không phải sandbox: tiến trình con cùng user OS vẫn đọc được file state của Javis.
Chỉ chặn khoá của CHÍNH Javis. Khoá bên thứ ba (`*_API_KEY`...) vẫn đi qua như cũ vì engine
và MCP của người dùng có thể đang chạy bằng khoá đặt trong môi trường.
"""
from __future__ import annotations

import os
import re
from typing import Mapping, Optional

OWN_SECRETS = frozenset({
    "JAVIS_ADMIN_PASSWORD",        # docker-compose / org_docker: mật khẩu admin dashboard
    "WATCHTOWER_TOKEN",            # docker-compose: nút Cập nhật gửi cho Watchtower
    "WATCHTOWER_HTTP_API_TOKEN",
})
_CREDENTIAL = re.compile(r"(?:^|_)(?:API_?KEY|KEY|TOKEN|SECRET|PASSWORD|PASSWD|PASSPHRASE|CREDENTIALS?|COOKIE|"
                         r"PRIVATE_KEY|ACCESS_KEY|AUTH)(?:_|$)")


def is_own_secret(name: str) -> bool:
    """Khoá của Javis hoặc file deploy (gồm mọi `JAVIS_*` trông như khoá, vd JAVIS_ORG_POOL_TOKEN)."""
    n = str(name or "").upper()
    return n in OWN_SECRETS or (n.startswith("JAVIS_") and bool(_CREDENTIAL.search(n[len("JAVIS_"):])))


def for_engine(base: Optional[Mapping[str, str]] = None) -> dict:
    """Môi trường cho engine CLI / MCP stdio: của server (hoặc `base`) bỏ khoá riêng của Javis."""
    src = os.environ if base is None else base
    return {k: v for k, v in src.items() if not is_own_secret(k)}


def blanked(base: Optional[Mapping[str, str]] = None) -> dict:
    """Cho launcher luôn chép môi trường server và chỉ cho ghi đè tên (Claude Agent SDK):
    mỗi khoá riêng của Javis thành chuỗi rỗng."""
    src = os.environ if base is None else base
    return {k: "" for k in src if is_own_secret(k)}
