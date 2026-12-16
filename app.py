from flask import Flask, request, send_file, jsonify
import requests, os, subprocess, uuid, asyncio, textwrap
import edge_tts
app = Flask(__name__)
@app.route("/")
def home(): return "Running"

def make_srt(script, duration, path):
    words = script.split()
    chunks = [" ".join(words[i:i+7]) for i in range(0, len(words), 7)]
    per = duration / max(1, len(chunks))
    with open(path,"w") as f:
        for i, t in enumerate(chunks):
            def fmt(x):
                return f"{int(x//3600):02d}:{int((x%3600)//60):02d}:{int(x%60):02d},{int((x%1)*1000):03d}"
            wrapped = "\n".join(textwrap.wrap(t.upper(), width=30))
            f.write(f"{i+1}\n{fmt(i*per)} --> {fmt((i+1)*per)}\n{wrapped}\n\n")

@app.route("/make-video", methods=["POST"])
def make_video():
    data = request.get_json(force=True)
    script = data.get("script","")
    images = list(dict.fromkeys([u for u in data.get("images",[]) if u and u.startswith("http")]))
    if not script or not images: return jsonify({"error":"need script+images"}),400
    uid=str(uuid.uuid4())[:8]; work=f"/tmp/{uid}"; os.makedirs(work,exist_ok=True)
    async def tts():
        c=edge_tts.Communicate(script,"en-US-ChristopherNeural"); await c.save(f"{work}/audio.mp3")
    asyncio.run(tts())
    paths=[]
    for i,url in enumerate(images[:3]): # ONLY 3 images = less RAM
        try:
            p=f"{work}/img{i}.jpg"; r=requests.get(url,timeout=12); open(p,"wb").write(r.content); paths.append(p)
        except: pass
    if not paths: return jsonify({"error":"no images"}),400
    probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",f"{work}/audio.mp3"],capture_output=True,text=True)
    try: duration=float(probe.stdout.strip())
    except: duration=30
    per=duration/len(paths)
    srt=f"{work}/caps.srt"; make_srt(script,duration,srt)
    srt_esc=srt.replace(":","\\:")
    # ONE PASS ONLY - no double encode, no drawtext hook, 854x480 = half RAM
    clips=[]
    for i,p in enumerate(paths):
        clip=f"{work}/clip{i}.mp4"
        # LIGHT ZOOM: scale up slightly then crop - cheaper than zoompan
        # Captions burned here
        vf=f"scale=854:480:force_original_aspect_ratio=increase,crop=854:480,subtitles='{srt_esc}':force_style='FontName=DejaVu Sans,FontSize=18,PrimaryColour=&H00FFFF&,OutlineColour=&H80000000&,BorderStyle=1,Outline=2,Shadow=1,Alignment=2,MarginV=30'"
        subprocess.run(["ffmpeg","-y","-loop","1","-i",p,"-ss",str(i*per),"-t",str(per),"-i",f"{work}/audio.mp3","-vf",vf,"-map","0:v","-map","1:a","-preset","ultrafast","-crf","30",clip],check=True,capture_output=True)
        clips.append(clip)
    with open(f"{work}/concat.txt","w") as f:
        for c in clips: f.write(f"file '{c}'\n")
    out=f"{work}/output.mp4"
    subprocess.run(["ffmpeg","-y","-f","concat","-safe","0","-i",f"{work}/concat.txt","-i",f"{work}/audio.mp3","-map","0:v","-map","1:a","-c:v","libx264","-preset","ultrafast",out],check=True,capture_output=True)
    return send_file(out,mimetype="video/mp4",as_attachment=True,download_name="news.mp4")
if __name__=="__main__": app.run(host="0.0.0.0",port=10000)
