# ClipForge AI — private auto-clipping MVP

This is a starter web app for turning a video file you own or have permission to edit into several vertical clips.

## What works
- Upload MP4/MOV/MKV/WEBM files (up to 2 GB at the Flask layer; hosting limits may be lower).
- Transcribe speech with the OpenAI Whisper API.
- If `GEMINI_API_KEY` is set, ask Gemini to select engaging, distinct moments from the transcript.
- Without Gemini, choose speech-dense windows as a basic fallback (not true viral-moment understanding).
- Render 9:16 1080x1920 MP4 clips with FFmpeg.

## Important limitations
- This MVP processes uploaded video files. It does **not** download video from a YouTube URL or ingest an active YouTube Live stream. Use your own exported/downloaded source file where you have rights and platform permission.
- Burned-in animated captions, face tracking, cloud job queues, user accounts, and persistent storage are not included yet.
- API keys are required for transcription; provider usage may cost money. Free quotas and model availability can change.
- For long videos, use a server with sufficient disk space, RAM, CPU and request timeouts. Free hosting tiers may not handle long jobs.

## Run locally
1. Install Python 3.11+ and FFmpeg.
2. `python -m venv .venv` then activate it.
3. `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and add API keys.
5. Export variables from `.env` (or use `python-dotenv` by adding `from dotenv import load_dotenv; load_dotenv()` near the top of `app.py`).
6. `python app.py` and open `http://localhost:5000`.

## Docker
Build with `docker build -t clipforge-ai .` and run with environment variables for your API keys. Do not commit `.env` or publish API keys.

## YouTube links / live streams
Direct YouTube URL-to-file extraction is intentionally not implemented. For a production version, use an authorized source workflow (for example, the channel owner's original recording or an official/authorized media export) and verify YouTube/API terms and copyright permissions before processing.
