"""mcp-knowledge — Wikipedia, arXiv, Semantic Scholar.

Tools:
  - search_wikipedia(query, max_results)
  - get_wikipedia_article(title, full)
  - search_arxiv(query, max_results, category)
  - get_arxiv_paper(arxiv_id)
  - hf_daily_papers(topics, limit, date)
  - search_semantic_scholar(query, max_results)
  - get_paper_references(paper_id)

All APIs are free / public — no keys required.
"""
from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_SERVERS_ROOT = _HERE.parent
if str(_SERVERS_ROOT.parent) not in sys.path:
    sys.path.insert(0, str(_SERVERS_ROOT.parent))

from mcp_servers._core import tool_error, tool_result, get_json, get_xml
from mcp_servers._core.serve import make_server, run
from apps._ports import MCP_KNOWLEDGE_PORT  # noqa: E402

try:
    from apps._usage import track_call, classify_error
except Exception:  # noqa: BLE001 — tracking is optional, never block the server
    def track_call(*_a, **_k):  # type: ignore
        pass

    def classify_error(_exc):  # type: ignore
        return "error"

mcp = make_server("mcp-knowledge")

# ── Wikipedia ──────────────────────────────────────────────────────────
_WIKI_ACTION = "https://en.wikipedia.org/w/api.php"


@mcp.tool()
def search_wikipedia(query: str, max_results: int = 6) -> str:
    """Search Wikipedia for articles matching the query.

    Returns title, snippet, and a canonical article URL per match.

    Args:
        query: Search terms.
        max_results: Number of results (default 6, max 20).
    """
    try:
        data = get_json(_WIKI_ACTION, params={
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": min(max_results, 20),
            "format": "json",
        })
        hits = data.get("query", {}).get("search", [])
        results = [{
            "title":   h.get("title"),
            "snippet": _strip_html(h.get("snippet", "")),
            "url":     f"https://en.wikipedia.org/wiki/{h.get('title', '').replace(' ', '_')}",
        } for h in hits]
        track_call("wikipedia", app="mcp-knowledge")
        return tool_result({"results": results})
    except Exception as exc:
        track_call("wikipedia", app="mcp-knowledge", ok=False, code=classify_error(exc))
        return tool_error(f"Wikipedia search failed: {exc}", code="upstream")


@mcp.tool()
def get_wikipedia_article(title: str, full: bool = False) -> str:
    """Fetch a Wikipedia article by exact title.

    If full=False (default), returns the lead summary (a few paragraphs).
    If full=True, returns the full plain-text extract. Both use the Action API.

    Args:
        title: Exact Wikipedia article title (case-sensitive, spaces allowed).
        full: Whether to return the full article (default False — summary only).
    """
    return _wiki_article(title, full=full)


def _wiki_article(title: str, full: bool) -> str:
    # Both summary and full text go through the Action API (/w/api.php). The
    # REST /page/summary/ endpoint is aggressively rate-limited (429s, badly so
    # from shared cloud egress IPs); the Action API has far higher limits,
    # follows redirects ("india" -> "India"), and returns the canonical URL +
    # thumbnail in one call. exintro=1 limits the extract to the lead section.
    try:
        params = {
            "action": "query",
            "prop": "extracts|info|pageimages",
            "explaintext": 1,
            "inprop": "url",
            "piprop": "thumbnail",
            "pithumbsize": 320,
            "redirects": 1,
            "titles": title,
            "format": "json",
        }
        if not full:
            params["exintro"] = 1  # lead section only
        data = get_json(_WIKI_ACTION, params=params)
        pages = data.get("query", {}).get("pages", {})
        page = next(iter(pages.values())) if pages else {}
        if "pageid" not in page:  # missing/invalid title → Action API sets no pageid
            return tool_error(f"Wikipedia article not found: {title}", code="not_found")
        result = {
            "title":     page.get("title"),
            "url":       page.get("fullurl") or f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}",
            "thumbnail": (page.get("thumbnail") or {}).get("source"),
        }
        # Preserve the per-mode field name callers already expect.
        result["extract" if full else "summary"] = page.get("extract", "")
        track_call("wikipedia", app="mcp-knowledge")
        return tool_result(result)
    except Exception as exc:
        track_call("wikipedia", app="mcp-knowledge", ok=False, code=classify_error(exc))
        return tool_error(f"Wikipedia fetch failed: {exc}", code="upstream")


