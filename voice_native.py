"""Windows local microphone + Vosk + SAPI. No browser speech service."""
import sys, queue, time, threading, array, math, subprocess, json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent/'vendor'))
_stop=threading.Event()
_capture=threading.Lock()
_speech=None

def devices():
    import sounddevice as sd
    return {'inputs':[{'id':i,'name':d['name']} for i,d in enumerate(sd.query_devices()) if d['max_input_channels']>0],'default_input':int(sd.default.device[0])}

def listen(body):
    import sounddevice as sd
    from local_speech import transcribe
    if not _capture.acquire(blocking=False): raise ValueError('Microphone is already listening.')
    _stop.clear()
    try:
        chunks=[]; q=queue.Queue(); start=time.monotonic(); last_voice=None
        device=body.get('device')
        def callback(data,frames,info,status): q.put(bytes(data))
        with sd.RawInputStream(samplerate=16000,channels=1,dtype='int16',blocksize=4000,device=device,callback=callback):
            while not _stop.is_set():
                try:data=q.get(timeout=.5)
                except queue.Empty:continue
                chunks.append(data)
                values=array.array('h',data)
                rms=math.sqrt(sum(v*v for v in values)/max(1,len(values)))
                now=time.monotonic()
                if rms>220:last_voice=now
                if last_voice is not None and now-last_voice>1.4:break
                if now-start>30 or (last_voice is None and now-start>7):break
        if _stop.is_set(): return {'text':'','cancelled':True}
        import base64
        return transcribe({'pcm':base64.b64encode(b''.join(chunks)).decode()})
    finally:_capture.release()

def stop():
    global _speech
    _stop.set()
    if _speech is not None and _speech.poll() is None:_speech.terminate()
    return {'stopped':True}

def speak(body):
    global _speech
    text=str(body.get('text',''))[:6000]
    if _speech is not None and _speech.poll() is None:_speech.terminate()
    script='$text=[Console]::In.ReadToEnd(); $v=New-Object -ComObject SAPI.SpVoice; [void]$v.Speak($text)'
    _speech=subprocess.Popen(['powershell.exe','-NoProfile','-Command',script],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,text=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    _speech.stdin.write(text);_speech.stdin.close()
    return {'speaking':True,'local':True}
