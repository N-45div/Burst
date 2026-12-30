// "Make it real": Burst finds a shop in the person's own city, the host sets a limit and says yes, and a TEST payment is made.
// Every word comes from the Keeper (real.py). Nothing is ordered, and this window says so from the first line to the last.
function realButtons(box, url, headers) {
  box.addEventListener('click', e => { const b = e.target.closest('button[data-real]'); if (b) realOpen(b.dataset.real, url, headers); });
}
function realOpen(id, url, headers) {
  let d = document.getElementById('real'), p = null, city = '', pressed = false, newest = 0, timer = 0;
  const run = id + Math.random();
  if (!d) { d = document.createElement('dialog'); d.id = 'real'; d.className = 'card'; d.setAttribute('aria-labelledby', 'realHead'); document.body.appendChild(d); }
  const rs = n => p.money + Number(n).toLocaleString(p.money === '₹' ? 'en-IN' : 'en-GB');       // the money of the shop's own city
  const map = s => /^(node|way|relation)\/\d+$/.test(s.id) ? '<a href="https://www.openstreetmap.org/' + s.id + '" target="_blank" rel="noopener noreferrer">See it on the map</a>' : '';
  const tag = '<span class="testTag">Test: nothing is ordered</span>';
  const words = () => p.words.replace('{LIMIT}', () => rs(limit()));
  // What the words for the shop may miss. The host's own warning is always shown as it was written, understood or not.
  const unsaid = () => ((p.wrote || []).length ? '<p>You wrote: ' + p.wrote.map(w => '“' + chEsc(w) + '”').join(' ') + ' <b>Check that these words say it.</b></p>' : '') +
    ((p.odd || []).length ? '<p class="err">I was not sure about: ' + chEsc(p.odd.join(', ')) + '. It is not in these words.</p>' : '') +
    ((p.unsaid || []).length ? '<p class="muted"><small>Not in these words, because I did not take it for a food: ' + chEsc(p.unsaid.join(', ')) + '. Add it if the shop must know.</small></p>' : '');
  const limit = () => { const x = d.querySelector('input[name=realLimit]:checked'); return x ? +x.value : p.limit; };
  function paint(html) { d.innerHTML = html; const h = d.querySelector('h2'); if (h) { h.id = 'realHead'; h.tabIndex = -1; h.focus(); } }
  function wait(text) { paint(tag + '<h2>' + chEsc(text) + '</h2><p class="muted">One moment...</p><div class="acts"><button class="quiet" type="button" data-go="close">Close</button></div>'); }
  function draw() {
    const who = chEsc(p.name), err = p.why ? '<p class="err" role="alert">' + chEsc(p.why) + '</p>' : '';
    if (p.status === 'city' && p.made_up) {
      paint(tag + '<h2>No shop for ' + who + ' right now</h2>' + err + '<div class="acts"><button type="button" data-go="again">Try again</button><button class="quiet" type="button" data-go="close">Close</button></div>');
    } else if (p.status === 'city') {
      paint(tag + '<h2>Which city is ' + who + ' in?</h2>' + err + '<label for="realCity">Only a city, never an address</label><input id="realCity" maxlength="60" autocomplete="off" placeholder="Pune">' +
        '<div class="acts">' + '<button type="button" data-go="city">Find a shop there</button>' + '<button class="quiet" type="button" data-go="close">Not now</button></div>');
    } else if (p.status === 'choose') {
      paint(tag + '<h2>' + chEsc(p.thing.charAt(0).toUpperCase() + p.thing.slice(1)) + ', for ' + who + '</h2>' + err +
        '<p>I looked at the map of ' + chEsc(p.city) + ' and picked a shop. You decide.</p>' +
        '<fieldset><legend>The shop</legend>' + p.shops.map((s, i) => '<label class="pick"><input type="radio" name="realShop" value="' + chEsc(s.id) + '"' + (i ? '' : ' checked') + '><span><b>' + chEsc(s.name) + '</b>' + (i ? '' : ' · <b class="good">my pick</b>') +
          '<small>' + chEsc(s.why) + '. ' + map(s) + '</small></span></label>').join('') + '</fieldset>' +
        '<fieldset><legend>Your limit</legend><div class="limits">' + p.limits.map(n => '<label class="pick"><input type="radio" name="realLimit" value="' + n + '"' + (n === p.limit ? ' checked' : '') + '><b>' + rs(n) + '</b></label>').join('') + '</div></fieldset>' +
        '<p><b>What you could write to them</b></p><blockquote id="realWords"></blockquote>' + unsaid() +
        '<div class="acts"><button class="go" type="button" data-go="yes" id="realYes"></button><button class="quiet" type="button" data-go="close">Not now</button></div>' +
        '<small>This is a rehearsal. No real money moves, and I have not talked to this shop. The map knows no prices: the amount is your limit. ' + (p.made_up ? 'The people are made up, the shops are real. ' : '') +
        'Shops: © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors, and the map can be out of date.</small>');
      say();
    } else if (p.status === 'paying') {
      const ok = /^https:\/\/rzp\.io\/[\w\/-]{4,60}$/.test(p.pay);
      paint(tag + '<h2>Now you pay, not me</h2><p>I made a test payment of <b>' + rs(p.limit) + '</b> ready. Only you can pay it, on Razorpay’s test page. That page asks for a phone and an email: they go to Razorpay, not to me.</p>' +
        '<div class="acts">' + (ok ? '<a class="btn" href="' + p.pay + '" target="_blank" rel="noopener noreferrer">Open the test payment</a>' : '') + '<button class="quiet" type="button" data-go="no">Take my yes back</button></div>' +
        '<p class="muted" role="status">I ask Razorpay every few seconds. This changes by itself when they say it is paid.</p>');
    } else {
      paint(tag + '<h2>✅ Your yes went through</h2>' + (p.why ? '<p class="muted">' + chEsc(p.why) + '</p>' : '') + '<p>You said yes to ' + chEsc(p.thing) + ' from <b>' + chEsc(p.picked ? p.picked.name : 'the shop') + '</b> in ' + chEsc(p.city) + ', for up to <b>' + rs(p.limit) + '</b>. ' +
        (p.by === 'razorpay' ? 'Razorpay’s test page took it (in a test, even a cancelled payment can count as paid).' : 'It went through my own practice till.') + ' <b>No real money moved, and nothing was ordered.</b></p>' +
        '<p><b>Want the real thing?</b> Ask the shop yourself:</p><blockquote id="realWords"></blockquote>' + unsaid() +
        '<div class="acts"><button type="button" data-go="copy">Copy these words</button>' + (p.picked ? map(p.picked) : '') + '</div><div class="acts"><button class="quiet" type="button" data-go="no">Start again</button><button class="quiet" type="button" data-go="close">Close</button></div>');
      say();
    }
  }
  function say() { const w = d.querySelector('#realWords'), y = d.querySelector('#realYes'); if (w) w.textContent = words(); if (y) y.textContent = 'Yes, pay ' + rs(limit()) + ' (test)'; }
  async function ask(body, text) {
    if (pressed) return;                    // one press at a time. A press never waits for the quiet question that runs every 3 s:
    const mine = ++newest;                  // the older answer is thrown away
    pressed = !!text; clearTimeout(timer);
    if (text) wait(text);
    let r = null, data = {};
    try {
      r = await fetch(url, {method: 'POST', headers: Object.assign({'Content-Type': 'application/json'}, typeof headers === 'function' ? headers() : headers), body: JSON.stringify(Object.assign({id: id, city: city || undefined}, body))});
      data = await r.json().catch(() => ({}));
    } catch (e) { /* no connection: said below */ }
    if (mine !== newest) return;
    pressed = false;
    if (!d.open || d.dataset.run !== run) return;
    if (r && r.ok) {
      const same = p && p.status === 'paying' && data.status === 'paying';
      p = data; if (!same) draw();
    } else if (text) {
      paint(tag + '<h2>That did not work</h2><p class="err" role="alert">' + chEsc(data.error || 'The page lost its connection.') + '</p><div class="acts"><button type="button" data-go="again">Try again</button><button class="quiet" type="button" data-go="close">Close</button></div>');
    }
    if (p && p.status === 'paying') timer = setTimeout(() => ask({}), 3000);
  }
  d.dataset.run = run;
  d.onchange = say;
  d.onclose = () => { clearTimeout(timer); d.dataset.run = ''; };
  d.onkeydown = e => { if (e.key === 'Enter' && e.target.id === 'realCity') { e.preventDefault(); d.querySelector('[data-go=city]').click(); } };
  d.onclick = async e => {
    const b = e.target.closest('button[data-go]'); if (!b) return;
    const go = b.dataset.go;
    if (go === 'close') return d.close();
    if (go === 'yes') return ask({do: 'yes', shop: (d.querySelector('input[name=realShop]:checked') || {}).value, limit: limit()}, 'Making the test payment ready');
    if (go === 'no') return ask({do: 'no'}, 'Starting again');
    if (go === 'again') return ask({}, 'Looking for a shop');
    if (go === 'city') { const c = d.querySelector('#realCity').value.trim(); if (!c) return; city = c; return ask({}, 'Looking for a shop in ' + c); }
    if (go === 'copy') { try { await navigator.clipboard.writeText(words()); b.textContent = 'Copied'; } catch (err) { prompt('Copy this:', words()); } }
  };
  d.showModal();
  ask({}, 'Looking for a shop');
}
