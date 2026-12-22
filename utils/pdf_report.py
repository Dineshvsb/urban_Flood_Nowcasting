"""Zero-dependency pure-Python PDF 1.4 tabular report builder (A4 Landscape)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Sequence

PAGE_W = 842  # A4 Landscape width in pt
PAGE_H = 595  # A4 Landscape height in pt
MARGIN_X = 36
TOP_Y = 552
BOTTOM_Y = 42
ROW_H = 18
ROWS_PER_PAGE = 22


def _pdf_escape(text: Any) -> str:
    """Escape text for PDF literal string parentheses using ASCII-safe Latin-1 subset."""
    raw = str(text if text is not None else "—")
    safe = raw.encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _truncate(text: Any, max_chars: int) -> str:
    s = str(text if text is not None else "—").replace("\r", " ").replace("\n", " ").strip()
    if not s:
        s = "—"
    return s if len(s) <= max_chars else s[: max(1, max_chars - 2)] + ".."


def build_tabular_pdf(
    title: str,
    subtitle: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
) -> bytes:
    """Generate a valid multi-page PDF 1.4 binary containing a styled tabular report."""
    col_count = max(1, len(headers))
    usable_w = PAGE_W - 2 * MARGIN_X
    col_w = usable_w / col_count
    max_chars = max(8, int(col_w / 4.4))
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    chunks: list[Sequence[Sequence[Any]]] = (
        [rows[i : i + ROWS_PER_PAGE] for i in range(0, len(rows), ROWS_PER_PAGE)]
        if rows
        else [[]]
    )
    total_pages = len(chunks)

    page_streams: list[bytes] = []
    for page_idx, chunk in enumerate(chunks, start=1):
        cmds: list[str] = []

        # Dark navy title banner (#101B2D) + cyan accent rule (#22C7D9)
        cmds.append("0.063 0.106 0.176 rg")
        cmds.append(f"{MARGIN_X} {TOP_Y - 38} {usable_w} 48 re f")
        cmds.append("0.133 0.780 0.851 rg")
        cmds.append(f"{MARGIN_X} {TOP_Y - 41} {usable_w} 3 re f")

        # Title & subtitle text
        cmds.append("0.973 0.980 0.988 rg")
        cmds.append(f"BT /F2 14 Tf {MARGIN_X + 12} {TOP_Y - 12} Td ({_pdf_escape(title)}) Tj ET")
        cmds.append("0.580 0.639 0.722 rg")
        cmds.append(f"BT /F1 8 Tf {MARGIN_X + 12} {TOP_Y - 28} Td ({_pdf_escape(subtitle)}) Tj ET")

        # Meta line
        meta_text = f"Generated: {generated_at}   |   Total Records: {len(rows)}   |   Page {page_idx} of {total_pages}"
        cmds.append("0.20 0.25 0.33 rg")
        cmds.append(f"BT /F1 8 Tf {MARGIN_X} {TOP_Y - 58} Td ({_pdf_escape(meta_text)}) Tj ET")

        # Table header bar (#142338)
        y = TOP_Y - 82
        cmds.append("0.078 0.137 0.220 rg")
        cmds.append(f"{MARGIN_X} {y} {usable_w} {ROW_H + 3} re f")
        cmds.append("0.973 0.980 0.988 rg")
        for c_idx, head in enumerate(headers):
            tx = MARGIN_X + c_idx * col_w + 4
            cmds.append(f"BT /F2 7.5 Tf {tx:.1f} {y + 6} Td ({_pdf_escape(_truncate(head, max_chars))}) Tj ET")

        # Table rows
        if not chunk:
            y -= ROW_H + 4
            cmds.append("0.40 0.45 0.52 rg")
            cmds.append(f"BT /F1 9 Tf {MARGIN_X + 8} {y + 5} Td (No database records matched the selected report filters.) Tj ET")
        else:
            for r_idx, row in enumerate(chunk):
                y -= ROW_H
                if r_idx % 2 == 1:
                    cmds.append("0.945 0.960 0.976 rg")
                    cmds.append(f"{MARGIN_X} {y} {usable_w} {ROW_H} re f")
                cmds.append("0.82 0.85 0.89 RG 0.4 w")
                cmds.append(f"{MARGIN_X} {y} m {MARGIN_X + usable_w} {y} l S")
                cmds.append("0.10 0.14 0.20 rg")
                for c_idx in range(col_count):
                    val = row[c_idx] if c_idx < len(row) else ""
                    tx = MARGIN_X + c_idx * col_w + 4
                    cmds.append(f"BT /F1 7 Tf {tx:.1f} {y + 5.5} Td ({_pdf_escape(_truncate(val, max_chars))}) Tj ET")

        # Footer
        cmds.append("0.45 0.50 0.58 rg")
        cmds.append(
            f"BT /F1 7 Tf {MARGIN_X} {BOTTOM_Y - 14} Td "
            f"({_pdf_escape('Urban Flood Nowcasting System - Smart City Disaster Intelligence (Actual MySQL Export)')}) Tj ET"
        )

        page_streams.append("\n".join(cmds).encode("latin-1"))

    # Assemble PDF objects with accurate xref byte offsets
    objects: list[bytes] = []
    # 1: Catalog, 2: Pages (placeholder filled below), 3: Helvetica, 4: Helvetica-Bold
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    page_obj_ids: list[int] = []
    font_regular_id = 3
    font_bold_id = 4
    next_id = 5

    # Reserve slots for pages + content streams
    page_entries: list[tuple[int, int, bytes]] = []
    for stream in page_streams:
        pid = next_id
        cid = next_id + 1
        next_id += 2
        page_obj_ids.append(pid)
        page_entries.append((pid, cid, stream))

    kids = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects.append(f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {len(page_obj_ids)} >>\nendobj\n".encode("latin-1"))
    objects.append(b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")
    objects.append(b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n")

    for pid, cid, stream in page_entries:
        page_obj = (
            f"{pid} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] "
            f"/Resources << /Font << /F1 {font_regular_id} 0 R /F2 {font_bold_id} 0 R >> >> "
            f"/Contents {cid} 0 R >>\nendobj\n"
        ).encode("latin-1")
        content_obj = (
            f"{cid} 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("latin-1")
            + stream
            + b"\nendstream\nendobj\n"
        )
        objects.append(page_obj)
        objects.append(content_obj)

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("latin-1"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(out)