@mcp.tool()
def get_article_summary(title: str) -> str:
    """Fetch the lead summary of a Wikipedia article (a few paragraphs).

    Equivalent to get_wikipedia_article(title, full=False). Kept as a distinct
    tool because several apps semantically distinguish "summary" from "full
    sections" in their prompts.

    Args:
        title: Exact Wikipedia article title.
    """
    return _wiki_article(title, full=False)


@mcp.tool()
def get_article_sections(title: str) -> str:
    """Fetch the full plain-text content of a Wikipedia article, section by section.

    Equivalent to get_wikipedia_article(title, full=True). Use when the lead
    summary isn't detailed enough and the caller wants the whole article.

    Args:
        title: Exact Wikipedia article title.
    """
    return _wiki_article(title, full=True)


def _strip_html(s: str) -> str:
    import re
    return re.sub(r"<[^>]+>", "", s or "").strip()


@mcp.tool()
def get_related_articles(title: str, max_results: int = 8) -> str:
    """Fetch links to related articles from a Wikipedia page.

    Use this to discover closely related concepts and decide what to read next
    for broader context.

    Args:
        title: Exact Wikipedia article title.
        max_results: Maximum related titles to return (default 8).
    """
    try:
        data = get_json(_WIKI_ACTION, params={
            "action":    "query",
            "titles":    title,
            "prop":      "links",
            "pllimit":   min(max_results * 3, 30),
            "plnamespace": 0,
            "format":    "json",
        })
        pages = list((data.get("query", {}).get("pages") or {}).values())
        if not pages:
            return tool_result({"source": title, "related": []})
        from urllib.parse import quote
        related = [
            {
                "title": lnk.get("title", ""),
                "url":   f"https://en.wikipedia.org/wiki/{quote(lnk.get('title', '').replace(' ', '_'))}",
            }
            for lnk in pages[0].get("links", [])[:max_results]
        ]
        return tool_result({"source": title, "related": related})
    except Exception as exc:
        return tool_error(f"Wikipedia related-articles lookup failed: {exc}", code="upstream")


# ── Words (Datamuse) ───────────────────────────────────────────────────
_DATAMUSE = "https://api.datamuse.com/words"
_WORD_MODES = {"rhymes": "rel_rhy", "means_like": "ml", "sounds_like": "sl", "synonyms": "rel_syn"}


@mcp.tool()
def find_words(word: str, mode: str = "means_like", max_results: int = 10) -> str:
    """Find related English words: rhymes, synonyms, or words with a similar meaning or sound.

    Uses the free Datamuse API (no key). Handy for writing help: song lyrics, headlines, puzzles.

    Args:
        word: A word or short phrase, e.g. "moon" or "very happy".
        mode: "means_like" (default), "synonyms", "rhymes" or "sounds_like".
        max_results: How many words to return (1–50, default 10).
    """
    param = _WORD_MODES.get((mode or "").strip().lower())
    if not param:
        return tool_error(f"mode must be one of: {', '.join(_WORD_MODES)}.", code="bad_input")
    if not (word or "").strip():
        return tool_error("word must not be empty.", code="bad_input")
    try:
        rows = get_json(_DATAMUSE, params={param: word.strip(), "max": max(1, min(max_results, 50))})
    except Exception as exc:
        return tool_error(f"Datamuse failed: {exc}", code="upstream")
    words = [r["word"] for r in rows if r.get("word")]
    if not words:
        return tool_error(f"No {mode} found for '{word}'.", code="not_found")
    return tool_result({"word": word.strip(), "mode": mode, "results": words})


