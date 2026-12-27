import streamlit as st
import pyaudio
import wave
import whisper
import requests
import pyttsx3
import pandas as pd
import numpy as np
import os
import torch
import json
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# --- Global Constants & Initialization ---
# Any OpenAI-compatible server. The default is a local Ollama, so transcripts stay on this machine.
LLM_BASE_URL = (os.getenv("LLM_BASE_URL") or "http://localhost:11434/v1").rstrip("/")
LLM_MODEL = os.getenv("LLM_MODEL") or "llama3.1:8b"
LLM_API_KEY = os.getenv("LLM_API_KEY")  # most local servers need none
LLM_TIMEOUT_SECONDS = 120  # a local model can take a while to load on first use
MODEL_RATE = 16000
FILENAME = "temp_audio.wav"

# --- Streamlit Session State Initialization ---
if "summary" not in st.session_state:
    st.session_state.summary = ""
if "actions" not in st.session_state:
    st.session_state.actions = pd.DataFrame(columns=["Task", "Assignee", "Due"])

# --- Cache expensive resources ---
@st.cache_resource
def load_whisper_model():
    """Loads the Whisper model and caches it."""
    return whisper.load_model("base", device="cuda" if torch.cuda.is_available() else "cpu")

@st.cache_resource
def load_tts_engine():
    """Initializes the text-to-speech engine and caches it."""
    engine = pyttsx3.init()
    engine.setProperty('rate', 180)
    return engine

whisper_model = load_whisper_model()
tts_engine = load_tts_engine()

# --- Core Functions ---
def record_and_process():
    """Records a 5-second clip and processes it sequentially."""
    CHUNK = 1024
    FORMAT = pyaudio.paInt16
    CHANNELS = 1
    DURATION = 5
    
    p = pyaudio.PyAudio()
    
    try:
        # Step 1: Record Audio
        with st.spinner(f"🔴 Recording for {DURATION} seconds... Speak now!"):
            device_index = p.get_default_input_device_info()['index']
            stream = p.open(format=FORMAT, channels=CHANNELS, rate=MODEL_RATE, input=True,
                            input_device_index=device_index, frames_per_buffer=CHUNK)
            
            frames = []
            for _ in range(0, int(MODEL_RATE / CHUNK * DURATION)):
                data = stream.read(CHUNK)
                frames.append(data)
            
            stream.stop_stream()
            stream.close()

            with wave.open(FILENAME, 'wb') as wf:
                wf.setnchannels(CHANNELS)
                wf.setsampwidth(p.get_sample_size(FORMAT))
                wf.setframerate(MODEL_RATE)
                wf.writeframes(b''.join(frames))

        # Step 2: Process Audio
        with st.spinner("🧠 Transcribing and analyzing..."):
            result = whisper_model.transcribe(FILENAME, fp16=False)
            transcribed_text = result.get("text", "").strip()

            if not transcribed_text:
                st.warning("No speech detected. Please try recording again.")
                return

            st.write(f"**Transcribed:** *{transcribed_text}*")
            
            llm_response_text = query_llm(transcribed_text)
            if llm_response_text:
                update_ui_with_summary(llm_response_text)

    except Exception as e:
        st.error(f"An error occurred: {e}")
    finally:
        p.terminate()
        if os.path.exists(FILENAME):
            os.remove(FILENAME)  # do not keep the recording

def query_llm(text):
    """Sends transcription to the LLM and returns the response."""
    prompt = f'You are a meeting assistant. Summarize the following text and extract action items. Format your response as a JSON object with two keys: "summary" and "actions". The "actions" array should contain objects with "task", "assignee", and "due" keys. "summary" must be a single string.\n\nText: {text}'
    headers = {"Authorization": f"Bearer {LLM_API_KEY}"} if LLM_API_KEY else {}
    payload = {"model": LLM_MODEL, "messages": [{"role": "user", "content": prompt}],
               "response_format": {"type": "json_object"}}
    url = f"{LLM_BASE_URL}/chat/completions"
    try:
        response = requests.post(url, json=payload, headers=headers, timeout=LLM_TIMEOUT_SECONDS)
        if response.status_code == 400:
            del payload["response_format"]  # some servers do not accept "json_object"
            response = requests.post(url, json=payload, headers=headers, timeout=LLM_TIMEOUT_SECONDS)
    except requests.RequestException as e:
        st.error(f"No answer from the AI server at {LLM_BASE_URL} ({type(e).__name__}). Start it, or set LLM_BASE_URL.")
        return ""
    if not response.ok:
        st.error(f"The AI server at {LLM_BASE_URL} returned HTTP {response.status_code}. Check LLM_BASE_URL, LLM_MODEL (now {LLM_MODEL}) and LLM_API_KEY.")
        return ""
    try:
        content = response.json()['choices'][0]['message']['content']
        if not content:
            st.error(f"The model {LLM_MODEL} returned an empty reply. Try again or change LLM_MODEL.")
        return content or ""
    except (ValueError, KeyError, IndexError, TypeError):
        st.error(f"Unexpected reply from the AI server. Check that LLM_BASE_URL ({LLM_BASE_URL}) is an OpenAI-compatible /v1 URL.")
        return ""

def update_ui_with_summary(llm_output_str):
    """Parses the LLM response and updates the UI state."""
    try:
        # the model may wrap the JSON in prose or a code fence, and its field values are untrusted
        data = json.loads(llm_output_str[llm_output_str.index("{"):llm_output_str.rindex("}") + 1])
        new_summary = data.get("summary")
        if not isinstance(new_summary, str):
            raise ValueError('there is no "summary" text in it')
        actions_list = [
            {column: str(item.get(column.lower()) or "") for column in ("Task", "Assignee", "Due")}
            for item in data.get("actions") or [] if isinstance(item, dict)
        ]
        if not new_summary and not actions_list:
            st.warning("The model found nothing to summarize in that clip.")
        if new_summary:
            st.session_state.summary += f" {new_summary}\n"
            tts_engine.say(new_summary)
            tts_engine.runAndWait()
        if actions_list:
            new_actions_df = pd.DataFrame(actions_list)
            st.session_state.actions = pd.concat([st.session_state.actions, new_actions_df], ignore_index=True).drop_duplicates()
    except Exception as e:
        st.error(f"Could not read the reply from {LLM_MODEL} (change LLM_MODEL if this repeats): {e}")

# --- Streamlit UI ---
st.title("AI Meeting Assistant")
st.markdown("Click the button, speak for 5 seconds, and get a summary.")

if st.button("Record & Analyze (5 seconds)"):
    record_and_process()

st.text_area("Summary", value=st.session_state.summary, height=200)
st.dataframe(st.session_state.actions, use_container_width=True)
