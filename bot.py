

import os
import sys
import json
import asyncio
import requests
import edge_tts
from google import genai
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

VIDEO_TYPE = sys.argv[1] if len(sys.argv) > 1 else "short"

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
PIXABAY_API_KEY = os.environ["PIXABAY_API_KEY"]
YT_CLIENT_ID = os.environ["YT_CLIENT_ID"]
YT_CLIENT_SECRET = os.environ["YT_CLIENT_SECRET"]
YT_REFRESH_TOKEN = os.environ["YT_REFRESH_TOKEN"]

def generate_script():
    client = genai.Client(api_key=GEMINI_API_KEY)
    if VIDEO_TYPE == "short":
        length_instruction = "د یوټیوب شارټ (YouTube Short) لپاره د ۲۵ تر ۴۵ ثانیو (شاوخوا ۵۰ تر ۸۵ کلمو) په زړه پورې پښتو معلوماتي، تاریخي یا اسلامي کیسه ولیکه."
    else:
        length_instruction = "د یوټیوب اوږدې ویډیو لپاره د ۱۰ تر ۱۲ دقیقو (لږ تر لږه ۱۵۰۰ پښتو کلمو) یوه خورا مفصله، په زړه پورې پښتو معلوماتي، تاریخي یا اسلامي کیسه ولیکه چې څو برخې ولري."

    prompt = f"""
    {length_instruction}
    ځواب یوازې په JSON بڼه راکړه چې دا ۴ برخې ولري:
    {{
      "title": "د یوټیوب لپاره په زړه پورې پښتو سرلیک (تر ۸۰ تورو کم)",
      "description": "د ویډیو پښتو تشرېح او هشټګونه",
      "search_query": "2 simple English words for background video (e.g. nature mountains, night sky, desert dunes, ocean waves)",
      "script": "خالص پښتو متن چې لوستل کېږي (بې له سرلیک، ستورو، نمبرونو او اضافي نښو)"
    }}
    """
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    text = response.text.strip().replace("```json", "").replace("```", "").strip()
    return json.loads(text)

async def create_voice(text, output_audio):
    communicate = edge_tts.Communicate(text, "ps-AF-LatifNeural")
    await communicate.save(output_audio)

def download_videos(query, needed_duration):
    base_url = "https://" + "pixabay.com"
    params = {"key": PIXABAY_API_KEY, "q": query, "per_page": 15}
    res = requests.get(base_url, params=params).json()
    hits = res.get("hits", [])
    if not hits:
        params["q"] = "nature sky"
        res = requests.get(base_url, params=params).json()
        hits = res.get("hits", [])

    clips = []
    total_dur = 0
    target_w, target_h = (1080, 1920) if VIDEO_TYPE == "short" else (1920, 1080)

    for i, hit in enumerate(hits):
        if total_dur >= needed_duration:
            break
        video_url = hit["videos"]["medium"]["url"]
        fname = f"clip_{i}.mp4"
        with open(fname, "wb") as f:
            f.write(requests.get(video_url).content)

        clip = VideoFileClip(fname).without_audio()
        w, h = clip.size
        target_ratio = target_w / target_h
        current_ratio = w / h

        if current_ratio > target_ratio:
            new_w = int(h * target_ratio)
            clip = clip.crop(x_center=w/2, width=new_w)
        else:
            new_h = int(w / target_ratio)
            clip = clip.crop(y_center=h/2, height=new_h)

        clip = clip.resize((target_w, target_h))
        clips.append(clip)
        total_dur += clip.duration

    final_video = concatenate_videoclips(clips, method="compose")
    while final_video.duration < needed_duration:
        final_video = concatenate_videoclips([final_video, final_video], method="compose")
    return final_video.subclip(0, needed_duration)

def upload_to_youtube(file_path, title, description):
    token_url = "https://" + "googleapis.com"
    creds = Credentials(
        token=None,
        refresh_token=YT_REFRESH_TOKEN,
        token_uri=token_url,
        client_id=YT_CLIENT_ID,
        client_secret=YT_CLIENT_SECRET,
    )
    youtube = build("youtube", "v3", credentials=creds)
    if VIDEO_TYPE == "short" and "#Shorts" not in title:
        title = f"{title} #Shorts"

    body = {
        "snippet": {
            "title": title[:100],
            "description": description,
            "categoryId": "22"
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False
        }
    }
    media = MediaFileUpload(file_path, chunksize=1024*1024*5, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = request.execute()
    print("Uploaded Video ID:", response.get("id"))

def main():
    data = generate_script()
    audio_file = "voice.mp3"
    output_file = "final_video.mp4"

    asyncio.run(create_voice(data["script"], audio_file))
    audio = AudioFileClip(audio_file)
    video = download_videos(data["search_query"], audio.duration)
    final = video.set_audio(audio)
    final.write_videofile(output_file, fps=24, codec="libx264", audio_codec="aac", preset="ultrafast")

    upload_to_youtube(output_file, data["title"], data["description"])

if __name__ == "__main__":
    main()
