"""Offline, in-memory PCM transcription. No outbound connections or audio files."""
import base64, json, sys, threading
from pathlib import Path
ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT/'vendor'))
_model=None
_lock=threading.Lock()
def transcribe(body):
    global _model
    from vosk import Model, KaldiRecognizer, SetLogLevel
    data=base64.b64decode(body.get('pcm',''),validate=True)
    if len(data)>16000*2*30 or len(data)%2:
        raise ValueError('Provide at most 30 seconds of signed 16-bit mono PCM at 16 kHz.')
    with _lock:
        if _model is None:
            SetLogLevel(-1)
            _model=Model(str(ROOT/'speech_models'/'vosk-model-small-en-us-0.15'))
        recognizer=KaldiRecognizer(_model,16000)
        texts=[]
        for start in range(0,len(data),8000):
            if recognizer.AcceptWaveform(data[start:start+8000]):
                texts.append(json.loads(recognizer.Result()).get('text',''))
        texts.append(json.loads(recognizer.FinalResult()).get('text',''))
    return {'text':' '.join(t for t in texts if t),'engine':'Vosk offline','cloud_used':False}
