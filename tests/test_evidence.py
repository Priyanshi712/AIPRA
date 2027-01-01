import json
import unittest
from unittest.mock import patch

import agent
from evidence import SUMMARY_WORDS, researcher_subject, supported_statements
from llm import GeminiError, IncompleteAnswer, analyze_sources, citation_supported
from search import SearchEngine


QUESTION = "What are the scientific contributions of Dr. Zorvian Kelmora in neural astrophysics?"


def hit(title, snippet, index=1):
    return {"title": title, "snippet": snippet, "url": f"https://example.org/{index}"}


class ResearchEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("agent.enrich_sources_with_content", side_effect=lambda rows, **kw: rows))
        self.enterContext(patch("agent.create_research_plan", side_effect=lambda question, **kw: {"queries": [question]}))
        self.engine = self.enterContext(patch("agent.get_search_engine")).return_value
        self.synthesize = self.enterContext(patch("agent.analyze_sources"))

    def test_unsupported_name_does_not_reuse_topic_results(self):
        self.engine.search.return_value = [
            hit("CV", "My neural astrophysics research involves galaxy formation simulations."),
            hit("Zorvian Kelmora", "Kelmora studies neural networks for speech recognition.", 2),
            hit("Zorvian Kelmora", QUESTION, 3),
            hit("Unrelated author", "Zorvian Kelmorason contributed to neural astrophysics.", 4),
        ]
        result = agent.run_research_agent(QUESTION)
        self.assertTrue(result["insufficient_evidence"])
        self.assertIn("Zorvian Kelmora", result["summary"])
        self.assertEqual((result["sources"], result["findings"]), ([], []))
        self.synthesize.assert_not_called()
        self.engine.search_with_answer.assert_not_called()

    def test_only_matching_evidence_is_sent_to_synthesis(self):
        useful = hit("Vera Rubin", "Rubin's observations provided evidence for dark matter.", 2)
        self.engine.search.return_value = [
            hit("Others", "Other astronomers have also studied dark matter."),
            useful, useful,
        ]
        self.synthesize.return_value = {"summary": "Supported [1]", "findings": []}
        question = "What did Dr. Vera Rubin discover about dark matter?"
        result = agent.run_research_agent(question, num_sources=1)
        self.synthesize.assert_called_once_with(question, [useful], "Standard")
        self.assertEqual(result["sources"], [useful])

    def test_provider_outage_cannot_reintroduce_unfiltered_answer(self):
        self.engine.search.return_value = [
            hit("Biography", "Vera Rubin studied the evidence for dark matter."),
            hit("Unrelated", "Other researchers investigated dark matter in galaxies.", 2),
        ]
        self.synthesize.side_effect = GeminiError("Unavailable")
        result = agent.run_research_agent("What did Vera Rubin discover about dark matter?")
        self.assertIn("Vera Rubin", result["summary"])
        self.assertIn("[1]", result["summary"])
        self.assertEqual(result["total_sources"], 1)

    def test_topic_questions_keep_the_existing_search_path(self):
        self.assertIsNone(researcher_subject("How did World War II end?"))
        self.engine.search_with_answer.return_value = ([hit("Sky", "Blue light scatters.")], "Light scatters.")
        self.synthesize.side_effect = GeminiError("Unavailable")
        result = agent.run_research_agent("Why is the sky blue?", depth="Quick")
        self.assertEqual(result["summary"], "Light scatters.")

    def test_name_boundaries(self):
        for question in (QUESTION, "What contributions has Dr. Zorvian Kelmora made to neural astrophysics?",
                         "What are Zorvian Kelmora's contributions to neural astrophysics?"):
            self.assertEqual(researcher_subject(question), ("Zorvian Kelmora", {"neural", "astrophysics"}))

    def test_prefers_institutional_evidence_and_removes_reposts(self):
        passage = "Vera Rubin measured galaxy rotation rates to study dark matter."
        self.engine.search.return_value = [
            dict(hit("Vera Rubin", passage), url="https://www.instagram.com/posts/1"),
            dict(hit("Vera Rubin", passage), url="https://example.org/copy"),
            dict(hit("Vera Rubin", passage), url="https://physics.example.edu/rubin"),
            hit("Vera Rubin", "# Vera Rubin discovered dark matter in galaxies.", 4),
        ]
        self.synthesize.side_effect = GeminiError("Unavailable")
        result = agent.run_research_agent("What did Vera Rubin discover about dark matter?")
        self.assertEqual([s["url"] for s in result["sources"]], ["https://physics.example.edu/rubin"])
        self.assertIn(passage, result["summary"])

    def test_irrelevant_results_do_not_support_a_provider_answer(self):
        self.engine.search_with_answer.return_value = (
            [hit("Computers", "A laptop can be used for research.")],
            "Yeast causes bread to rise.",
        )
        result = agent.run_research_agent("Why does yeast make bread rise?", depth="Quick")
        self.assertTrue(result["insufficient_evidence"])
        self.synthesize.assert_not_called()

    def test_citation_checks_are_per_sentence(self):
        sources = [hit("Flight", "The observatory opened in 2018."),
                   hit("Memory", "The laptop has 16 GB of RAM.")]
        self.assertTrue(citation_supported("The observatory opened in 2018 [1].", sources))
        for text in ("The observatory opened in 2018 [3].", "The observatory opened in 2020 [1].",
                     "The observatory opened in 2018 [2]. The laptop has 16 GB of RAM [1].",
                     "The observatory opened in 2018 [1]. The laptop has 16 GB of RAM."):
            self.assertFalse(citation_supported(text, sources))

    def test_grouped_citations_are_checked_per_sentence(self):
        sources = [hit("A", "The observatory opened in 2018."),
                   hit("B", "The observatory opened in 2018 after years of planning.")]
        for refs in ("[1, 2]", "[2,1]", "[1] [2]"):
            self.assertTrue(citation_supported(f"The observatory opened in 2018 {refs}.", sources))
        for refs in ("[1, 3]", "[0, 1]", "[1, nope]", "[1,]", "[1, 2]]"):
            self.assertFalse(citation_supported(f"The observatory opened in 2018 {refs}.", sources))
        self.assertFalse(citation_supported("The observatory opened in 2019 [1, 2].", sources))
        self.assertFalse(citation_supported("The observatory opened in 2018 [1, 2]. It closed in 2019.", sources))

    def test_negative_evidence_cannot_back_a_positive_claim(self):
        sources = [hit("Trial", "The trial ended. The treatment did not improve sleep.")]
        self.assertFalse(supported_statements("The treatment improved sleep.", sources))

    def test_short_answer_preserves_complete_sentences(self):
        first = "Fermentation produces carbon dioxide."
        second = "Gas trapped in the dough makes it rise."
        detail = "Additional evidence " * 30 + "appears here."
        answer = agent.short_answer([first, second, first, detail])
        self.assertEqual(answer["summary"], first + " " + second)
        self.assertLessEqual(len(answer["summary"].split()), SUMMARY_WORDS)
        self.assertEqual(answer["findings"], [detail])

    def test_ads_and_background_do_not_fill_findings_or_details(self):
        question = "How did Vera Rubin use galaxy rotation curves to provide evidence for dark matter?"
        evidence = "Rubin measured flat galaxy rotation curves that provided evidence of dark matter."
        hit1 = hit("Vera Rubin and dark matter", evidence)
        hit1["content"] = ("Vera Rubin was born in Philadelphia. "
                           "Get a free study pack on dark matter with 30 flashcards. "
                           "Rubin used galaxy rotation measurements to infer dark matter [4,7].")
        self.engine.search_with_answer.return_value = ([hit1], "")
        self.synthesize.return_value = {"summary": evidence, "findings": []}
        result = agent.run_research_agent(question)
        self.assertEqual(result["findings"], [])
        for text in (result["report"], result["sources"][0]["content"]):
            self.assertNotIn("Philadelphia", text)
            self.assertNotIn("flashcards", text)
            self.assertNotIn("[4,7]", text)
            self.assertIn("rotation", text)

    def test_incomplete_synthesis_reuses_original_evidence(self):
        sources = [hit("Bread", "Yeast releases carbon dioxide that makes bread rise.")]
        reply = json.dumps({"summary": "Yeast releases carbon dioxide that makes bread rise [1].",
                            "findings": []})
        with patch("llm.call_gemini", side_effect=[IncompleteAnswer(), reply]) as model:
            answer = analyze_sources("Why does bread rise?", sources)
        self.assertIn("carbon dioxide", answer["summary"])
        self.assertEqual(model.call_count, 2)
        self.assertIn(sources[0]["snippet"], model.call_args.args[0])

    def test_unsupported_summary_gets_one_retry_then_abstains(self):
        sources = [hit("Bread", "Yeast releases carbon dioxide that makes bread rise.")]
        with patch("llm.call_gemini", return_value='{"summary":"Bread costs 99 dollars [1]."}') as model:
            with self.assertRaises(GeminiError):
                analyze_sources("Why does bread rise?", sources)
        self.assertEqual(model.call_count, 2)

    def test_empty_search_is_distinct_from_search_outage(self):
        engine = SearchEngine()
        with patch.object(engine, "search_with_tavily", return_value=([], "")):
            self.assertEqual(engine.search(QUESTION), [])
        with patch.object(engine, "search_with_tavily", return_value=None), \
             patch.object(engine, "search_with_serper", return_value=[]), \
             patch.object(engine, "search_with_google_custom", return_value=[]), \
             patch.object(engine, "search_with_duckduckgo", return_value=[]), \
             patch.object(engine, "search_with_wikipedia", return_value=[]):
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                engine.search(QUESTION)
