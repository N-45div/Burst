// Burst itself: one small character with one voice, on every screen. Its face says how the work is going.
// mood: idle, busy (working), oops (it broke something and goes back in time) or proud (done).
function burstFace(mood) {
  const eye = {idle: '<circle cx="38" cy="58" r="5"/><circle cx="62" cy="58" r="5"/>', busy: '<circle cx="41" cy="61" r="5"/><circle cx="65" cy="61" r="5"/>',
    oops: '<path d="M33 53l10 10m0-10l-10 10M57 53l10 10m0-10l-10 10" stroke="#14122B" stroke-width="4" stroke-linecap="round"/>',
    proud: '<path d="M32 60q6-9 12 0M56 60q6-9 12 0" fill="none" stroke="#14122B" stroke-width="4" stroke-linecap="round"/>'}[mood];
  const mouth = {idle: '<path d="M41 71q9 8 18 0" fill="none" stroke="#14122B" stroke-width="4" stroke-linecap="round"/>', busy: '<path d="M43 74h14" stroke="#14122B" stroke-width="4" stroke-linecap="round"/><path d="M52 75q5 8 7 0z" fill="#FF7A6B"/>',
    oops: '<circle cx="50" cy="75" r="6"/>', proud: '<path d="M38 69q12 18 24 0z"/>'}[mood];
  return '<svg class="burstFace ' + mood + '" viewBox="0 0 100 100" role="img" aria-label="Burst is ' + {idle: 'waiting', busy: 'working', oops: 'putting things right', proud: 'proud'}[mood] + '">' +
    '<path d="M50 4L64 34H36z" fill="#FF7A6B"/><circle cx="50" cy="6" r="6" fill="#6FE3BC"/><path d="M43 19h14M40 27h20" stroke="#fff" stroke-width="3"/>' +
    '<path d="M50 28l8 6 10-3 4 9 10 2-1 10 8 7-6 8 4 9-9 5-1 10-10 1-6 8-11-4-11 4-6-8-10-1-1-10-9-5 4-9-6-8 8-7-1-10 10-2 4-9 10 3z" fill="#FFD23F"/>' +
    '<g fill="#14122B">' + eye + mouth + '</g></svg>';
}
function choreMood(c) { return !c ? 'idle' : c.rewind && c.rewind.rewinding ? 'oops' : choreLive(c) && !choreWaits(c) ? 'busy' : c.status === 'done' ? 'proud' : 'idle'; }
// The taste cards: [{name, who, city, likes: [{what, how, told}], avoid, style, plays}]. mine: the host may take their own words off again.
function tasteHtml(cards, mine) {
  return cards.map(t => '<li class="taste"><b>' + chEsc(t.name) + '</b>' + (t.who ? ' <small>' + chEsc(t.who) + '</small>' : '') +
    '<span class="chips">' + t.likes.map(l => '<span class="chip" title="' + chEsc(l.how) + '">' + chEsc(l.what) + (mine && l.told ? '<button type="button" data-who="' + chEsc(t.name) + '" data-drop="' + chEsc(l.what) + '" aria-label="Forget that ' + chEsc(t.name) + ' likes ' + chEsc(l.what) + '">×</button>' : '') + '</span>').join('') +
    t.avoid.map(a => '<span class="chip no">no ' + chEsc(a) + (mine ? '<button type="button" data-who="' + chEsc(t.name) + '" data-drop="' + chEsc(a) + '" aria-label="Forget that ' + chEsc(t.name) + ' does not like ' + chEsc(a) + '">×</button>' : '') + '</span>').join('') + '</span>' +
    (t.plays ? '<small>' + chEsc(t.plays.charAt(0).toUpperCase() + t.plays.slice(1)) + '</small>' : '') + '</li>').join('');
}
// A chore's to-do list, as the host screen and the public page both show it. Every word comes from the Keeper:
// a step is only ticked here when the Keeper's own check ticked it.
// c is chore.view(): {id, text, status, why, due, sign, steps: [{what, state, note}], report, words, page, ...} or null.
function chEsc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
const CH_MARK = {todo: ['○', 'to do'], doing: ['◌', 'doing it now'], done: ['✓', 'done'], left: ['✕', 'left out'], skip: ['–', 'skipped']};
function choreLive(c) { return !!c && (c.status === 'waiting' || c.status === 'working'); }
function choreWaits(c) { return !!c && c.status === 'waiting' && c.due * 1000 > Date.now(); }
function choreSays(c) {
  if (choreWaits(c)) return 'I start on ' + new Date(c.due * 1000).toLocaleString([], {weekday: 'long', hour: 'numeric', minute: '2-digit'}) + ', or a few minutes after. You can close this screen.';
  if (c.status === 'waiting') return c.why ? c.why + ' I go on by myself.' : 'Starting...';
  if (c.status === 'working') return 'Working on it: ' + c.steps.filter(s => s.state !== 'todo' && s.state !== 'doing').length + ' of ' + c.steps.length + ' done.' +
    (c.rewinds ? ' ' + c.rewinds + (c.rewinds === 1 ? ' rewind' : ' rewinds') + ' so far.' : '');
  return c.status === 'done' ? c.report : c.why;
}
function choreHtml(c, mine) {
  if (!c) return '';
  // What came out of it first: the gifts and the page. How it was done comes after.
  const photo = /^\/chore\/[\w-]{12,24}$/.test(c.page || '') ? '<a class="chPhoto" href="' + c.page + '" target="_blank" rel="noopener"><img src="' + c.page + '/photo" alt="the finished page" onerror="this.remove()"><span>Open the finished page</span></a>' : '';
  return '<p class="chText">“' + chEsc(c.text) + '”</p><p class="chSays' + (c.status === 'done' ? ' good' : '') + '">' + chEsc(choreSays(c)) + '</p>' +
    giftsHtml(c, mine) + photo + (choreWaits(c) ? '' : (c.status === 'done' ? '<details' + (mine ? ' open' : '') + '><summary>How I did it: ' + c.steps.length + ' steps</summary>' : '<div>') + '<ol class="chSteps">' + c.steps.map(s => {
      const m = CH_MARK[s.state] || CH_MARK.todo;
      return '<li class="' + chEsc(s.state) + '"><i role="img" aria-label="' + m[1] + '">' + m[0] + '</i><span><b>' + chEsc(s.what) + '</b>' +
        (s.note ? '<small>' + chEsc(s.note) + '</small>' : '') + '</span></li>';
    }).join('') + '</ol>' + (c.status === 'done' ? '</details>' : '</div>'));
}
// Draws the chore only when something really changed: a running rewind's clock is not a change. An opened list stays open.
function choreInto(box, c, mine) {
  const seen = JSON.stringify([c && Object.assign({}, c, {rewind: null}), choreWaits(c)]);
  if (box.dataset.seen === seen) return false;
  const was = box.querySelector('details'), open = was && was.open;
  box.dataset.seen = seen; box.innerHTML = choreHtml(c, mine);
  const now = box.querySelector('details');
  if (was && now) now.open = open;
  return true;
}
// The wrapped gifts: the host copies each person their own link, and sees who opened theirs. Anybody may open a made-up person's.
function giftsHtml(c, mine) {
  const g = (c.gifts || []).filter(g => /^\/gift\/[\w-]{16,26}$/.test(g.url));
  return !g.length ? '' : '<ul class="gifts">' + g.map(g => '<li><span><b>🎁 For ' + chEsc(g.name) + '</b><small>' + (mine ? chEsc(g.what.charAt(0).toUpperCase() + g.what.slice(1)) + (g.opened ? ' · <em>opened</em>' : ' · not opened yet') : 'Tap to see what is inside') + '</small></span>' +
    (mine ? '<button class="quiet" type="button" data-gift="' + g.url + '" data-name="' + chEsc(g.name) + '">Copy link</button>' : '<a class="btn" href="' + g.url + '" target="_blank" rel="noopener">Open it</a>') +
    '<button class="quiet" type="button" data-real="' + g.url.slice(6) + '" aria-label="Make the gift for ' + chEsc(g.name) + ' real">Make it real</button></li>').join('') + '</ul>';
}
// Something on the Tree changed since the last look: a step was ticked, or the Tree is back. While it is on its way back there is nothing to look at.
function choreBack(c) { return !!(c && c.rewind && c.rewind.rewinding); }
function choreMark(c) { return c ? c.id + ':' + c.status + ':' + c.rewinds + ':' + (choreBack(c) ? 1 : 0) + ':' + c.steps.filter(s => s.state !== 'todo' && s.state !== 'doing').length : ''; }