# ── arXiv ──────────────────────────────────────────────────────────────
_ATOM = "http://www.w3.org/2005/Atom"
_ARXIV_API = "https://export.arxiv.org/api/query"


@mcp.tool()
def search_arxiv(query: str, max_results: int = 6, category: str = "") -> str:
    """Search arXiv for recent papers matching a query.

    Returns title, authors, abstract excerpt, arXiv ID, and published date
    for each hit, sorted by most recent submission.

    Args:
        query: Search terms (e.g. "large language models reasoning").
        max_results: Number of papers to return (default 6, max 20).
        category: Optional arXiv category filter like "cs.AI", "cs.LG",
                  "stat.ML". Leave empty to search all.
    """
    search_q = f"all:{query}"
    if category:
        search_q = f"cat:{category} AND all:{query}"
    try:
        root = get_xml(_ARXIV_API, params={
            "search_query": search_q,
            "max_results": min(max_results, 20),
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        })
        entries = root.findall(f"{{{_ATOM}}}entry")
        if not entries:
            return tool_result({"results": [], "message": "No papers found."})
        results = []
        for e in entries:
            arxiv_id = (e.findtext(f"{{{_ATOM}}}id") or "").strip().split("/abs/")[-1]
            title   = (e.findtext(f"{{{_ATOM}}}title") or "").replace("\n", " ").strip()
            summary = (e.findtext(f"{{{_ATOM}}}summary") or "").replace("\n", " ").strip()
            results.append({
                "arxiv_id":  arxiv_id,
                "title":     title,
                "authors":   [a.findtext(f"{{{_ATOM}}}name") or "" for a in e.findall(f"{{{_ATOM}}}author")][:5],
                "abstract":  summary[:600] + ("…" if len(summary) > 600 else ""),
                "published": (e.findtext(f"{{{_ATOM}}}published") or "")[:10],
                "url":       f"https://arxiv.org/abs/{arxiv_id}",
                "pdf":       f"https://arxiv.org/pdf/{arxiv_id}",
            })
        return tool_result({"results": results})
    except Exception as exc:
        return tool_error(f"arXiv search failed: {exc}", code="upstream")


_HF_DAILY = "https://huggingface.co/api/daily_papers"


def _hf_paper(row: dict) -> dict:
    p = row.get("paper") or {}
    pid = str(p.get("id") or "").strip()
    summary = re.sub(r"\s+", " ", str(p.get("summary") or row.get("summary") or "")).strip()
    try:
        upvotes = int(p.get("upvotes") or 0)
    except (TypeError, ValueError):
        upvotes = 0
    return {
        "id": pid,
        "title": re.sub(r"\s+", " ", str(p.get("title") or row.get("title") or "")).strip(),
        "upvotes": upvotes,
        "summary": summary[:700] + ("…" if len(summary) > 700 else ""),
        "authors": [a.get("name", "") for a in (p.get("authors") or [])[:5] if isinstance(a, dict)],
        "keywords": list(p.get("ai_keywords") or [])[:8],
        "published": str(p.get("publishedAt") or "")[:10],
        "on_daily": str(p.get("submittedOnDailyAt") or row.get("publishedAt") or "")[:10],
        "url": f"https://huggingface.co/papers/{pid}",
        "arxiv_url": f"https://arxiv.org/abs/{pid}",
    }


def _matches(paper: dict, topics: list[str]) -> bool:
    if not topics:
        return True
    hay = " ".join([paper["title"], paper["summary"], " ".join(paper["keywords"])]).lower()
    return any(t.strip().lower() in hay for t in topics if t.strip())


