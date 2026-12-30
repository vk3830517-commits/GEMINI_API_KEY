import json
import os
import re
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from google import genai
from google.genai import types
from pydantic import BaseModel
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import NoTranscriptFound, TranscriptsDisabled

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
  raise ValueError("GEMINI_API_KEY set nahi hai!")

client = genai.Client(api_key=GEMINI_API_KEY)

app = FastAPI(title="Vairagi pdf Backend")

# CORS enable taaki aapka website (Acord/Netlify) ise call kar sake
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class GenerateRequest(BaseModel):
  youtube_url: str
  language: str = "Hinglish"
  quantity: str = "all"


def extract_video_id(url: str) -> Optional[str]:
  patterns = [
      r"(?:v=|\/)([0-9A-Za-z_-]{11}).*",
      r"youtu\.be\/([0-9A-Za-z_-]{11})",
      r"shorts\/([0-9A-Za-z_-]{11})",
  ]
  for pattern in patterns:
    match = re.search(pattern, url)
    if match:
      return match.group(1)
  return None


def get_transcript(video_id: str) -> str:
  try:
    transcript_list = YouTubeTranscriptApi.list_transcripts(video_id)
    try:
      transcript = transcript_list.find_transcript(["hi", "en", "en-IN"])
    except NoTranscriptFound:
      transcript = next(iter(transcript_list))
    data = transcript.fetch()
    return " ".join([item["text"] for item in data])
  except TranscriptsDisabled:
    raise HTTPException(
        status_code=400, detail="Is video par captions/subtitles band hain."
    )
  except Exception as e:
    raise HTTPException(
        status_code=400, detail=f"Transcript nikalne mein error: {str(e)}"
    )


@app.get("/")
def home():
  return {"status": "ok", "message": "Vairagi pdf Backend live hai!"}


@app.post("/generate")
def generate_notes(req: GenerateRequest):
  video_id = extract_video_id(req.youtube_url)
  if not video_id:
    raise HTTPException(
        status_code=400, detail="Sahi YouTube video link paste karein."
    )

  transcript_text = get_transcript(video_id)
  if len(transcript_text) > 30000:
    transcript_text = transcript_text[:30000]

  qty_rule = (
      "JITNE BHI important MCQs aur Long Questions is poore lecture se ban"
      " sakte hain, sabhi cover karo."
      if req.quantity.lower() == "all"
      else f"Kam se kam {req.quantity} MCQs aur 5 Long Questions banao."
  )

  prompt = f"""
Tum ek expert Indian teacher ho. Neeche diye gaye YouTube lecture transcript ko padh kar SIRF 2 sections banao:
1. MCQs (4 options aur sahi answer)
2. Long Questions & Answers (point-wise, exam-oriented)

Language: {req.language}
Quantity rule: {qty_rule}

Output STRICTLY is JSON format mein dena:
{{
  "title": "Lecture ka short title",
  "mcqs": [
    {{
      "question": "Question?",
      "options": ["Option A", "Option B", "Option C", "Option D"],
      "answer": "Option A"
    }}
  ],
  "long_questions": [
    {{
      "question": "Long question?",
      "answer": "Detailed answer..."
    }}
  ]
}}

Transcript:
{transcript_text}
"""

  try:
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.3,
        ),
    )
    return {"video_id": video_id, "data": json.loads(response.text)}
  except Exception as e:
    raise HTTPException(status_code=500, detail=f"AI error: {str(e)}")
