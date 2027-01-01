"""Cutting a document into passages (ingest.py). A passage is what the search returns and what an answer cites: it
must come from one page, fit the embedding model, and not lose a sentence that falls on a cut."""

from __future__ import annotations

from itertools import pairwise

from statesync import ingest


def _sentences(prefix: str, count: int) -> str:
    return " ".join(f"{prefix} sentence number {i} says something useful about suppliers." for i in range(count))


def test_chunks_never_cross_pages_and_ordinals_are_contiguous():
    pages = [{"page": 1, "text": _sentences("alpha", 30)}, {"page": 2, "text": _sentences("beta", 30)}]
    chunks = ingest.cut(pages)
    assert [c["ordinal"] for c in chunks] == list(range(len(chunks)))
    assert {c["page"] for c in chunks} == {1, 2}
    for chunk in chunks:
        assert ("alpha" in chunk["text"]) != ("beta" in chunk["text"])
        assert ("alpha" in chunk["text"]) == (chunk["page"] == 1)
    assert [c["page"] for c in chunks] == sorted(c["page"] for c in chunks)


def test_every_chunk_fits_the_budget():
    text = "\n\n".join(_sentences(f"p{i}", 9) for i in range(30))
    for chunk in ingest.cut([{"page": 1, "text": text}]):
        assert len(chunk["text"]) <= ingest.PASSAGE_CHARS


def test_consecutive_chunks_on_a_page_overlap_and_pages_do_not():
    pages = [{"page": 1, "text": _sentences("alpha", 80)}, {"page": 2, "text": _sentences("beta", 80)}]
    chunks = ingest.cut(pages)
    by_page = {p: [c for c in chunks if c["page"] == p] for p in (1, 2)}
    for group in by_page.values():
        assert len(group) > 2
        for prev, nxt in pairwise(group):
            head = nxt["text"].split("\n\n")[0]
            assert 0 < len(head) <= ingest.OVERLAP_CHARS
            assert prev["text"].rstrip().endswith(head)
    first_of_page_2 = by_page[2][0]["text"]
    assert "alpha" not in first_of_page_2 and "\n\n" not in first_of_page_2.split("sentence")[0]
    assert first_of_page_2.startswith("beta")


def test_short_fragments_are_dropped():
    pages = [{"page": 1, "text": "12"}, {"page": 2, "text": "Header\n\n" + _sentences("real", 2)}]
    chunks = ingest.cut(pages)
    assert len(chunks) == 1 and chunks[0]["page"] == 2 and chunks[0]["ordinal"] == 0
    assert ingest.cut([{"page": 1, "text": "   \n\n  "}]) == []


def test_a_paragraph_with_no_spaces_is_hard_cut():
    chunks = ingest.cut([{"page": 1, "text": "x" * 5000}])
    assert len(chunks) > 5000 // ingest.PASSAGE_CHARS
    assert all(len(c["text"]) <= ingest.PASSAGE_CHARS for c in chunks)
    assert sum(len(c["text"]) for c in chunks) == 5000


def test_text_files_keep_a_null_page_and_whitespace_is_collapsed():
    chunks = ingest.cut([{"page": None, "text": "Payment   terms\tare   net 30 days from the invoice date, always."}])
    assert chunks == [{"ordinal": 0, "page": None,
                       "text": "Payment terms are net 30 days from the invoice date, always."}]


def test_file_names_lose_their_path_and_control_characters():
    assert ingest.safe_filename("../../etc/passwd") == "passwd"
    assert ingest.safe_filename("C:\\Users\\me\\report.pdf") == "report.pdf"
    assert ingest.safe_filename("bad\x00na\x07me\n.txt") == "badname.txt"
    assert ingest.safe_filename("") == "document" and ingest.safe_filename("..") == "document"
    assert len(ingest.safe_filename("a" * 1000)) == ingest.FILENAME_MAX
    assert ingest.title_from("Q3_sales-report.pdf") == "Q3 sales report"
    assert ingest.title_from("___.pdf") == "Untitled document"
