from flask import Flask, request, send_file, jsonify
import requests, os, subprocess, uuid, asyncio
import edge_tts

app = Flask(__name__)

@app.route("/")
def home():
    return "News Renderer Running"

@app.route("/make-video", methods=["POST"])
def make_video():
    data = request.get_json(force=True)
    script = data.get("script", "")
    images = [u for u in data.get("images", []) if u and u.startswith("http")]
    if not script or len(images) == 0:
        return jsonify({"error": "need script + images"}), 400

    uid = str(uuid.uuid4())[:8]
    work = f"/tmp/{uid}"
    os.makedirs(work, exist_ok=True)

    # 1. TTS
    async def tts():
        comm = edge_tts.Communicate(script, "en-US-ChristopherNeural")
        await comm.save(f"{work}/audio.mp3")
    asyncio.run(tts())

    # 2. Download images
    img_paths = []
    for i, url in enumerate(images[:4]):
        p = f"{work}/img{i}.jpg"
        r = requests.get(url, timeout=20)
        open(p, "wb").write(r.content)
        img_paths.append(p)

    # 3. Make video with ffmpeg - each image 1/4 of audio duration
    # Get audio duration with ffprobe
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", f"{work}/audio.mp3"], capture_output=True, text=True)
    try:
        duration = float(probe.stdout.strip())
    except:
        duration = 20
    per = duration / len(img_paths)

    # Build concat list
    with open(f"{work}/list.txt", "w") as f:
        for p in img_paths:
            f.write(f"file '{p}'\nduration {per}\n")
        f.write(f"file '{img_paths[-1]}'\n")

    out = f"{work}/output.mp4"
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", f"{work}/list.txt", "-i", f"{work}/audio.mp3", "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2", "-shortest", out], check=True)

    return send_file(out, mimetype="video/mp4", as_attachment=True, download_name="news.mp4")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
