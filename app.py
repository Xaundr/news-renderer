from flask import Flask, request, send_file, jsonify
import requests, os, subprocess, uuid, asyncio, re, textwrap
import edge_tts
app = Flask(__name__)

@app.route("/")
def home(): return "Running"

def make_srt(script, duration, path):
    # Split script into short caption chunks (5-7 words)
    words = script.split()
    chunks = []
    for i in range(0, len(words), 6):
        chunks.append(" ".join(words[i:i+6]))
    per = duration / max(1, len(chunks))
    with open(path, "w") as f:
        for i, text in enumerate(chunks):
            start = i * per
            end = (i+1) * per
            def fmt(t):
                h=int(t//3600); m=int((t%3600)//60); s=int(t%60); ms=int((t%1)*1000)
                return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
            # Wrap to 2 lines, UPPER for readability
            wrapped = "\n".join(textwrap.wrap(text.upper(), width=28))
            f.write(f"{i+1}\n{fmt(start)} --> {fmt(end)}\n{wrapped}\n\n")

@app.route("/make-video", methods=["POST"])
def make_video():
    data = request.get_json(force=True)
    script = data.get("script","")
    title = data.get("title", script[:60])
    images = [u for u in data.get("images",[]) if u and u.startswith("http")]
    images = list(dict.fromkeys(images))
    if not script or not images: return jsonify({"error":"need script+images"}),400
    uid=str(uuid.uuid4())[:8]; work=f"/tmp/{uid}"; os.makedirs(work,exist_ok=True)

    async def tts():
        c=edge_tts.Communicate(script,"en-US-ChristopherNeural"); await c.save(f"{work}/audio.mp3")
    asyncio.run(tts())

    paths=[]
    for i,url in enumerate(images[:4]):
        try:
            p=f"{work}/img{i}.jpg"; r=requests.get(url,timeout=15); open(p,"wb").write(r.content); paths.append(p)
        except: pass
    if not paths: return jsonify({"error":"no images"}),400

    probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",f"{work}/audio.mp3"],capture_output=True,text=True)
    try: duration=float(probe.stdout.strip())
    except: duration=30
    per = duration / len(paths)

    # 1. Make SRT captions
    srt = f"{work}/caps.srt"
    make_srt(script, duration, srt)
    # Escape for ffmpeg subtitles filter
    srt_esc = srt.replace(":", "\\:")

    # 2. Make each clip with ZOOM IN + CAPTIONS
    clips=[]
    for i,p in enumerate(paths):
        clip=f"{work}/clip{i}.mp4"
        # zoompan: zoom 1.0 -> 1.15 slowly, 25fps
        # subtitles: yellow text with black border, bottom center
        vf = f"scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,zoompan=z='min(zoom+0.0012,1.18)':d={int(per*25)}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1280x720:fps=25,subtitles='{srt_esc}':force_style='FontName=DejaVu Sans,FontSize=22,PrimaryColour=&H00FFFF&,OutlineColour=&H80000000&,BorderStyle=1,Outline=2,Shadow=1,Alignment=2,MarginV=45'"
        # We need to trim audio per segment - use -ss
        subprocess.run(["ffmpeg","-y","-loop","1","-i",p,"-ss",str(i*per),"-t",str(per),"-i",f"{work}/audio.mp3","-vf",vf,"-map","0:v","-map","1:a","-preset","veryfast","-crf","28",clip],check=True,capture_output=True)
        clips.append(clip)

    # 3. Join with CROSSFADE (smooth shift)
    # Simple concat for now + xfade via filter if 2+ clips, use concat + fade
    # For reliability on free Render, use concat then add fade in/out
    with open(f"{work}/concat.txt","w") as f:
        for c in clips: f.write(f"file '{c}'\n")
    out=f"{work}/output.mp4"
    # Hook title: first 3 sec big text
    hook = re.sub(r"[^a-zA-Z0-9 ]", "", title)[:70].upper()
    # Escape for drawtext
    hook_esc = hook.replace("'","").replace(":","\\:")
    # Final: add HOOK overlay + progress bar is done via drawtext + subtitles already burned
    # Use drawtext for hook - show only first 3 seconds with enable
    final_vf = f"drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:text='{hook_esc}':fontcolor=white:fontsize=48:borderw=3:bordercolor=black:x=(w-text_w)/2:y=80:enable='lt(t,3)',drawbox=y=0:x=0:w=iw*h*:h=8:color=red@0.8:enable='lt(t,3)'"
    # Re-encode with hook - need to concat first to temp
    tmp=f"{work}/tmp.mp4"
    subprocess.run(["ffmpeg","-y","-f","concat","-safe","0","-i",f"{work}/concat.txt","-i",f"{work}/audio.mp3","-map","0:v","-map","1:a","-c:v","libx264","-preset","veryfast",tmp],check=True,capture_output=True)
    subprocess.run(["ffmpeg","-y","-i",tmp,"-vf",final_vf,"-c:a","copy","-preset","veryfast",out],check=True,capture_output=True)
    return send_file(out,mimetype="video/mp4",as_attachment=True,download_name="news.mp4")

if __name__=="__main__": app.run(host="0.0.0.0",port=10000)