@mcp.tool()
def hf_daily_papers(topics: list[str] | None = None, limit: int = 50, date: str = "") -> str:
    """Hugging Face Daily Papers: the papers the community picked today, most upvoted first.

    Each paper has an arXiv id, title, upvotes, summary, authors and links. Use `topics` to keep
    only papers whose title, summary or keywords mention one of the phrases (case-insensitive),
    e.g. ["agent", "LLM", "benchmark"]. The `ids` list holds the kept papers' ids, for watchers.

    Args:
        topics: Optional phrases to filter by; empty keeps every paper.
        limit: How many daily papers to fetch before filtering (default 50, max 100).
        date: Optional day as YYYY-MM-DD; empty means the latest daily list.
    """
    params: dict = {"limit": max(1, min(int(limit or 50), 100))}
    if date.strip():
        params["date"] = date.strip()
    try:
        rows = get_json(_HF_DAILY, params=params)
        if not isinstance(rows, list):
            return tool_error("Hugging Face returned an unexpected shape.", code="upstream")
        papers = [_hf_paper(r) for r in rows if isinstance(r, dict)]
        papers = [p for p in papers if p["id"] and _matches(p, topics or [])]
        papers.sort(key=lambda p: p["upvotes"], reverse=True)
        return tool_result({
            "count": len(papers),
            "topics": topics or [],
            "ids": [p["id"] for p in papers],
            "papers": papers,
        })
    except Exception as exc:
        return tool_error(f"Hugging Face daily papers failed: {exc}", code="upstream")


@mcp.tool()
def get_arxiv_paper(arxiv_id: str) -> str:
    """Fetch full metadata + abstract for a specific arXiv paper.

    arxiv_id looks like "2305.11206" or "2305.11206v2". Use this when the
    user pastes an arXiv URL or ID directly.

    Args:
        arxiv_id: The arXiv paper ID.
    """
    clean = arxiv_id.strip().split("/abs/")[-1].strip()
    try:
        root = get_xml(_ARXIV_API, params={"id_list": clean, "max_results": 1})
        entries = root.findall(f"{{{_ATOM}}}entry")
        if not entries:
            return tool_error(f"No paper found for ID: {arxiv_id}", code="not_found")
        e = entries[0]
        return tool_result({
            "arxiv_id":  clean,
            "title":     (e.findtext(f"{{{_ATOM}}}title") or "").replace("\n", " ").strip(),
            "authors":   [a.findtext(f"{{{_ATOM}}}name") or "" for a in e.findall(f"{{{_ATOM}}}author")],
            "abstract":  (e.findtext(f"{{{_ATOM}}}summary") or "").replace("\n", " ").strip(),
            "published": (e.findtext(f"{{{_ATOM}}}published") or "")[:10],
            "updated":   (e.findtext(f"{{{_ATOM}}}updated") or "")[:10],
            "categories":[c.get("term", "") for c in e.findall(f"{{{_ATOM}}}category")],
            "url":       f"https://arxiv.org/abs/{clean}",
            "pdf":       f"https://arxiv.org/pdf/{clean}",
        })
    except Exception as exc:
        return tool_error(f"arXiv fetch failed: {exc}", code="upstream")

# ── Books (Open Library) ───────────────────────────────────────────────

@mcp.tool()
def search_books(query: str, max_results: int = 5) -> str:
    """Search books by title, author or subject using Open Library (no API key).

    Returns title, authors, first publication year, number of editions and a link per book.

    Args:
        query: e.g. "the hobbit", "ursula le guin", "machine learning for beginners".
        max_results: How many books to return (1–20, default 5).
    """
    if not (query or "").strip():
        return tool_error("query must not be empty.", code="bad_input")
    try:
        data = get_json("https://openlibrary.org/search.json", params={
            "q": query.strip(),
            "limit": max(1, min(max_results, 20)),
            "fields": "title,author_name,first_publish_year,edition_count,key",
        })
    except Exception as exc:
        return tool_error(f"Open Library search failed: {exc}", code="upstream")
    books = [{
        "title":              d.get("title"),
        "authors":            d.get("author_name") or [],
        "first_publish_year": d.get("first_publish_year"),
        "editions":           d.get("edition_count"),
        "url":                f"https://openlibrary.org{d['key']}" if d.get("key") else None,
    } for d in data.get("docs") or []]
    if not books:
        return tool_error(f"No books found for '{query}'.", code="not_found")
    return tool_result({"query": query.strip(), "total_found": data.get("numFound"), "books": books})

