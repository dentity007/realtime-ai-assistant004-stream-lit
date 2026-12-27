"""Tests for app.py. Microphone, Whisper and TTS are faked; the LLM is a local stub server.

Run from the repository root: pytest tests
"""
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import pyttsx3
import requests
import streamlit as st
import whisper
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")
NOTES = {"summary": "Ship on Friday.", "actions": [{"task": "Ship", "assignee": "Sam", "due": "Friday"}]}


class StubLLM(BaseHTTPRequestHandler):
    reply = json.dumps(NOTES)
    status = 200
    rejects_json_object = False
    seen = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        StubLLM.seen.append((self.path, self.headers.get("Authorization"), body))
        payload = json.dumps({"choices": [{"message": {"content": StubLLM.reply}}]}).encode()
        rejected = StubLLM.rejects_json_object and "response_format" in body
        self.send_response(400 if rejected else StubLLM.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


@pytest.fixture
def llm(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), StubLLM)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    StubLLM.reply, StubLLM.status, StubLLM.seen = json.dumps(NOTES), 200, []
    StubLLM.rejects_json_object = False
    monkeypatch.setenv("LLM_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
    yield StubLLM
    server.shutdown()
    server.server_close()


@pytest.fixture(autouse=True)
def fake_hardware(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # the temporary recording is written here
    for name in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "XAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    pyaudio = MagicMock(paInt16=8)
    mic = pyaudio.PyAudio.return_value
    mic.get_default_input_device_info.return_value = {"index": 0}
    mic.get_sample_size.return_value = 2
    mic.open.return_value.read.return_value = b"\x00\x00" * 1024
    monkeypatch.setitem(sys.modules, "pyaudio", pyaudio)
    model = MagicMock()
    model.transcribe.return_value = {"text": " we ship on friday"}
    monkeypatch.setattr(whisper, "load_model", lambda *args, **kwargs: model)
    monkeypatch.setattr(pyttsx3, "init", MagicMock())
    st.cache_resource.clear()


def record():
    """Open the app and press the record button once."""
    page = AppTest.from_file(APP, default_timeout=60).run()
    page.button[0].click().run()
    assert not page.exception
    return page


def test_clip_is_summarized_by_the_local_server(llm):
    page = record()
    assert not page.error
    assert page.text_area[0].value.strip() == "Ship on Friday."
    table = page.dataframe[0].value
    assert list(table.columns) == ["Task", "Assignee", "Due"]
    assert table.values.tolist() == [["Ship", "Sam", "Friday"]]
    path, auth, body = llm.seen[0]
    assert (path, auth, body["model"]) == ("/v1/chat/completions", None, "llama3.1:8b")
    assert "we ship on friday" in body["messages"][0]["content"]


def test_default_server_is_local_even_with_a_cloud_key(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "dummy")
    post = MagicMock(side_effect=requests.ConnectionError)
    monkeypatch.setattr(requests, "post", post)
    record()
    assert post.call_args.args[0] == "http://localhost:11434/v1/chat/completions"
    assert "Authorization" not in post.call_args.kwargs["headers"]


def test_unreachable_server_is_reported(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:1/v1")
    page = record()
    message = page.error[0].value
    assert "http://127.0.0.1:1/v1" in message and "LLM_BASE_URL" in message
    assert page.text_area[0].value == ""


def test_http_error_names_the_model(llm):
    llm.status = 404
    message = record().error[0].value
    assert "404" in message and "LLM_MODEL" in message


def test_json_is_read_from_a_chatty_reply(llm):
    llm.reply = "Sure:\n```json\n" + json.dumps(NOTES) + "\n```"
    assert record().text_area[0].value.strip() == "Ship on Friday."


def test_odd_action_values_do_not_break_the_table(llm):
    llm.reply = json.dumps({"summary": "s", "actions": [{"task": "t", "assignee": ["A", "B"]}, "junk"]})
    page = record()
    assert not page.error
    assert page.dataframe[0].value.values.tolist() == [["t", "['A', 'B']", ""]]


def test_unusable_reply_is_an_error(llm):
    llm.reply = "no json here"
    assert "llama3.1:8b" in record().error[0].value


def test_recording_is_deleted(llm, tmp_path):
    record()
    assert not (tmp_path / "temp_audio.wav").exists()


@pytest.mark.parametrize("reply", [None, "", "{}", '{"Summary": "x"}', '{"summary": {"text": "x"}, "actions": []}'])
def test_reply_without_summary_text_is_an_error(llm, reply):
    llm.reply = reply
    page = record()
    assert "llama3.1:8b" in page.error[0].value
    assert page.text_area[0].value == ""


def test_nothing_to_summarize_is_said(llm):
    llm.reply = json.dumps({"summary": "", "actions": []})
    page = record()
    assert not page.error
    assert "nothing to summarize" in page.warning[0].value


def test_server_that_rejects_json_object_is_asked_again_without_it(llm):
    llm.rejects_json_object = True
    assert record().text_area[0].value.strip() == "Ship on Friday."
    assert ["response_format" in body for _, _, body in llm.seen] == [True, False]


def test_streamlit_stays_on_this_machine_without_usage_statistics():
    shown = subprocess.run(
        [sys.executable, "-m", "streamlit", "config", "show"],
        cwd=Path(APP).parent, capture_output=True, text=True, timeout=60, check=True,
    ).stdout.splitlines()
    assert 'address = "localhost"' in shown
    assert "gatherUsageStats = false" in shown
