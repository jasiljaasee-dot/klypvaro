import os, json, subprocess, uuid, re
from pathlib import Path
from flask import Flask, render_template, request, jsonify, send_from_directory
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
load_dotenv()

BASE = Path(__file__).parent
UPLOADS = BASE / 'uploads'
OUTPUTS = BASE / 'outputs'
UPLOADS.mkdir(exist_ok=True); OUTPUTS.mkdir(exist_ok=True)
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024 * 1024
ALLOWED = {'.mp4', '.mov', '.mkv', '.webm', '.m4v'}


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout)[-2500:])
    return p.stdout


def duration(path):
    out = run(['ffprobe','-v','error','-show_entries','format=duration','-of','default=noprint_wrappers=1:nokey=1',str(path)])
    return float(out.strip())


def transcribe(path):
    # OpenAI-compatible Whisper API; accepts uploaded audio, subject to provider limits/pricing.
    import requests
    key = os.getenv('OPENAI_API_KEY')
    if not key: raise RuntimeError('Set OPENAI_API_KEY in .env to enable transcription.')
    audio = path.with_suffix('.mp3')
    run(['ffmpeg','-y','-i',str(path),'-vn','-ac','1','-ar','16000','-b:a','48k',str(audio)])
    with open(audio,'rb') as f:
        r = requests.post('https://api.openai.com/v1/audio/transcriptions', headers={'Authorization':f'Bearer {key}'}, data={'model':'whisper-1','response_format':'verbose_json','timestamp_granularities[]':['segment']}, files={'file':(audio.name,f,'audio/mpeg')}, timeout=600)
    audio.unlink(missing_ok=True)
    r.raise_for_status()
    data = r.json()
    return data.get('segments', []), data.get('text','')


def choose_clips(segments, total, clip_len):
    # Rank transcript windows with Gemini when configured; otherwise use speech-dense windows as a basic fallback.
    key = os.getenv('GEMINI_API_KEY')
    if key:
        import requests
        transcript = '\n'.join(f"{s.get('start',0):.1f}-{s.get('end',0):.1f}: {s.get('text','')}" for s in segments)
        prompt = f'''You select engaging short-form video moments from a transcript. Find up to 8 distinct, self-contained moments, each ideally {clip_len} seconds long and no longer than {clip_len+10} seconds. Prefer surprising, funny, emotional, useful, controversial-but-safe, or high-energy moments with a strong hook and payoff. Avoid intros, dead air, repeated moments, and incomplete sentences. Use only timestamps supported by the transcript. Return ONLY JSON: {{"clips":[{{"start":number,"end":number,"reason":"short reason","hook":"short title"}}]}}. Video duration: {total:.1f}s. Transcript:\n{transcript[:90000]}'''
        url = f'https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={key}'
        r = requests.post(url, json={'contents':[{'parts':[{'text':prompt}]}], 'generationConfig':{'temperature':0.2,'responseMimeType':'application/json'}}, timeout=180)
        r.raise_for_status()
        text = r.json()['candidates'][0]['content']['parts'][0]['text']
        data = json.loads(text)
        clips = data.get('clips', [])
    else:
        # Fallback: select non-overlapping speech-dense windows; this is not semantic viral detection.
        windows=[]
        step=max(15, clip_len//2)
        for start in range(0, max(1,int(total-clip_len)), step):
            end=min(total,start+clip_len)
            count=sum(1 for s in segments if s.get('end',0)>start and s.get('start',0)<end)
            windows.append((count,start,end))
        windows.sort(reverse=True)
        clips=[]
        for count,start,end in windows:
            if count < 3: continue
            if all(end <= c['start'] or start >= c['end'] for c in clips):
                clips.append({'start':start,'end':end,'reason':'Speech-dense section (basic fallback)','hook':'Selected moment'})
            if len(clips)>=6: break
    cleaned=[]
    for c in clips:
        try:
            s=max(0,float(c['start'])); e=min(total,float(c['end']))
            if e-s < 10: continue
            if e-s > clip_len+12: e=s+clip_len
            cleaned.append({'start':s,'end':e,'reason':str(c.get('reason','AI-selected moment'))[:180], 'hook':str(c.get('hook','Clip'))[:80]})
        except Exception: pass
    return sorted(cleaned,key=lambda x:x['start'])[:8]


@app.route('/')
def home(): return render_template('index.html')

@app.route('/process', methods=['POST'])
def process():
    f=request.files.get('video')
    if not f or not f.filename: return jsonify(error='Choose a video file first.'),400
    ext=Path(secure_filename(f.filename)).suffix.lower()
    if ext not in ALLOWED: return jsonify(error='Supported formats: MP4, MOV, MKV, WEBM.'),400
    job=uuid.uuid4().hex[:10]
    src=UPLOADS/f'{job}{ext}'; f.save(src)
    try:
        total=duration(src)
        clip_len=int(request.form.get('clip_len',45))
        segments, transcript=transcribe(src)
        clips=choose_clips(segments,total,clip_len)
        if not clips: raise RuntimeError('No suitable clips found. Try a longer video with clear speech.')
        results=[]
        for i,c in enumerate(clips,1):
            out=OUTPUTS/f'{job}_clip_{i:02d}.mp4'
            # Vertical 9:16 crop, blurred background not used; center crop. Burned-in subtitles can be added in a later version.
            vf="scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"
            run(['ffmpeg','-y','-ss',str(c['start']),'-i',str(src),'-t',str(c['end']-c['start']),'-vf',vf,'-c:v','libx264','-preset','veryfast','-crf','23','-c:a','aac','-b:a','128k','-movflags','+faststart',str(out)])
            results.append({'name':c['hook'],'reason':c['reason'],'url':f'/clips/{out.name}','duration':round(c['end']-c['start'])})
        src.unlink(missing_ok=True)
        return jsonify(clips=results, note=('Gemini AI selection' if os.getenv('GEMINI_API_KEY') else 'Basic speech-density selection; add GEMINI_API_KEY for semantic highlight selection.'))
    except Exception as e:
        src.unlink(missing_ok=True)
        return jsonify(error=str(e)),500

@app.route('/clips/<path:filename>')
def clips(filename): return send_from_directory(OUTPUTS,filename,as_attachment=True)

if __name__=='__main__': app.run(host='0.0.0.0',port=int(os.getenv('PORT',5000)),debug=False)
