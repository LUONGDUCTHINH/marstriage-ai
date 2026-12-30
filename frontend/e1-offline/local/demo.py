"""Loopback demo. No live page is supplied by the HOLD launcher."""

from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
PINS = {
    "E1.59.html": "d44887011a0a7c95341fc59b6c944775800b55dc35288c4ef382d6183a0d267c",
    "E1.59-results.zip": "f8b71951ba9effbef1d848d5cc3f677151fa1c656297e85d05d3a32c97b35b10",
}


def evidence():
    folder = HERE.parents[2] / "artifacts/e1_59"
    files = {}
    for name, pin in PINS.items():
        try:
            data = (folder / name).read_bytes()
        except OSError:
            return {}
        if sha256(data).hexdigest() != pin:
            return {}
        mime = (
            "application/zip" if name.endswith(".zip") else "text/html; charset=utf-8"
        )
        files["/" + name] = (data, mime)
    return files


def panel(source, saved, live):
    links = '<a href="/architecture.svg" target="_blank" rel="noopener">Sơ đồ kiến trúc ↗</a>'
    if saved:
        links += '<a href="/E1.59.html" target="_blank" rel="noopener">Kết quả AWS đã lưu ↗</a><span>Ảnh mới được xử lý trên máy</span>'
    if live:
        links += '<a href="/aws">Đăng nhập để phân tích trên AWS</a>'
    else:
        links += (
            "<span>Sydney · 13 tệp · Ảnh mẫu E1.59</span>"
            if saved
            else "<span>Chạy trên CPU</span>"
        )
    return source.replace(
        '<div id="choose">',
        '<div id="evidence">'
        + links
        + '</div><div id="choose"><img id="preview" alt="Vùng ảnh sẽ phân tích" hidden>',
    ).replace(
        '<button class="primary" id="pick">',
        '<button class="primary" id="analyze" hidden>Phân tích AI</button><button class="primary" id="pick">',
    )
