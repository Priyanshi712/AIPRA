"""

AI Personal Research Agent - Enhanced Version
Coordinates research planning, searching, and analysis
"""

import re
from itertools import chain, zip_longest
from typing import Dict, List, Any
from evidence import (SUMMARY_WORDS, excerpt_answer, matching_passage, rank_sources,
                      researcher_subject, supported_statements)
from llm import GeminiError, create_research_plan, analyze_sources, extractive_analyze_sources
from search import get_search_engine, enrich_sources_with_content, normalize_url


def select_sources(batches: list, limit: int, question: str = "", *, researcher=False) -> list:
    """Interleave search rankings, discarding duplicates and empty evidence."""
    sources = []
    seen_urls = set()
    for item in chain.from_iterable(zip_longest(*batches)):
        if not item:
            continue
        url = (item.get("url") or "").strip()
        snippet = (item.get("snippet") or "").strip()
        if not url.startswith(("https://", "http://")) or normalize_url(url) in seen_urls or not snippet:
            continue
        seen_urls.add(normalize_url(url))
        source = {"url": url, "title": item.get("title") or url, "snippet": snippet}
        if not researcher and item.get("content"):
            source["content"] = item["content"]
        sources.append(source)
    return rank_sources(sources, question, limit, researcher=researcher)


def insufficient(subject: str) -> dict:
    return {"summary": f"Insufficient verified information. {subject}", "findings": []}


def finding_limit(depth: str) -> int:
    return {"Quick": 4, "Standard": 6, "Deep": 8}.get(depth, 6)


