"""Video dubbing MVP: upload a clip, get it back translated and lip-synced.

Setup:
    pip install gradio requests
    export HEYGEN_API_KEY=your_key      # PowerShell: $env:HEYGEN_API_KEY="your_key"
    python app.py
"""
import os
import tempfile
import time

import gradio as gr
import requests

API = "https://api.heygen.com/v3"
HEADERS = {"x-api-key": os.environ.get("HEYGEN_API_KEY", "")}
FALLBACK_LANGUAGES = ["English", "French", "Spanish", "Hindi", "Japanese"]
MAX_MB = 32  # direct upload limit; check HeyGen's docs for larger files
TIMEOUT_MIN = 30


def api(method, path, **kwargs):
    r = requests.request(method, API + path, headers=HEADERS, timeout=300, **kwargs)
    if not r.ok:
        raise gr.Error(f"HeyGen returned {r.status_code}: {r.text[:300]}")
    return r.json()["data"]


def languages():
    try:
        return api("GET", "/video-translations/languages")["languages"]
    except Exception:
        return FALLBACK_LANGUAGES


def dub(video, language, precision, consent, progress=gr.Progress()):
    if not HEADERS["x-api-key"]:
        raise gr.Error("Set HEYGEN_API_KEY, then restart the app.")
    if not video:
        raise gr.Error("Upload a video first.")
    if not consent:
        raise gr.Error("Confirm you have permission from everyone speaking.")
    if os.path.getsize(video) > MAX_MB * 1024 * 1024:
        raise gr.Error(f"Use a video under {MAX_MB} MB.")

    progress(0.1, desc="Uploading")
    with open(video, "rb") as f:
        asset = api("POST", "/assets", files={"file": (os.path.basename(video), f, "video/mp4")})

    progress(0.2, desc="Starting translation")
    job = api("POST", "/video-translations", json={
        "video": {"type": "asset_id", "asset_id": asset["asset_id"]},
        "output_languages": [language],
        "mode": "precision" if precision else "speed",
    })
    job_id = job["video_translation_ids"][0]
    print("Job ID:", job_id)  # keep this in case the app closes mid-render

    deadline = time.time() + TIMEOUT_MIN * 60
    while time.time() < deadline:
        status = api("GET", f"/video-translations/{job_id}")
        if status["status"] == "completed":
            break
        if status["status"] == "failed":
            raise gr.Error(status.get("failure_message") or "Translation failed.")
        progress(0.5, desc=f"Translating ({status['status']}), this can take a while")
        time.sleep(10)
    else:
        raise gr.Error(f"Still running. Check job {job_id} in HeyGen.")

    progress(0.9, desc="Downloading")
    out = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
    with requests.get(status["video_url"], stream=True, timeout=300) as r:
        r.raise_for_status()
        for chunk in r.iter_content(1 << 20):
            out.write(chunk)
    out.close()
    return out.name


choices = languages()

with gr.Blocks(title="Video dubber") as demo:
    gr.Markdown("# Video dubber\nUpload a clip and pick a language.")
    with gr.Row():
        with gr.Column():
            video = gr.Video(label="Original", sources=["upload"])
            language = gr.Dropdown(choices, value=choices[0], label="Translate to")
            precision = gr.Checkbox(label="Better lip sync (slower, costs more)")
            consent = gr.Checkbox(label="I have permission from everyone speaking in this video")
            button = gr.Button("Translate video", variant="primary")
        output = gr.Video(label="Translated")
    button.click(dub, [video, language, precision, consent], output)

if __name__ == "__main__":
    demo.queue().launch()
