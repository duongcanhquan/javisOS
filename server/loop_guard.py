"""Server không bao giờ chạy trên uvloop (upstream 0.795.6, issue #2680).

uvicorn tự chọn uvloop khi gói đó có mặt (`uvicorn[standard]` cài sẵn trên Linux). uvloop mở tiến trình
con bằng fork trơn khi đang giữ GIL, rồi chạy code Python trong tiến trình con trước khi exec. Javis có
hàng chục luồng: đúng lúc fork mà một luồng giữ khoá thì tiến trình con chờ khoá đó mãi mãi, server
chờ theo. Cổng vẫn nhận kết nối nhưng không ai trả lời, Docker báo unhealthy. Loop asyncio gốc mở tiến
trình con không chạy Python sau fork.

uvicorn nạp `main` TRƯỚC khi dựng loop, nên gỡ uvloop khỏi bảng loop của uvicorn từ đây phủ mọi cách
khởi động (Dockerfile, install.sh, `python main.py`), kể cả `--loop uvloop` ghi tay.
"""
from __future__ import annotations

import sys


def keep_asyncio() -> bool:
    """Ép uvicorn dùng loop asyncio dù được yêu cầu gì. True khi áp được."""
    config = sys.modules.get("uvicorn.config")
    if config is None:
        return False       # `python main.py` lần nạp đầu hoặc test: uvicorn chưa phải bên nạp module này
    factories = getattr(config, "LOOP_FACTORIES", None)
    if isinstance(factories, dict) and factories.get("asyncio"):
        for name in ("auto", "uvloop"):
            factories[name] = factories["asyncio"]
        return True
    if "uvloop" not in sys.modules:
        sys.modules["uvloop"] = None   # uvicorn đời khác: `import uvloop` hỏng → tự lùi về asyncio
    return True
