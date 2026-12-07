/* JARVIS — Kart paneli.

   Python (jarvis/cards.py) ekrana bir "deste" getirir: haberler, dosyalar, aramalar, herhangi bir liste.
   Kullanıcı elle (sürükle, dokunarak kaydır), tuşla (← →, Enter, 1-4, Esc) ya da sesle ("sonraki", "şunu aç") gezer.

   Güvenlik: sayfa yalnızca GÖSTERİR. Kartın `url`, dosya yolu, araç adı gibi çalıştırılan şeyleri Python kendi
   kopyasında tutar; sayfa "şu karttaki şu düğmeye basıldı" (indeks) der. Yazılar textContent ile basılır (HTML yok).
   Python bu sayfaya `window.JarvisCards.*` ile konuşur; olayları `drain()` ile toplar.
*/
"use strict";
(function(){
  const mk = (tag, cls, text) => { const e = document.createElement(tag); if(cls) e.className = cls; if(text != null) e.textContent = text; return e; };
  const post = (kind, data) => { try{ if(typeof send === "function") return send(kind, data); }catch(e){ console.error(e); } };
  const HINT = "← → GEZ · ENTER AÇ · 1-4 DÜĞME · SÜRÜKLE · ESC KAPAT";

  let ov, track, head, countEl, dotsEl, toastEl, hintEl;
  let deck = null, idx = 0, events = [], drag = null, raf = 0, toastT = 0, isOpen = false;
  let forms = {};   // kart indeksi -> {fields: {ad: değer}, resultEl, form}

  function ensure(){
    if(ov) return;
    ov = mk("div", "cards-ov");
    ov.setAttribute("role", "dialog");
    ov.setAttribute("aria-label", "Kartlar");
    head = mk("div", "cards-head");
    head.appendChild(mk("span", "cards-title"));
    countEl = mk("span", "cards-count");
    head.appendChild(countEl);
    const x = mk("button", "cards-x", "✕");
    x.type = "button"; x.title = "Kapat (Esc)"; x.setAttribute("aria-label", "Kapat");
    x.addEventListener("click", () => close());
    head.appendChild(x);
    const prev = mk("button", "cards-nav prev", "‹");
    prev.type = "button"; prev.title = "Önceki (←)"; prev.setAttribute("aria-label", "Önceki");
    prev.addEventListener("click", () => move(-1));
    const next = mk("button", "cards-nav next", "›");
    next.type = "button"; next.title = "Sonraki (→)"; next.setAttribute("aria-label", "Sonraki");
    next.addEventListener("click", () => move(1));
    track = mk("div", "cards-track");
    track.tabIndex = 0;
    dotsEl = mk("div", "cards-dots");
    toastEl = mk("div", "cards-toast");
    hintEl = mk("div", "cards-hint", HINT);
    for(const n of [head, prev, track, next, dotsEl, toastEl, hintEl]) ov.appendChild(n);
    document.body.appendChild(ov);

    track.addEventListener("scroll", () => {
      if(raf) return;
      raf = requestAnimationFrame(() => { raf = 0; setActive(nearest()); });
    }, {passive: true});
    // fare ile sürükleyerek kaydır (dokunmatik ve izleme dörtgeni zaten yerel kaydırır)
    track.addEventListener("pointerdown", e => {
      if(e.pointerType !== "mouse" || e.button !== 0 || e.target.closest("button, a, .card-body, .card-form")) return;
      drag = {x: e.clientX, left: track.scrollLeft, moved: false};
      track.classList.add("drag");
      try{ track.setPointerCapture(e.pointerId); }catch(_){}
    });
    track.addEventListener("pointermove", e => {
      if(!drag) return;
      const dx = e.clientX - drag.x;
      if(Math.abs(dx) > 3) drag.moved = true;
      track.scrollLeft = drag.left - dx;
    });
    const endDrag = () => {
      if(!drag) return;
      drag = null;
      track.classList.remove("drag");
      goto(nearest());
    };
    track.addEventListener("pointerup", endDrag);
    track.addEventListener("pointercancel", endDrag);
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("resize", () => { if(isOpen){ fit(); goto(idx, false); } });
  }

  function fit(){
    // Kart alanı sohbet çubuğunun üstünde biter: konuşma ve yazma açık kalır.
    // Dock'un gerçek üst kenarına göre (yüksekliğine değil): dock'un kendi boşlukları ya da animasyonu olsa da taşmaz.
    const dock = document.getElementById("dock");
    const top = dock ? dock.getBoundingClientRect().top : window.innerHeight - 96;
    ov.style.bottom = Math.max(60, Math.ceil(window.innerHeight - top) + 6) + "px";
  }

  function build(){
    track.textContent = "";
    dotsEl.textContent = "";
    forms = {};
    deck.cards.forEach((c, i) => {
      const a = mk("article", "card");
      a.dataset.i = String(i);
      if(typeof c.image === "string" && /^https?:\/\//i.test(c.image)){
        const img = new Image();
        img.className = "card-img"; img.alt = ""; img.loading = "lazy"; img.draggable = false;
        img.referrerPolicy = "no-referrer";
        img.addEventListener("error", () => img.remove());
        img.src = c.image;                         // (yalnızca https:// yukarıda doğrulandı)
        a.appendChild(img);
      }
      const inner = mk("div", "card-in");
      if(c.form) a.classList.add("has-form");
      if(c.badge) inner.appendChild(mk("span", "card-badge", c.badge));
      inner.appendChild(mk("h3", "card-title", c.title || ""));
      if(c.subtitle) inner.appendChild(mk("div", "card-sub", c.subtitle));
      if(c.body) inner.appendChild(mk("div", "card-body" + (c.form ? " short" : ""), c.body));
      if(c.form) inner.appendChild(buildForm(i, c.form));
      if(c.meta) inner.appendChild(mk("div", "card-meta", c.meta));
      const acts = c.actions || [];
      if(acts.length){
        const row = mk("div", "card-acts");
        acts.slice(0, 4).forEach((act, j) => {
          const b = mk("button", "card-act" + (act.kind === "say" ? " ask" : ""), (j + 1) + "  " + (act.label || "AÇ"));
          b.type = "button";
          b.addEventListener("click", ev => { ev.stopPropagation(); activate(i, j); });
          row.appendChild(b);
        });
        inner.appendChild(row);
      }
      a.appendChild(inner);
      a.addEventListener("click", () => { if(!(drag && drag.moved) && i !== idx) goto(i); });
      track.appendChild(a);
      const d = mk("button", "cards-dot");
      d.type = "button"; d.setAttribute("aria-label", (i + 1) + ". kart");
      d.addEventListener("click", () => goto(i));
      dotsEl.appendChild(d);
    });
    head.querySelector(".cards-title").textContent = deck.title || "";
  }

  // ---- form kartı: seçim düğmeleri, sayı kutuları, HESAPLA, sonuç ---------------------------------
  function buildForm(i, f){
    const st = {values: {}, inputs: {}, form: f};
    forms[i] = st;
    const box = mk("div", "card-form");
    (f.fields || []).forEach(fd => {
      const row = mk("div", "fld");
      const lab = mk("label", "fld-l", fd.label + (fd.required ? " *" : ""));
      row.appendChild(lab);
      const setVal = v => { st.values[fd.name] = v; };
      setVal(fd.value == null ? "" : String(fd.value));
      if(fd.type === "select"){
        const opts = fd.options || [];
        if(opts.length <= 5){
          const grp = mk("div", "chips");
          grp.setAttribute("role", "radiogroup"); grp.setAttribute("aria-label", fd.label);
          const paint = () => Array.prototype.forEach.call(grp.children, b => { const on = b.dataset.v === st.values[fd.name]; b.classList.toggle("on", on); b.setAttribute("aria-checked", on ? "true" : "false"); });
          opts.forEach(o => {
            const b = mk("button", "chip", o.l); b.type = "button"; b.dataset.v = o.v; b.setAttribute("role", "radio");
            b.addEventListener("click", ev => { ev.stopPropagation(); setVal(o.v); paint(); });
            grp.appendChild(b);
          });
          st.inputs[fd.name] = {set: v => { setVal(v); paint(); }};
          paint();
          row.appendChild(grp);
        }else{
          const sel = mk("select", "fld-in");
          opts.forEach(o => { const op = mk("option", null, o.l); op.value = o.v; sel.appendChild(op); });
          sel.value = st.values[fd.name];
          sel.addEventListener("change", () => setVal(sel.value));
          lab.htmlFor = ""; sel.setAttribute("aria-label", fd.label);
          st.inputs[fd.name] = {set: v => { setVal(v); sel.value = v; }};
          row.appendChild(sel);
        }
      }else{
        const wrap = mk("div", "fld-wrap");
        const inp = mk("input", "fld-in");
        inp.type = "text"; inp.autocomplete = "off"; inp.spellcheck = false;
        if(fd.type === "number") inp.inputMode = "decimal";
        inp.value = st.values[fd.name]; inp.setAttribute("aria-label", fd.label);
        inp.addEventListener("input", () => setVal(inp.value));
        inp.addEventListener("keydown", ev => {
          ev.stopPropagation();
          if(ev.key === "Enter"){ ev.preventDefault(); submit(i); }
          else if(ev.key === "Escape"){ inp.blur(); }
        });
        inp.addEventListener("pointerdown", ev => ev.stopPropagation());
        wrap.appendChild(inp);
        if(fd.unit) wrap.appendChild(mk("span", "fld-u", fd.unit));
        st.inputs[fd.name] = {set: v => { setVal(v); inp.value = v; }};
        row.appendChild(wrap);
      }
      if(fd.hint) row.appendChild(mk("div", "fld-h", fd.hint));
      box.appendChild(row);
    });
    const go = mk("button", "card-act go", f.submit || "HESAPLA");
    go.type = "button";
    go.addEventListener("click", ev => { ev.stopPropagation(); submit(i); });
    box.appendChild(go);
    st.resultEl = mk("div", "card-result");
    st.resultEl.setAttribute("role", "status"); st.resultEl.setAttribute("aria-live", "polite");
    box.appendChild(st.resultEl);
    return box;
  }

  function submit(i){
    const st = forms[i];
    if(!st) return;
    st.resultEl.className = "card-result"; st.resultEl.textContent = "Hesaplanıyor…";
    st.resultEl.classList.add("on");
    events.push({t: "submit", card: i, values: Object.assign({}, st.values)});
  }

  function setField(i, name, value){
    const st = forms[i];
    if(st && st.inputs[name]) st.inputs[name].set(value == null ? "" : String(value));
    goto(i);
  }

  function result(i, text, ok){
    const st = forms[i];
    if(!st) return;
    const el = st.resultEl;
    el.textContent = "";
    el.className = "card-result on " + (ok ? "ok" : "err");
    el.appendChild(mk("div", "res-t", String(text || "")));
    if(ok){
      const b = mk("button", "card-act ask", "AÇIKLA");
      b.type = "button";
      b.addEventListener("click", ev => { ev.stopPropagation(); post("text", {text: "Ekrandaki hesabın sonucu: " + String(text).slice(0, 700) + " — bunu sade bir dille açıkla ve dikkat edilecek noktaları söyle."}); toast("Soruldu: açıkla"); });
      el.appendChild(b);
    }
    el.scrollIntoView({block: "nearest"});
  }

  function nearest(){
    const r = track.getBoundingClientRect(), mid = r.left + r.width / 2;
    let best = 0, bd = Infinity;
    Array.prototype.forEach.call(track.children, (c, i) => {
      const cr = c.getBoundingClientRect(), d = Math.abs(cr.left + cr.width / 2 - mid);
      if(d < bd){ bd = d; best = i; }
    });
    return best;
  }

  function setActive(i){
    if(!deck) return;
    i = Math.max(0, Math.min(deck.cards.length - 1, i));
    idx = i;
    Array.prototype.forEach.call(track.children, (c, k) => c.classList.toggle("on", k === i));
    Array.prototype.forEach.call(dotsEl.children, (d, k) => d.classList.toggle("on", k === i));
    countEl.textContent = (i + 1) + " / " + deck.cards.length;
    ov.querySelector(".cards-nav.prev").disabled = i <= 0;
    ov.querySelector(".cards-nav.next").disabled = i >= deck.cards.length - 1;
  }

  function goto(i, smooth){
    if(!deck || !deck.cards.length) return;
    i = Math.max(0, Math.min(deck.cards.length - 1, i));
    const c = track.children[i];
    if(c){
      const left = c.offsetLeft - (track.clientWidth - c.clientWidth) / 2;
      track.scrollTo({left: Math.max(0, left), behavior: smooth === false ? "auto" : "smooth"});
    }
    setActive(i);
  }

  function move(n){ goto(idx + n); }

  function toast(msg){
    if(!toastEl) return;
    toastEl.textContent = String(msg || "").slice(0, 160);
    toastEl.classList.add("on");
    clearTimeout(toastT);
    toastT = setTimeout(() => toastEl.classList.remove("on"), 3200);
  }

  function activate(i, j){
    const c = deck && deck.cards[i], a = c && (c.actions || [])[j];
    if(!a) return;
    if(a.kind === "say"){
      post("text", {text: a.text || ""});          // sohbet kutusuna yazılmış gibi: model cevap verir
      toast("Soruldu: " + (a.label || ""));
    }else{
      events.push({t: "action", card: i, action: j});
    }
  }

  function onKey(e){
    if(!isOpen || e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target;
    if(t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return;
    const k = e.key;
    if(k === "ArrowRight" || k === "ArrowDown" && !t.closest(".card-body")){ move(1); }
    else if(k === "ArrowLeft" || k === "ArrowUp" && !t.closest(".card-body")){ move(-1); }
    else if(k === "Home"){ goto(0); }
    else if(k === "End"){ goto(deck.cards.length - 1); }
    else if(k === "Enter"){ if(t && t.tagName === "BUTTON") return; activate(idx, 0); }
    else if(/^[1-4]$/.test(k)){ activate(idx, Number(k) - 1); }
    else if(k === "Escape"){ close(); }
    else return;
    e.preventDefault();
    e.stopPropagation();
  }

  function show(d){
    if(!d || !Array.isArray(d.cards) || !d.cards.length) return;
    ensure();
    deck = d;
    build();
    isOpen = true;
    fit();
    ov.classList.add("open");
    document.body.classList.add("cards-open");
    events = [];
    requestAnimationFrame(() => goto(Math.max(0, Math.min(d.cards.length - 1, d.start || 0)), false));
  }

  function close(){
    if(!isOpen) return;
    isOpen = false;
    ov.classList.remove("open");
    document.body.classList.remove("cards-open");
    events.push({t: "close"});
  }

  window.JarvisCards = {
    show, close, move, goto: i => goto(i), toast, activate, result, setField, submit,
    state(){ return {open: isOpen, index: idx, count: deck ? deck.cards.length : 0, title: deck ? deck.title : ""}; },
    drain(){ const e = events; events = []; return e; },
  };
})();
