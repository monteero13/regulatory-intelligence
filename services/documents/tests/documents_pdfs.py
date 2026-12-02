"""Builds small PDFs for tests with PyMuPDF (no binary fixtures needed)."""

import pymupdf


def make_pdf(
    pages: list[str],
    password: str | None = None,
    toc: list[tuple[int, str, int]] | None = None,
    title: str | None = None,
) -> bytes:
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=9)
    if toc:
        document.set_toc([list(entry) for entry in toc])
    if title:
        document.set_metadata({"title": title})
    if password:
        data: bytes = document.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password
        )
    else:
        data = document.tobytes()
    document.close()
    return data
