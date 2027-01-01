"""

AI Personal Research Agent - Enhanced Version
Coordinates research planning, searching, and analysis
"""

import asyncio
import re
from itertools import chain, zip_longest
from typing import Dict, List, Any
from evidence import matching_passage, researcher_subject
from llm import GeminiError, create_research_plan, analyze_sources
from search import get_search_engine


def select_sources(batches: list, limit: int) -> list:
    """Interleave search rankings, discarding duplicates and empty evidence."""
    sources = []
    seen_urls = set()
    for item in chain.from_iterable(zip_longest(*batches)):
        if not item:
            continue
        url = (item.get("url") or "").strip()
        snippet = (item.get("snippet") or "").strip()
        if not url.startswith(("https://", "http://")) or url in seen_urls or not snippet:
            continue
        seen_urls.add(url)
        sources.append({"url": url, "title": item.get("title") or url, "snippet": snippet})
        if len(sources) == limit:
            break
    return sources


async def run_research_agent_async(question: str, depth: str = "Standard", num_sources: int = 6) -> Dict[str, Any]:
    """
    Main research orchestration function (async version for better performance)
    
    Args:
        question: User's research question
        depth: Research depth ("Quick Overview", "Standard", "Deep Analysis")
        num_sources: Number of sources to retrieve
    
    Returns:
        Dictionary with research findings, sources, and summary
    """
    
    question = question.strip()
    if not question:
        raise ValueError("Please enter a research question.")
    depth = {"Quick Overview": "Quick", "Deep Analysis": "Deep"}.get(depth, depth)
    query_count = {"Quick": 1, "Standard": 3, "Deep": 5}.get(depth, 3)
    engine = get_search_engine()
    subject = researcher_subject(question)
    if subject:
        name, topic = subject
        # Never use a provider's precomputed answer built from unfiltered hits.
        query = question.replace(name, f'"{name}"', 1)
        queries = [query]
        hits = engine.search(query, max(num_sources, 10))
        matches = []
        for hit in hits:
            passage = matching_passage(hit, name, topic)
            if passage:
                matches.append({**hit, "snippet": passage})
        sources = select_sources([matches], num_sources)
        if not sources:
            answer = {
                "summary": (
                    f"Insufficient verified information. I couldn't find a source linking "
                    f"{name} to the subject of your question. "
                    "Check the spelling or provide an affiliation or paper title."
                ),
                "findings": [],
            }
        else:
            try:
                answer = analyze_sources(question, sources, depth)
            except GeminiError:
                # Keep each excerpt traceable to its own displayed source.
                excerpts = [f'“{s["snippet"]}” [{i}]' for i, s in enumerate(sources, 1)]
                answer = {"summary": excerpts[0], "findings": excerpts[1:6]}
    else:
        answer, sources, queries = research_topic(engine, question, depth, query_count, num_sources)

    summary, findings = answer["summary"], answer["findings"]
    report = "## Executive Summary\n" + summary + "\n\n## Key Findings\n"
    report += "\n".join(f"- {finding}" for finding in findings)
    return {
        "query": question, "summary": summary, "findings": findings,
        "sources": sources, "total_sources": len(sources), "report": report,
        "depth": depth, "source_target": num_sources, "search_queries_used": queries,
        "insufficient_evidence": not sources,
    }


def research_topic(engine, question, depth, query_count, num_sources):
    answer_mode = "basic" if depth == "Quick" else "advanced"
    gemini_error = None
    try:
        queries = create_research_plan(question, num_queries=query_count)["queries"]
    except GeminiError as error:
        queries = [question]
        gemini_error = error

    # Only the original question's answer can stand in for a failed synthesis.
    primary, direct_answer = engine.search_with_answer(question, num_sources, answer_mode)
    batches = [primary]
    for query in queries[1:]:
        try:
            batches.append(engine.search(query, num_sources))
        except RuntimeError:
            continue
    sources = select_sources(batches, num_sources)
    if not sources:
        raise RuntimeError("No usable web sources were returned. Check your search API key and connection.")

    if gemini_error is None:
        try:
            answer = analyze_sources(question, sources, depth)
        except GeminiError as error:
            gemini_error = error
    if gemini_error is not None:
        if not direct_answer.strip():
            raise RuntimeError(f"{gemini_error} Search returned no alternative answer.") from None
        # Keep the answer and its original evidence together, including when
        # a secondary search turned up different results.
        sources = select_sources([primary], num_sources)
        if not sources:
            raise RuntimeError("The search answer had no usable supporting sources.")
        answer = split_search_answer(direct_answer)

    return answer, sources, queries


def run_research_agent(question: str, depth: str = "Standard", num_sources: int = 6) -> Dict[str, Any]:
    """
    Synchronous wrapper for research agent
    """
    return asyncio.run(run_research_agent_async(question, depth, num_sources))


def split_search_answer(text: str) -> dict:
    """Display the direct response first and keep supporting sentences intact."""
    sentences = re.split(r"(?<!\b[A-Z]\.)(?<=[.!?])\s+(?=[A-Z0-9])|\n+", text.strip())
    parts = [part.strip() for part in sentences if part.strip()]
    if len(parts) > 6:
        parts[5:] = [" ".join(parts[5:])]
    return {"summary": parts[0], "findings": parts[1:]}


def validate_research_result(result: Dict[str, Any]) -> bool:
    """
    Validate research result completeness
    """
    required_fields = ["query", "summary", "findings", "sources"]
    return all(field in result for field in required_fields)


# Example usage
if __name__ == "__main__":
    # Test the research agent
    test_query = "What are the latest developments in artificial intelligence?"
    result = run_research_agent(test_query, depth="Standard")
    
    print("=" * 80)
    print("RESEARCH RESULTS")
    print("=" * 80)
    print(f"Query: {result['query']}")
    print(f"\nSummary:\n{result['summary']}\n")
    print(f"Findings ({len(result['findings'])}):")
    for i, finding in enumerate(result['findings'], 1):
        print(f"  {i}. {finding}\n")
    print(f"Sources ({len(result['sources'])}):")
    for i, source in enumerate(result['sources'], 1):
        print(f"  {i}. {source['title']}")
        print(f"     {source['url']}\n")
