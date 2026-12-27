# Real-Time AI Meeting Assistant

<!-- current-status:start -->
## Current status

Last update applied: 2026-12-27.

**Changed in this update**

- Summaries come from your own OpenAI-compatible server; no cloud key is needed.
- The recording is deleted after use, unusable model replies now show a message, and the page is served to this computer only.
- Replaced a `.gitignore` that held a saved error page, and removed a workflow file with the same content. There is no CI.

**Checked**

- Python 3.12 on macOS (Apple silicon): 16 tests pass, with the microphone, Whisper and speech output faked.

**Not checked**

- A real microphone, LM Studio and vLLM.
- A full run after the latest change.
<!-- current-status:end -->

## Overview
This is a Streamlit-based application that transcribes live audio from your microphone, summarizes meeting content, and extracts action items using a local AI model.

## Features
- Records 5-second audio clips from your microphone.
- Transcribes audio using the Whisper model.
- Queries your local AI server for summaries and action items.
- Provides text-to-speech feedback.

## Installation
1. Clone the repository: `git clone https://github.com/yourusername/realtime-ai-assistant.git`
2. Navigate: `cd realtime-ai-assistant`
3. Create venv: `python3 -m venv venv`
4. Activate: `source venv/bin/activate`
5. Install: `pip install -r requirements.txt`
6. Start your AI server (see [Use your own local AI](#use-your-own-local-ai)).

## Use your own local AI
Summaries and action items come from an OpenAI-compatible server that you run. The default is Ollama on the same machine (`http://localhost:11434/v1`, model `llama3.1:8b`), so transcripts are not sent to any cloud service.

```bash
ollama pull llama3.1:8b   # one time
cp .env.example .env      # only needed to change the defaults
```

| Server | `LLM_BASE_URL` | `LLM_MODEL` |
|--------|----------------|-------------|
| Ollama | `http://localhost:11434/v1` | a tag from `ollama list` |
| LM Studio | `http://localhost:1234/v1` | the model identifier it shows |
| vLLM | `http://localhost:8000/v1` | the model name it was started with |

**AI server on another machine:** set `LLM_BASE_URL=http://<ai-server-ip>:11434/v1`. Ollama only listens to its own machine unless it is started with `OLLAMA_HOST=0.0.0.0`. LM Studio has a matching "Serve on Local Network" switch. These servers have no authentication by default, so expose them on trusted networks only.

The browser never contacts the AI server (the Streamlit process does), so no CORS or `OLLAMA_ORIGINS` setting is needed. `LLM_API_KEY` is only needed if your server asks for a key.

A hosted OpenAI-compatible service is used only if you set it explicitly, for example `LLM_BASE_URL=https://api.x.ai/v1`, `LLM_API_KEY=<your key>` and `LLM_MODEL=grok-3`. That sends your transcripts off your network. `XAI_API_KEY` on its own is no longer read.

The Whisper speech model is downloaded once from the internet on first use; transcription then runs on your machine. The recording is deleted after it is processed.

## Usage
- Run: `streamlit run app.py`. `.streamlit/config.toml` serves the page to this machine only and turns Streamlit's usage statistics off. Do not serve it to a network: anyone who can open the page can record from this machine's microphone.
- Click "Record & Analyze" to record and see results.

## Recent Updates
- Added audio recording.
- Enhanced UI and error handling.

## Contributing
- Fork and create a feature branch.
- Commit and open a pull request.

## License
[MIT] - Consult legal.

## Additional Setup
See [docs/setup.md](docs/setup.md).
