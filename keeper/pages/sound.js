// Sounds made by the browser itself. No audio files, nothing to download. The one exception is the
// big screen's voice (hear, below): those lines come from the Keeper, which has Deepgram make them.
// A browser stays silent until the person has tapped or pressed something on the page. That is the browser's rule.
let audio = null;
let muted = localStorage.getItem('burst_mute') === '1';
const soundLog = [];                 // every sound that was asked for, so a test can see the right one came
let muteButton = null;
let voiceNow = null;                 // the spoken line playing now, so the mute button can stop it

function soundLabel() {
  if (!muteButton) return;
  muteButton.textContent = muted ? 'Sound is off' : (audio && audio.state === 'running' ? 'Sound is on' : 'Tap for sound');
}
function wakeSound() {
  try {
    audio = audio || new (window.AudioContext || window.webkitAudioContext)();
    if (audio.state === 'suspended') audio.resume().then(soundLabel);
  } catch (e) { /* this browser has no sound: the game still works */ }
  soundLabel();
}
addEventListener('pointerdown', wakeSound);
addEventListener('keydown', wakeSound);
addEventListener('pointerup', wakeSound);             // some phones let the page make sound only when the finger lifts
addEventListener('touchend', wakeSound);

// asleep: the button said "Tap for sound" when the press on it began. The page wakes the sound a moment later,
// before the click arrives, so the click must go by how things were when the finger went down (or the key, not
// its repeats). A click with no press first (a screen reader, voice control) goes by how things are now.
let asleep = null;
function asleepNow() { return !(audio && audio.state === 'running'); }
function soundButton(button) {
  muteButton = button;
  button.addEventListener('pointerdown', () => { asleep = asleepNow(); });       // before the page's own listener
  button.addEventListener('keydown', e => { if (!e.repeat) asleep = asleepNow(); });
  button.onclick = () => {
    const wasAsleep = asleep === null ? asleepNow() : asleep;
    asleep = null;
    // The button said "Tap for sound": this press turns the sound on. It never turns it off.
    if (!muted && wasAsleep) {
      wakeSound();
      try { audio.resume().then(() => { soundLabel(); sound('hit'); }); } catch (e) { /* no sound here: the game still works */ }
      return;
    }
    muted = !muted;
    localStorage.setItem('burst_mute', muted ? '1' : '0');
    if (muted) hush();
    wakeSound();
    if (!muted) setTimeout(() => sound('hit'), 150);      // so the person hears that it works
  };
  soundLabel();
}

// One note that slides from one pitch to another and fades out.
function tone(shape, from, to, start, len, loud) {
  const osc = audio.createOscillator(), gain = audio.createGain();
  osc.type = shape;
  osc.frequency.setValueAtTime(from, start);
  osc.frequency.exponentialRampToValueAtTime(to, start + len);
  gain.gain.setValueAtTime(loud, start);
  gain.gain.exponentialRampToValueAtTime(0.001, start + len);
  osc.connect(gain).connect(audio.destination);
  osc.start(start); osc.stop(start + len + 0.05);
}
// A short hiss that fades out: the pop.
function hiss(start, len, loud) {
  const buf = audio.createBuffer(1, Math.ceil(audio.sampleRate * len), audio.sampleRate), d = buf.getChannelData(0);
  for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / d.length, 2);
  const src = audio.createBufferSource(), gain = audio.createGain();
  src.buffer = buf; gain.gain.value = loud;
  src.connect(gain).connect(audio.destination);
  src.start(start);
}

// Stops the spoken line playing now, if one is.
function hush() { if (voiceNow) { try { voiceNow.stop(); } catch (e) { /* it had just ended */ } } }

// True when a sound would be heard: not muted, and the browser has let the page make sound.
function canHear() { return !muted && !!audio && audio.state === 'running'; }

// One spoken line from the voice (an MP3, as base64). Plays through the same sound as the chimes, and the
// mute button stops it at once. Resolves when the line has been said, so lines never talk over each other.
async function hear(b64) {
  soundLog.push('voice');
  if (!canHear() || !b64) return;
  try {
    const bytes = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
    // The form with callbacks: every browser with Web Audio knows it, and older Safari knows only that one.
    const buf = await new Promise((ok, no) => {
      const p = audio.decodeAudioData(bytes.buffer, ok, no);
      if (p && p.catch) p.catch(() => {});
    });
    if (!canHear()) return;                             // the sound went off while the line was being read
    await new Promise(done => {
      const src = audio.createBufferSource();
      src.buffer = buf; src.connect(audio.destination); src.onended = done;
      voiceNow = src; src.start();
      setTimeout(done, buf.duration * 1000 + 800);      // never wait forever for an "ended" that does not come
    });
  } catch (e) { /* a line that cannot be played is skipped: the caption is still on the screen */ }
  voiceNow = null;
}

// kind is 'hit', 'miss', 'burst' or 'turn'.
function sound(kind) {
  soundLog.push(kind);
  if (muted || !audio || audio.state !== 'running') return;
  const t = audio.currentTime + 0.03;
  if (kind === 'hit') {                       // a small two-note chime
    tone('sine', 880, 880, t, 0.2, 0.25); tone('sine', 1320, 1320, t + 0.12, 0.35, 0.25);
  } else if (kind === 'miss') {               // a low bonk
    tone('triangle', 220, 110, t, 0.35, 0.3);
  } else if (kind === 'turn') {               // a soft knock, a moment after the result
    tone('sine', 660, 660, t + 0.7, 0.12, 0.2); tone('sine', 990, 990, t + 0.85, 0.2, 0.2);
  } else if (kind === 'burst') {              // pop and thump, then time running backwards, then a clean ding
    hiss(t, 0.5, 0.7); tone('sine', 150, 40, t, 0.5, 0.7);
    tone('sawtooth', 160, 1500, t + 0.7, 0.75, 0.12);
    tone('sine', 1320, 1320, t + 1.5, 0.4, 0.22);
  }
}
