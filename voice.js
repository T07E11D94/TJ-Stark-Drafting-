// Local speech synthesis only. Never silently use server speech recognition.
const panel=document.createElement('section');
panel.innerHTML='<h2>Voice assistant</h2><label>Local voice <select id="localVoice"></select></label> <button id="readAnswer">Read answer</button> <button id="stopVoice">Stop speech</button> <label><input id="autoSpeak" type="checkbox"> Speak new answers</label><p><button id="listenLocal">Dictate on device</button> <button id="stopListening">Stop dictation</button></p><p id="voiceStatus" role="status">Speech uses installed local voices. Dictation requires browser on-device recognition support and a local language pack.</p>';
document.querySelector('section').after(panel);
const voiceSelect=document.getElementById('localVoice'),voiceStatus=document.getElementById('voiceStatus');
let localVoices=[],recognition;
function loadVoices(){if(!window.speechSynthesis){voiceStatus.textContent='Speech synthesis is unavailable in this browser.';return}localVoices=speechSynthesis.getVoices().filter(v=>v.localService);voiceSelect.replaceChildren(...localVoices.map((v,i)=>new Option(v.name+' ('+v.lang+')',i)));if(!localVoices.length)voiceStatus.textContent='No installed local voice is available. Install a Windows speech voice to enable spoken answers.'}
function speakAnswer(){loadVoices();if(!localVoices.length)return;let text=document.getElementById('answer').textContent.trim();if(!text){voiceStatus.textContent='Ask a question first.';return}speechSynthesis.cancel();let u=new SpeechSynthesisUtterance(text);u.voice=localVoices[+voiceSelect.value||0];u.rate=1;u.onerror=e=>voiceStatus.textContent='Speech output error: '+e.error;u.onend=()=>voiceStatus.textContent='Finished speaking.';speechSynthesis.speak(u);voiceStatus.textContent='Speaking with an installed local voice.'}
document.getElementById('readAnswer').onclick=speakAnswer;
document.getElementById('stopVoice').onclick=()=>speechSynthesis.cancel();
if(window.speechSynthesis)speechSynthesis.onvoiceschanged=loadVoices;
new MutationObserver(()=>{if(document.getElementById('autoSpeak').checked)speakAnswer()}).observe(document.getElementById('answer'),{childList:true,characterData:true,subtree:true});
document.getElementById('listenLocal').onclick=async()=>{
 const Engine=window.SpeechRecognition||window.webkitSpeechRecognition;
 if(!Engine||!('processLocally' in Engine.prototype)){voiceStatus.textContent='On-device dictation is not supported by this browser. No audio was recorded or sent to a cloud service.';return}
 try{
  let available=await Engine.available({langs:['en-US'],processLocally:true});
  if(available!=='available'){voiceStatus.textContent='An English on-device speech pack is required. Browser status: '+available+'. Dictation has not started.';return}
  recognition=new Engine();recognition.processLocally=true;recognition.lang='en-US';recognition.continuous=false;recognition.interimResults=false;
  recognition.onresult=e=>{let text=e.results[0][0].transcript;let q=document.getElementById('q');q.value=(q.value+' '+text).trim();voiceStatus.textContent='Dictation added. Review the text before asking or drafting.'};
  recognition.onerror=e=>voiceStatus.textContent='On-device dictation error: '+e.error;
  recognition.start();voiceStatus.textContent='Listening on device. Your words will fill the brief; they will not execute drawing commands.';
 }catch(e){voiceStatus.textContent='On-device dictation unavailable: '+e.message}
};
document.getElementById('stopListening').onclick=()=>{if(recognition)recognition.stop()};loadVoices();
// Override browser recognition with the locally installed Vosk engine.
let micStream,audioContext,processor,samples=[],recording=false,recordingTimer;
voiceStatus.textContent='Offline Vosk dictation is available. Speech playback uses installed local voices. Microphone starts only when you click Dictate.';
async function stopLocalRecording(){
 if(!recording)return;recording=false;clearTimeout(recordingTimer);
 processor.disconnect();micStream.getTracks().forEach(t=>t.stop());
 let rate=audioContext.sampleRate;await audioContext.close();
 let size=samples.reduce((n,a)=>n+a.length,0),raw=new Float32Array(size),offset=0;
 for(let a of samples){raw.set(a,offset);offset+=a.length}samples=[];
 let pcm=new Int16Array(Math.floor(raw.length*16000/rate));
 for(let i=0;i<pcm.length;i++){let start=Math.floor(i*rate/16000),end=Math.max(start+1,Math.floor((i+1)*rate/16000)),sum=0;for(let j=start;j<end&&j<raw.length;j++)sum+=raw[j];pcm[i]=Math.round(Math.max(-1,Math.min(1,sum/(end-start)))*32767)}
 let bytes=new Uint8Array(pcm.buffer),binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
 try{voiceStatus.textContent='Transcribing on this PC…';let r=await api('/voice/transcribe',{pcm:btoa(binary)});let q=document.getElementById('q');if(r.text)q.value=(q.value+' '+r.text).trim();voiceStatus.textContent=r.text?'Offline dictation added. Review dimensions before drafting.':'No speech recognized. Try speaking clearly and closer to the microphone.'}catch(e){voiceStatus.textContent=e.message}
}
document.getElementById('listenLocal').onclick=async()=>{
 if(recording)return;
 try{micStream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true},video:false});audioContext=new AudioContext();let source=audioContext.createMediaStreamSource(micStream);processor=audioContext.createScriptProcessor(4096,1,1);samples=[];recording=true;processor.onaudioprocess=e=>{if(recording)samples.push(new Float32Array(e.inputBuffer.getChannelData(0)))};source.connect(processor);processor.connect(audioContext.destination);voiceStatus.textContent='Recording locally. Click Stop dictation; recording ends automatically after 30 seconds.';recordingTimer=setTimeout(stopLocalRecording,30000)}catch(e){if(micStream)micStream.getTracks().forEach(t=>t.stop());voiceStatus.textContent='Microphone unavailable: '+e.message}
};
document.getElementById('stopListening').onclick=stopLocalRecording;
