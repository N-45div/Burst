// Sounds made by the browser itself. No audio files, nothing to download.
// A browser stays silent until the person has tapped or pressed something on the page. That is the browser's rule.
let audio = null;
let muted = localStorage.getItem('burst_mute') === '1';
const soundLog = [];                 // every sound that was asked for, so a test can see the right one came
let muteButton = null;

function soundLabel() {
  if (!muteButton) return;
  muteButton.textContent = muted ? '🔇 Sound is off' : (audio && audio.state === 'running' ? '🔊 Sound is on' : '🔈 Tap anywhere for sound');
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

function soundButton(button) {
  muteButton = button;
  button.onclick = () => {
    muted = !muted;
    localStorage.setItem('burst_mute', muted ? '1' : '0');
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