def run_research_agent(question: str, depth: str = "Standard", num_sources: int = 6) -> Dict[str, Any]:
    """
    Main research orchestration function
    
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
    query_count = {"Quick": 2, "Standard": 3, "Deep": 5}.get(depth, 3)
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
        sources = select_sources([matches], num_sources, question, researcher=True)
        if not sources:
            answer = insufficient(f"I couldn't link {name} to this topic. Check the name or provide a paper title.")
        else:
            try:
                answer = analyze_sources(question, sources, depth)
            except GeminiError:
                answer = excerpt_answer(question, sources, finding_limit(depth))
                if not answer:
                    answer = insufficient(f"I couldn't confirm a contribution by {name}.")
                    sources = []
    else:
        answer, sources, queries = research_topic(engine, question, depth, query_count, num_sources)

    return build_result(question, depth, num_sources, answer, sources, queries)


def build_result(question, depth, num_sources, answer, sources, queries):
    """Keep the short answer, expanded report and exported source numbers in sync."""
    summary = answer["summary"]
    findings = list(answer["findings"])
    report_depth = {"Quick": "Quick Overview", "Deep": "Deep Analysis"}.get(depth, depth)
    extra = extractive_analyze_sources(question, sources, report_depth) if sources else {}
    limit = finding_limit(depth)
    if sources and not researcher_subject(question):
        for item in extra["findings"]:
            if len(findings) >= limit:
                break
            text = item["text"]
            body = text.rsplit(" [", 1)[0].strip()
            if body and body not in summary and not any(body in f for f in findings):
                findings.append(text)
    findings = findings[:limit]
    raw = []
    for idx, text in enumerate(findings, 1):
        refs = [int(n) for group in re.findall(r"\[([\d, ]+)\]", text)
                for n in re.findall(r"\d{1,4}", group) if 1 <= int(n) <= len(sources)]
        raw.append({"id": idx, "text": text, "display": text, "source_ids": refs})
    details = answer.get("detailed_analysis") or extra.get("detailed_analysis", "")
    comparison = answer.get("source_comparison") or extra.get("source_comparison", "")
    conclusion = answer.get("conclusion") or summary
    report = f"# Research Report: {question}\n\n## Executive Summary\n{summary}\n\n## Key Findings\n"
    report += "\n".join(f"- {finding}" for finding in findings)
    report += f"\n\n## Detailed Analysis\n{details}\n\n## Source Comparison & Limitations\n{comparison}"
    report += f"\n\n## Conclusion\n{conclusion}\n\n## References\n"
    report += "\n".join(f"[{i}] {s['title']} ({s['url']})" for i, s in enumerate(sources, 1))
    return {
        "query": question, "summary": summary, "findings": findings,
        "sources": sources, "total_sources": len(sources), "report": report,
        "depth": depth, "source_target": num_sources, "search_queries_used": queries,
        "insufficient_evidence": not sources, "findings_count": len(findings),
        "raw_findings": raw, "detailed_analysis": details,
        "source_comparison": comparison, "conclusion": conclusion,
    }


def research_topic(engine, question, depth, query_count, num_sources):
    answer_mode = "basic" if depth == "Quick" else "advanced"
    gemini_error = None
    try:
        plan_depth = {"Quick": "Quick Overview", "Deep": "Deep Analysis"}.get(depth, depth)
        queries = create_research_plan(question, num_queries=query_count, depth=plan_depth)["queries"]
    except GeminiError as error:
        queries = [question]
        gemini_error = error

    # Only the original question's answer can stand in for a failed synthesis.
    target = min(num_sources, 4) if depth == "Quick" else num_sources
    primary, direct_answer = engine.search_with_answer(question, target, answer_mode)
    batches = [primary]
    for query in queries[1:]:
        try:
            batches.append(engine.search(query, target))
        except RuntimeError:
            continue
    sources = select_sources(batches, target, question)
    if not sources:
        return insufficient("No retrieved source matched this question closely enough."), [], queries

    sources = enrich_sources_with_content(sources, max_workers=5, timeout=4)
    if gemini_error is None:
        try:
            answer = analyze_sources(question, sources, depth)
        except GeminiError as error:
            gemini_error = error
    if gemini_error is not None:
        primary_urls = {normalize_url(item["url"]) for item in primary if item.get("url")}
        primary_sources = [s for s in sources if normalize_url(s["url"]) in primary_urls]
        statements = supported_statements(direct_answer, primary_sources)
        if statements:
            answer = short_answer(statements)
            if depth != "Quick" and not answer["findings"]:
                answer = excerpt_answer(question, sources, finding_limit(depth), answer["summary"])
        else:
            answer = excerpt_answer(question, sources, finding_limit(depth))
            if not answer:
                return insufficient("I couldn't substantiate an answer from the returned sources."), [], queries

    return answer, sources, queries


async def run_research_agent_async(question: str, depth: str = "Standard", num_sources: int = 6) -> Dict[str, Any]:
    """
    Asynchronous compatibility wrapper for research agent.
    """
    return run_research_agent(question, depth, num_sources)


def extract_findings_from_report(report: str, sources: List[Dict[str, Any]] = None) -> List[str]:
    """
    Extract distinct key findings from the report markdown with guaranteed fallback.
    """
    findings = []
    
    # 1. Look specifically within Key Findings section
    if "## Key Findings" in report:
        findings_sec = report.split("## Key Findings", 1)[1]
        next_sec = re.split(r"\n##\s+", findings_sec)[0]
        lines = findings_sec.splitlines()
    else:
        lines = report.splitlines()

    current_finding = []
    
    for line in lines:
        stripped = line.strip()
        
        # Stop if we hit the next major markdown header
        if stripped.startswith("## ") and current_finding:
            break

        # Match bullet points or numbered lists
        bullet_match = re.match(r"^(?:[-*•]\s+|\d+[\.)]\s+)(.+)$", stripped)
        if bullet_match:
            if current_finding:
                text = " ".join(current_finding).strip()
                if len(text) > 20:
                    findings.append(text)
                current_finding = []
            current_finding.append(bullet_match.group(1).strip())
        elif current_finding:
            if stripped and not stripped.startswith("#"):
                current_finding.append(stripped)
            else:
                text = " ".join(current_finding).strip()
                if len(text) > 20:
                    findings.append(text)
                current_finding = []

    if current_finding:
        text = " ".join(current_finding).strip()
        if len(text) > 20:
            findings.append(text)

    # Format markdown bold labels: **Label**: to <strong>Label</strong>:
    formatted_findings = []
    for f in findings:
        formatted = re.sub(r"\*\*(.*?)\*\*[:\-]?\s*", r"<strong>\1</strong>: ", f)
        # Style citations [1], [2]
        formatted = re.sub(r"\[(\d+)\]", r"<span style='color:#5f8fff; font-weight:600;'>[\1]</span>", formatted)
        formatted_findings.append(formatted)

    # Guaranteed fallback: if parsing yielded 0 findings but sources are present
    if not formatted_findings and sources:
        for idx, s in enumerate(sources[:6], 1):
            title = s.get("title", f"Source {idx}")
            snippet = s.get("content") or s.get("snippet") or ""
            clean_s = snippet.strip()
            if clean_s:
                sentence = clean_s.split(".")[0].strip()
                if len(sentence) > 30:
                    formatted_findings.append(
                        f"<strong>{title}</strong>: {sentence}. <span style='color:#5f8fff; font-weight:600;'>[{idx}]</span>"
                    )

    return formatted_findings


def short_answer(statements: list[str]) -> dict:
    """Keep a short explanation together, moving further detail into findings."""
    parts = list(dict.fromkeys(statements))
    count = 1
    while count < min(3, len(parts)) and len(" ".join(parts[:count + 1]).split()) <= SUMMARY_WORDS:
        count += 1
    return {"summary": " ".join(parts[:count]), "findings": parts[count:]}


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
