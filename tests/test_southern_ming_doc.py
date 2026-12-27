"""Structural checks for the Southern Ming emperors document."""

import re
from pathlib import Path

DOCUMENT = Path(__file__).resolve().parents[1] / "docs" / "southern-ming-emperors.md"
DATE_PATTERN = re.compile(r"^([0-9]{4})年([1-9]|1[0-2])月$")
EXPECTED_HEADER = "| 稱呼 | 姓名 | 即位前封號 | 年號 | 即位 | 終止 | 即位地 | 結局 |"


def _table_rows() -> list[list[str]]:
    lines = DOCUMENT.read_text(encoding="utf-8").splitlines()
    start = lines.index(EXPECTED_HEADER)
    rows = []
    for line in lines[start + 2 :]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.strip("|").split("|")])
    return rows


def test_document_exists_and_has_required_sections() -> None:
    assert DOCUMENT.is_file()
    text = DOCUMENT.read_text(encoding="utf-8")
    assert "## 一、稱帝者" in text
    assert "## 二、監國而未稱帝者" in text
    assert "## 三、存疑與爭議" in text
    assert "## 說明" in text


def test_first_section_has_exact_table_header() -> None:
    lines = DOCUMENT.read_text(encoding="utf-8").splitlines()

    assert EXPECTED_HEADER in lines
    header_index = lines.index(EXPECTED_HEADER)
    assert lines.index("## 一、稱帝者") < header_index < lines.index("## 二、監國而未稱帝者")
    assert lines[header_index + 1].startswith("| ")
    assert [cell.strip() for cell in lines[header_index].strip("|").split("|")] == [
        "稱呼",
        "姓名",
        "即位前封號",
        "年號",
        "即位",
        "終止",
        "即位地",
        "結局",
    ]


def test_table_rows_have_valid_dates_and_are_chronological() -> None:
    rows = _table_rows()

    assert len(rows) >= 3
    assert all(len(row) == 8 for row in rows)

    dates = []
    for row in rows:
        accession = DATE_PATTERN.fullmatch(row[4])
        ending = DATE_PATTERN.fullmatch(row[5])
        assert accession is not None
        assert ending is not None

        accession_year = int(accession.group(1))
        ending_year = int(ending.group(1))
        assert 1644 <= accession_year <= 1683
        assert 1644 <= ending_year <= 1683
        accession_key = (accession_year, int(accession.group(2)))
        ending_key = (ending_year, int(ending.group(2)))
        assert ending_key >= accession_key
        dates.append(accession_key)

    assert dates == sorted(dates)
