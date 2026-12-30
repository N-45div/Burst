// The rewind, on the stage. When the page bursts, the Keeper puts the whole Tree Sprite back to its checkpoint.
// This panel shows it happen: while the Tree goes back (with a running clock), then for a few seconds after
// (how long it took, and the proof: the Tree's files match the clean copy). Every word comes from the Keeper's
// own score: a burst that did not happen is never shown.
// r is the score's "rewind": {id, rewinding, since, checkpoint, shot, reason, restored, restore_s, fingerprint, tries,
// undid, chore} or null (chore: a chore's own mistake, not a burst in the game). rwLog keeps what was shown, so a test can see it.
const rwLog = [];
let rwId = null, rwStart = 0, rwDone = null, rwDoneAt = 0, rwClock = 0;
function rwEsc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function rwBox(stage) {
  let box = stage.querySelector('.rewind');
  if (!box) {
    box = document.createElement('div');
    box.className = 'rewind'; box.hidden = true;
    box.setAttribute('role', 'status'); box.setAttribute('aria-live', 'polite');
    stage.appendChild(box);
  }
  return box;
}
// The photo of the page at the moment it burst, dimmed behind the words. With no photo, the plain dark panel.
function rwPhoto(box, r) {
  const shot = /^[\w.-]{1,80}$/.test(String(r.shot || '')) ? r.shot : '';
  box.style.backgroundImage = shot ? 'linear-gradient(rgba(20,18,43,.8),rgba(20,18,43,.8)),url("/shots/' + shot + '")' : '';
  box.style.backgroundSize = shot ? 'cover' : '';
  box.style.backgroundPosition = shot ? 'center' : '';
}
function rwTick(box) {
  const c = box.querySelector('.rwClock');
  if (c) c.textContent = ((Date.now() - rwStart) / 1000).toFixed(1) + ' s';
}
function drawRewind(stage, r) {
  if (!stage) return;
  const box = rwBox(stage);
  if (r && r.rewinding) {
    if (rwDone === r.id) return;                 // an older answer: this rewind has already ended on this screen
    if (rwId !== r.id) {
      rwId = r.id; rwDone = null; rwStart = Date.now() - (Number(r.since) || 0) * 1000;
      box.innerHTML = '<div class="rwIcon" aria-hidden="true">⏪</div><div class="rwText"><b>' + (r.chore ? 'That broke the page. Going back in time' : 'BURST! Going back in time') + '</b>' +
        (r.reason ? '<span>' + (r.chore ? 'What went wrong: ' : 'Why it burst: ') + rwEsc(r.reason) + '.</span>' : '') +
        '<span>The Tree Sprite is going back to its checkpoint <code>' + rwEsc(r.checkpoint) + '</code>. Every file on it, not only the page' +
        (r.undid ? ': the ' + rwEsc(r.undid) + ' scraps of wrapping paper the party left in the attic go too.' : '.') + '</span></div>' +
        '<div class="rwClock" aria-hidden="true">0.0 s</div>';       // the clock is not read aloud ten times a second
      box.className = 'rewind going'; rwPhoto(box, r); rwLog.push('going');
    }
    // Shown again if an answer in between hid it (answers can arrive out of order).
    if (box.hidden || !rwClock) { box.hidden = false; clearInterval(rwClock); rwClock = setInterval(() => rwTick(box), 100); }
    rwTick(box);
    return;
  }
  clearInterval(rwClock); rwClock = 0;
  // The rewind has ended (or this screen only saw its end): say how it went, once, for a few seconds.
  if (r && rwDone !== r.id) {
    rwDone = r.id; rwId = r.id; rwDoneAt = Date.now();
    const fp = String(r.fingerprint || '');
    box.innerHTML = r.restored === false
      ? '<div class="rwIcon" aria-hidden="true">⚠️</div><div class="rwText"><b>The rewind did not work this time</b><span>The next turn tries again. Nothing new goes on the page until the Tree is clean.</span></div>'
      : '<div class="rwIcon" aria-hidden="true">✅</div><div class="rwText"><b>Back in ' + rwEsc(r.restore_s) + ' s</b>' +
        '<span>The whole computer is as it was' + (r.undid ? ', with the ' + rwEsc(r.undid) + ' files in the attic gone' : '') +
        '. Its files were checked against the clean copy' +
        (fp ? ': fingerprint <code>' + rwEsc(fp.slice(0, 8)) + '</code> matches.' : ' and they match.') + (r.chore ? ' Now the parts that passed go on again.' : '') + '</span></div>';
    box.className = 'rewind back'; rwPhoto(box, r); box.hidden = false; rwLog.push(r.restored === false ? 'failed' : 'back');
  }
  if (!box.hidden && Date.now() - rwDoneAt > 6000) box.hidden = true;
}