# ── Semantic Scholar ───────────────────────────────────────────────────
_S2_API = "https://api.semanticscholar.org/graph/v1"
_S2_FIELDS = "title,authors,year,abstract,citationCount,url,externalIds,openAccessPdf"
_S2_REF_FIELDS = "title,authors,year,citationCount,url,externalIds"


@mcp.tool()
def search_semantic_scholar(query: str, max_results: int = 6) -> str:
    """Search Semantic Scholar for papers matching a query.

    Richer metadata than arXiv: citation counts, open-access links, and coverage
    beyond CS/ML (biology, medicine, social science). Use for highly-cited
    papers or when arXiv coverage is thin.

    Args:
        query: Search terms.
        max_results: Number of papers to return (default 6, max 20).
    """
    try:
        data = get_json(
            f"{_S2_API}/paper/search",
            params={"query": query, "limit": min(max_results, 20), "fields": _S2_FIELDS},
        )
        papers = data.get("data", [])
        if not papers:
            return tool_result({"results": [], "message": "No papers found."})
        results = []
        for p in papers:
            ext_ids = p.get("externalIds") or {}
            pdf_url = (p.get("openAccessPdf") or {}).get("url", "")
            arxiv_id = ext_ids.get("ArXiv", "")
            abstract = p.get("abstract") or ""
            results.append({
                "paper_id":       p.get("paperId", ""),
                "title":          p.get("title", ""),
                "authors":        [a.get("name", "") for a in (p.get("authors") or [])[:5]],
                "year":           p.get("year"),
                "abstract":       abstract[:600] + ("…" if len(abstract) > 600 else ""),
                "citation_count": p.get("citationCount", 0),
                "url":            p.get("url", ""),
                "arxiv_id":       arxiv_id,
                "arxiv_url":      f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else "",
                "pdf_url":        pdf_url,
            })
        return tool_result({"results": results})
    except Exception as exc:
        return tool_error(f"Semantic Scholar search failed: {exc}", code="upstream")


@mcp.tool()
def get_paper_references(paper_id: str) -> str:
    """Fetch the reference list of a Semantic Scholar paper.

    paper_id is the Semantic Scholar paperId from search results, or an arXiv
    ID, either bare (e.g. "2305.11206" or "2305.11206v2") or prefixed with
    "arXiv:" (e.g. "arXiv:2305.11206"). Returns up to 10 cited papers with
    title, authors, year, and citation count.

    Args:
        paper_id: Semantic Scholar paperId, "XXXX.XXXXX", or "arXiv:XXXX.XXXXX".
    """
    paper_id = paper_id.strip()
    m = re.fullmatch(r"(\d{4}\.\d{4,5})(v\d+)?", paper_id)
    if m:
        paper_id = f"arXiv:{m.group(1)}"
    try:
        data = get_json(
            f"{_S2_API}/paper/{paper_id}/references",
            params={"fields": _S2_REF_FIELDS, "limit": 10},
        )
        refs = [item.get("citedPaper", {}) for item in (data.get("data") or [])]
        results = []
        for p in refs:
            if not p.get("title"):
                continue
            ext_ids = p.get("externalIds") or {}
            arxiv_id = ext_ids.get("ArXiv", "")
            results.append({
                "title":          p.get("title", ""),
                "authors":        [a.get("name", "") for a in (p.get("authors") or [])[:3]],
                "year":           p.get("year"),
                "citation_count": p.get("citationCount", 0),
                "url":            p.get("url", ""),
                "arxiv_url":      f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else "",
            })
        return tool_result({"references": results})
    except Exception as exc:
        return tool_error(f"Semantic Scholar references failed: {exc}", code="upstream")


if __name__ == "__main__":
    run(mcp, MCP_KNOWLEDGE_PORT)
