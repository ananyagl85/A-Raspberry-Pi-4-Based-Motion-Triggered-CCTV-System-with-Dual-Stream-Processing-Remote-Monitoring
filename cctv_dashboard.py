from flask import Flask, render_template_string, jsonify, send_from_directory, send_file, Response
import time
import os, json, shutil
from datetime import datetime

app = Flask(__name__)

RECORD_FOLDER = os.path.expanduser("~/Desktop/CCTV_Recordings")
STATUS_FILE = os.path.join(os.path.dirname(__file__), "cctv_status.json")
SNAPSHOT_FILE = os.path.join(os.path.dirname(__file__), "live_snapshot.jpg")

PAGE = """
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sentinel CCTV</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#0b1020;color:#e8edf7;font-family:Arial,sans-serif}
header{padding:24px 5%;display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #202a40}
h1{font-size:23px;margin:0} .muted{color:#8995aa;font-size:13px}
main{padding:28px 5%;max-width:1400px;margin:auto}
.grid{display:grid;grid-template-columns:2fr 1fr;gap:20px}
.card{background:#131c2e;border:1px solid #25314a;border-radius:16px;padding:22px;margin-bottom:20px}
.card h2{font-size:16px;margin:0 0 18px}
.screen{height:330px;background:#05080f;border-radius:12px;display:flex;align-items:center;justify-content:center;color:#738099;text-align:center}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;background:#38d996;margin-right:8px}
.stat{font-size:26px;font-weight:bold;margin-top:10px}
.record{padding:13px 0;border-bottom:1px solid #25314a;display:flex;justify-content:space-between;gap:12px}
a{color:#8db8ff;text-decoration:none}
a:hover{text-decoration:underline}
video{width:100%;margin-top:15px;border-radius:10px;background:#000}
@media(max-width:750px){.grid{grid-template-columns:1fr}.screen{height:220px}}
</style>
</head>
<body>
<header>
 <div><h1>◈ SENTINEL CCTV</h1><div class="muted">SMART SURVEILLANCE SYSTEM</div></div>
 <div class="muted"><span class="dot"></span> DASHBOARD</div>
</header>
<main>
 <div class="grid">
  <section>
   <div class="card">
    <h2>CAMERA MONITOR</h2>
    <div class="screen" id="camera"><img id="live" src="/stream.mjpg" style="width:100%;height:100%;object-fit:contain" alt="Waiting for camera"></div>
   </div>
   <div class="card">
    <h2>RECENT RECORDINGS</h2>
    <div id="recordings">Loading recordings...</div>
    <video id="player" controls style="display:none"></video>
   </div>
  </section>
  <aside>
   <div class="card">
    <h2>SYSTEM STATUS</h2>
    <div class="muted">MOTION STATUS</div><div class="stat" id="motion">Checking...</div>
    <br><div class="muted">RECORDING</div><div class="stat" id="recording">Checking...</div>
   </div>
   <div class="card">
    <h2>STORAGE</h2>
    <div class="muted">FREE SPACE</div><div class="stat" id="free">--</div>
    <div class="muted" id="storageNote">Checking storage...</div>
   </div>
   <div class="card">
    <h2>ABOUT</h2>
    <div class="muted">Raspberry Pi 4 · OV5647 · 1080p · H.264</div>
   </div>
  </aside>
 </div>
 <div class="muted">SENTINEL CCTV · LOCAL NETWORK DASHBOARD</div>
</main>
<script>

async function update(){
 try{
  const r=await fetch('/api/status'); const s=await r.json();
  document.getElementById('motion').textContent=s.motion?'DETECTED':'NO MOTION';
  document.getElementById('recording').textContent=s.recording?'ACTIVE':'IDLE';
  document.getElementById('free').textContent=s.free_gb+' GB';
  document.getElementById('storageNote').textContent='Storage available on recording drive';
 }catch(e){}
}
async function loadRecordings(){
 try{
  const r=await fetch('/api/recordings'); const files=await r.json();
  const box=document.getElementById('recordings');
  if(!files.length){box.textContent='No completed recordings found.';return;}
  box.innerHTML='';
  files.forEach(f=>{
   const d=document.createElement('div');d.className='record';
   const name=document.createElement('span');name.textContent=f.name;
   const a=document.createElement('a');a.href='#';a.textContent='PLAY';
   a.onclick=e=>{e.preventDefault();const p=document.getElementById('player');p.src='/video/'+encodeURIComponent(f.name);p.style.display='block';p.play();};
   d.append(name,a);box.append(d);
  });
 }catch(e){}
}
update();loadRecordings();setInterval(update,3000);setInterval(loadRecordings,15000);
</script>
</body>
</html>
"""

@app.route("/")
def home():
    return render_template_string(PAGE)


@app.route("/stream.mjpg")
def live_stream():
    def generate():
        last_mtime = 0
        while True:
            try:
                current_mtime = os.stat(SNAPSHOT_FILE).st_mtime_ns
                if current_mtime != last_mtime:
                    with open(SNAPSHOT_FILE, "rb") as image:
                        frame = image.read()
                    last_mtime = current_mtime
                    yield (b"--frame\r\n"
                           b"Content-Type: image/jpeg\r\n"
                           b"Content-Length: " + str(len(frame)).encode() +
                           b"\r\n\r\n" + frame + b"\r\n")
            except OSError:
                pass
            time.sleep(0.03)

    return Response(
        generate(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"}
    )

@app.route("/snapshot.jpg")
def snapshot():
    if not os.path.isfile(SNAPSHOT_FILE):
        return "Camera snapshot not ready", 404
    return send_file(SNAPSHOT_FILE, mimetype="image/jpeg", max_age=0)

@app.route("/api/status")
def status():
    data = {"motion": False, "recording": False}
    try:
        with open(STATUS_FILE) as f:
            data.update(json.load(f))
    except (OSError, ValueError):
        pass
    usage = shutil.disk_usage(RECORD_FOLDER)
    data["free_gb"] = round(usage.free / (1024**3), 1)
    return jsonify(data)

@app.route("/api/recordings")
def recordings():
    files = []
    if os.path.isdir(RECORD_FOLDER):
        for name in os.listdir(RECORD_FOLDER):
            if name.lower().endswith(".mp4") and os.path.isfile(os.path.join(RECORD_FOLDER, name)):
                files.append({"name": name})
    files.sort(key=lambda x: x["name"], reverse=True)
    return jsonify(files[:50])

@app.route("/video/<path:name>")
def video(name):
    return send_from_directory(RECORD_FOLDER, name)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, threaded=True)
