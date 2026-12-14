from flask import Flask, request, jsonify
import asyncio, subprocess, requests, re
import edge_tts
app = Flask(__name__)

@app.route('/make-video', methods=['POST'])
def make_video():
    d = request.json
    script = d.get('script','')[:900]
    images = d.get('images',[])[:4]
    async def voice():
        c = edge_tts.Communicate(script, "en-US-ChristopherNeural", rate="+5%")
        await c.save("voice.mp3")
    asyncio.run(voice())
    for i, url in enumerate(images):
        open(f"img{i}.jpg","wb").write(requests.get(url, timeout=20).content)
    sents = re.split(r'(?<=[.!?])\s+', script)
    caption = sents[0][:80] if sents else ""
    subprocess.run(["ffmpeg","-y","-loop","1","-t","15","-i","img0.jpg","-loop","1","-t","15","-i","img1.jpg","-loop","1","-t","15","-i","img2.jpg","-loop","1","-t","15","-i","img3.jpg","-i","voice.mp3","-filter_complex","[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,zoompan=z='min(zoom+0.0015,1.5)':d=375:s=1080x1920:fps=25[v0];[1:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,zoompan=z='min(zoom+0.0015,1.5)':d=375:s=1080x1920:fps=25[v1];[2:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,zoompan=z='min(zoom+0.0015,1.5)':d=375:s=1080x1920:fps=25[v2];[3:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,zoompan=z='min(zoom+0.0015,1.5)':d=375:s=1080x1920:fps=25[v3];[v0][v1][v2][v3]concat=n=4:v=1:a=0,drawtext=text='"+caption.replace("'","")+"':fontcolor=white:fontsize=44:x=(w-text_w)/2:y=h-220:box=1:boxcolor=black@0.7:boxborderw=12[vout]","[4:a]atrim=0:60[aout]","-map","[vout]","-map","[aout]","-t","60","-c:v","libx264","-c:a","aac","out.mp4"], check=False)
    return jsonify({"status":"done"})
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=10000)
