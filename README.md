# AIPRA

**[Try what I’ve built so far → aipra-labs.streamlit.app](https://aipra-labs.streamlit.app/)**

<img align="right" src="assets/engine.svg" width="210" alt="">

When I read an AI answer, my first question is **“Where did that come from?”**

I’m building AIPRA to make that easier to check. Type a question, say it out loud, or upload a screenshot. AIPRA searches the web and puts citations next to the findings so you can follow the evidence as you read.

One of my most useful tests started with a bad result. I asked about a researcher’s contributions to astrophysics. AIPRA came back with CVs belonging to other people. The pages mentioned the right field, but who had actually done the work?

That’s why AIPRA now checks whether a source connects the researcher to the topic. When it can’t find that connection, it tells you what it couldn’t verify.

## Try two questions

Open the [live app](https://aipra-labs.streamlit.app/), choose **Standard**, and click **Analyze** after each question.

| Ask AIPRA | What to look for |
| --- | --- |
| How did Vera Rubin find evidence for dark matter? | Open a numbered citation. Does the source explain what Rubin measured? |
| What are the scientific contributions of Dr. Zorvian Kelmora in neural astrophysics? | Check whether any source names the researcher and describes the work. AIPRA should flag insufficient evidence if it can’t connect the two. |

“Insufficient verified information” means the search didn’t turn up enough evidence. The person or the work may still exist. Try adding a paper title or checking the spelling.

## What works today

- **Ask your way.** Type, record a question, or extract text from an image. You can edit the transcript or extracted text before you search.
- **Choose how far to dig.** Pick Quick, Standard, or Deep and set a target of 3–10 sources. Quick uses up to four sources for general questions. Relevance checks can leave you with fewer.
- **Inspect the answer.** Follow citations and open **Evidence and limitations** to see what the search turned up. AIPRA labels search summaries and source excerpts separately from Gemini answers.
- **Keep the useful parts.** Reopen recent questions, save favorites for the current session, or download a Markdown report with references.

## Run AIPRA locally

I’ve tested AIPRA with Python 3.12. Start by cloning the repository and creating a virtual environment.

```bash
git clone https://github.com/Priyanshi712/AIPRA.git
cd AIPRA
python -m venv .venv
```

Activate the environment with `.\.venv\Scripts\Activate.ps1` in Windows PowerShell or `source .venv/bin/activate` on macOS and Linux. Then install the dependencies and start the app.

```bash
python -m pip install -r requirements.txt
streamlit run app.py
```

### Optional search and AI settings

For Tavily search and Gemini answers, create a `.env` file in the project root. Add your own keys and restart Streamlit. Keep the file out of Git.

```dotenv
GEMINI_API_KEY="your-gemini-key"
GEMINI_MODEL="gemini-3.5-flash-lite"
TAVILY_API_KEY="your-tavily-key"
SERPER_API_KEY="your-serper-key" # optional
```

Without API keys, AIPRA can try DuckDuckGo and Wikipedia and use excerpts from relevant results. Availability and coverage vary.

### Voice and image input

Voice input uses your browser microphone and sends the recording to Google Web Speech for transcription. Image input uses Tesseract OCR. The cloud deployment installs Tesseract and FFmpeg through [packages.txt](packages.txt).

| Local system | Installation |
| --- | --- |
| macOS | `brew install tesseract ffmpeg` |
| Ubuntu or Debian | `sudo apt-get install tesseract-ocr ffmpeg` |
| Windows | Install [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) and make sure `tesseract` is on your PATH. |

## Deploy your own copy

1. Fork this repository and open [Streamlit Community Cloud](https://share.streamlit.io/).
2. Choose **Create app** and select your fork, the `main` branch, and `app.py`.
3. In **Advanced settings → Secrets**, enter the settings above using quoted values for the services you want to use.
4. Choose an available app URL and click **Deploy**.

## Explore the code

**AIPRA** stands for *Autonomous Intelligence Platform for Research & Analysis*. Follow a question through the project.

| Stage | Where to look |
| --- | --- |
| Capture the question | [app.py](app.py), [Voice_Input.py](Voice_Input.py), [Image_input.py](Image_input.py) |
| Plan and run searches | [agent.py](agent.py), [search.py](search.py) |
| Rank sources and check passages | [evidence.py](evidence.py) |
| Generate and check the answer | [llm.py](llm.py), [agent.py](agent.py) |

To see how AIPRA handles weak or unrelated sources, run the [evidence tests](tests/test_evidence.py).

```bash
python -m unittest discover -s tests
```
