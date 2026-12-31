/* SUBANIMATIONS — website + real API client */
(function () {
  "use strict";

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ------------------------------------------------------------------ */
  /* state                                                              */
  /* ------------------------------------------------------------------ */
  var state = {
    me: null,
    meError: "",
    voices: [],
    voice: "adam-deeper",
    mode: "write",
    genre: null,
    fast: false,
    busy: false,
    filming: false,
    stories: {},
    castName: "",
    freeMode: false,
    linked: false,
    hasPaid: false,
    videos: [],
    payments: [],
    pricing: null,
    audio: null,
    sampleBtn: null,
    pollTimer: 0,
    checkoutItem: "",
    quote: null,
    pluginCode: "",
    contactTimer: 0
  };

  try {
    state.castName = localStorage.getItem("subanimations.castName") || localStorage.getItem("roshot.castName") || "";
  } catch (e) { /* private mode */ }

  var toast = $("#toast");
  var toastTimer = 0;

  function say(message) {
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add("is-on");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toast.classList.remove("is-on"); }, 3400);
  }

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c];
    });
  }

  function digits(value) {
    return String(value == null ? "" : value).replace(/\D/g, "");
  }

  function money(cents) {
    return "$" + (Number(cents || 0) / 100).toFixed(2);
  }

  function fmtDuration(seconds) {
    var s = Math.max(0, Math.round(Number(seconds) || 0));
    return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
  }

  function fmtDate(stamp) {
    if (!stamp) return "";
    try {
      return new Date(Number(stamp) * 1000).toLocaleDateString(undefined, {
        month: "short", day: "numeric", year: "numeric"
      });
    } catch (e) { return ""; }
  }

  function genreLabel(genre) {
    return ({
      mystery: "Viral", horror: "Creepy", heartfelt: "Feel-good",
      comedy: "Funny", epic: "Epic"
    })[genre] || "Story";
  }

  function copyText(text, done) {
    text = String(text || "");
    var finish = function () { say(done || "Copied."); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(finish).catch(function () { fallbackCopy(text, finish); });
    } else {
      fallbackCopy(text, finish);
    }
  }

  function fallbackCopy(text, finish) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try { document.execCommand("copy"); } catch (e) { /* ignore */ }
    area.remove();
    finish();
  }

  /* ------------------------------------------------------------------ */
  /* api                                                                */
  /* ------------------------------------------------------------------ */
  function api(path, options) {
    options = options || {};
    var headers = {};
    var body = options.body;
    if (body != null && typeof body !== "string") {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(body);
    }
    if (options.headers) {
      Object.keys(options.headers).forEach(function (k) { headers[k] = options.headers[k]; });
    }
    return fetch(path, {
      method: options.method || (body != null ? "POST" : "GET"),
      headers: headers,
      body: body,
      credentials: "same-origin",
      cache: "no-store"
    }).then(function (res) {
      return res.text().then(function (text) {
        var data;
        try { data = text ? JSON.parse(text) : {}; }
        catch (e) { data = { error: text || ("Server error (" + res.status + ")") }; }
        if (!res.ok) {
          var fallback = res.status === 404
            ? "The SUBANIMATIONS server is not reachable (404)."
            : "Request failed (" + res.status + ")";
          var err = new Error(data.error || fallback);
          err.status = res.status;
          err.data = data;
          throw err;
        }
        return data;
      });
    });
  }

  /* ------------------------------------------------------------------ */
  /* dialogs                                                            */
  /* ------------------------------------------------------------------ */
  function openDialog(dialog) {
    if (!dialog) return;
    $$("dialog[open]").forEach(function (d) {
      if (d !== dialog) closeDialog(d);
    });
    if (typeof dialog.showModal === "function") {
      if (!dialog.open) dialog.showModal();
    } else {
      dialog.setAttribute("open", "");
    }
  }

  function closeDialog(dialog) {
    if (!dialog) return;
    if (typeof dialog.close === "function" && dialog.open) dialog.close();
    else dialog.removeAttribute("open");
  }

  function closeAllDialogs() {
    $$("dialog[open]").forEach(closeDialog);
  }

  /* ------------------------------------------------------------------ */
  /* nav + credits                                                      */
  /* ------------------------------------------------------------------ */
  var nav = $(".nav");
  function onScroll() {
    if (nav) nav.classList.toggle("is-stuck", window.scrollY > 8);
  }
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  function renderCredits() {
    var free = state.freeMode;
    var total = state.me ? Number(state.me.credits || 0) : 0;
    var navCredits = $("#nav-credits");
    if (navCredits) {
      if (state.me) {
        navCredits.textContent = free ? "Free" : total;
        navCredits.hidden = false;
      } else {
        navCredits.hidden = true;
      }
    }
    var demoCredits = $("#demo-credits");
    if (demoCredits) demoCredits.textContent = free ? "Free beta · unlimited" : total + " credits";
    var acctCredits = $("#acct-credits");
    if (acctCredits) acctCredits.textContent = free ? "∞" : total;
    var acctLabel = $("#acct-credit-label");
    if (acctLabel) acctLabel.textContent = free ? "free videos" : "credits";
  }

  function loadMe() {
    return api("/api/me").then(function (data) {
      state.me = data.user || null;
      state.meError = "";
      state.videos = data.videos || [];
      state.payments = data.payments || [];
      state.pricing = data.pricing || state.pricing;
      state.freeMode = !!(data.freeMode || (state.pricing && state.pricing.freeMode));
      state.linked = !!data.linked;
      state.hasPaid = !!data.hasPaid;
      renderCredits();
      if ($("#account-dialog") && $("#account-dialog").open) renderAccount();
      return data;
    }).catch(function (err) {
      state.meError = (err && err.message) || "Request failed";
      console.warn("SUBANIMATIONS: could not load account", err);
      renderCredits();
      if ($("#account-dialog") && $("#account-dialog").open) renderAccount();
      return null;
    });
  }

  /* ------------------------------------------------------------------ */
  /* voices                                                             */
  /* ------------------------------------------------------------------ */
  function voiceById(id) {
    return state.voices.filter(function (v) { return v.id === id; })[0] || null;
  }

  function updateVoiceLabel() {
    var label = $("#demo-voice span");
    var voice = voiceById(state.voice);
    if (label) label.textContent = voice ? voice.name : "Adam · Deeper";
  }

  function voiceCard(v, pick) {
    var selected = v.id === state.voice;
    var rec = v.default ? '<em class="voice__rec">Default</em>' :
      (v.tier === "free" ? '<em class="voice__rec">Free</em>' : "");
    if (pick) rec = selected ? '<em class="voice__rec">Selected</em>' : rec;
    return '<li><button type="button" class="voice' + (pick && selected ? " is-selected" : "") + '"' +
      ' data-' + (pick ? "pick-voice" : "voice") + '="' + esc(v.id) + '"' +
      ' aria-pressed="' + (selected ? "true" : "false") + '">' +
      '<span class="voice__play" aria-hidden="true"></span>' +
      '<span class="voice__name">' + esc(v.name) + rec + '</span>' +
      '<span class="voice__meta">' + esc(v.desc || "") + '</span>' +
      '</button></li>';
  }

  function renderVoiceGrids() {
    var premium = state.voices.filter(function (v) { return v.tier === "premium"; });
    var free = state.voices.filter(function (v) { return v.tier === "free"; });
    var list = $("#voices-list");
    var freeList = $("#voices-free");
    if (list) {
      list.innerHTML = premium.length ? premium.map(function (v) { return voiceCard(v, false); }).join("") :
        '<li class="voice voice--ghost"><span class="voice__play"></span><span class="voice__name">Voices are offline</span><span class="voice__meta">The voice server is not connected right now.</span></li>';
    }
    if (freeList) {
      freeList.innerHTML = free.map(function (v) { return voiceCard(v, false); }).join("");
    }
  }

  function renderVoicePicker() {
    var list = $("#voice-pick");
    if (!list) return;
    list.innerHTML = state.voices.length ? state.voices.map(function (v) { return voiceCard(v, true); }).join("") :
      '<li class="voice voice--ghost"><span class="voice__play"></span><span class="voice__name">Loading voices…</span><span class="voice__meta">Real neural samples</span></li>';
  }

  function loadVoices() {
    return api("/api/voices").then(function (data) {
      state.voices = data.voices || [];
      if (!voiceById(state.voice)) {
        var def = state.voices.filter(function (v) { return v.default; })[0] || state.voices[0];
        if (def) state.voice = def.id;
      }
      renderVoiceGrids();
      renderVoicePicker();
      updateVoiceLabel();
    }).catch(function (err) {
      console.warn("SUBANIMATIONS: voices failed", err);
      var list = $("#voices-list");
      if (list) {
        list.innerHTML = '<li class="voice voice--ghost voice--retry"><span class="voice__play"></span>' +
          '<span class="voice__name">Could not load voices</span>' +
          '<span class="voice__meta">The voice server is not connected right now.</span>' +
          '<button type="button" class="voice__retry" data-act="retry-voices">Try again</button></li>';
      }
    });
  }

  function stopSample() {
    if (state.audio) {
      try { state.audio.pause(); } catch (e) { /* ignore */ }
      state.audio = null;
    }
    if (state.sampleBtn) {
      state.sampleBtn.classList.remove("is-playing");
      state.sampleBtn.setAttribute("aria-pressed", "false");
      state.sampleBtn.style.setProperty("--p", "0");
      state.sampleBtn = null;
    }
    var sample = $("#sample-line");
    if (sample) sample.classList.remove("is-playing");
    var now = $("#now-playing");
    if (now) now.textContent = "Tap a voice to hear it read this";
  }

  function playSample(id, btn) {
    var voice = voiceById(id);
    if (!voice) return;
    if (state.sampleBtn === btn && state.audio) {
      stopSample();
      return;
    }
    stopSample();

    var audio = new Audio(voice.sample);
    state.audio = audio;
    state.sampleBtn = btn;
    if (btn) {
      btn.classList.add("is-playing");
      btn.setAttribute("aria-pressed", "true");
      btn.style.setProperty("--p", "0");
    }
    var sample = $("#sample-line");
    if (sample) sample.classList.add("is-playing");
    var now = $("#now-playing");
    if (now) now.textContent = "Loading · " + voice.name;

    audio.addEventListener("timeupdate", function () {
      if (audio.duration && btn) btn.style.setProperty("--p", (audio.currentTime / audio.duration).toFixed(3));
    });
    audio.addEventListener("playing", function () {
      if (now) now.textContent = "Playing · " + voice.name;
    });
    audio.addEventListener("ended", stopSample);
    audio.addEventListener("error", function () {
      stopSample();
      say("That sample could not play. Check the server and try again.");
    });
    var attempt = audio.play();
    if (attempt && attempt.catch) {
      attempt.catch(function () {
        stopSample();
        say("Your browser blocked the sample. Tap the voice again.");
      });
    }
  }

  function selectVoice(id, play) {
    if (!voiceById(id)) return;
    state.voice = id;
    updateVoiceLabel();
    $$(".voice[data-voice], .voice[data-pick-voice]").forEach(function (btn) {
      var mine = btn.getAttribute("data-voice") === id || btn.getAttribute("data-pick-voice") === id;
      btn.setAttribute("aria-pressed", mine ? "true" : "false");
      if (btn.hasAttribute("data-pick-voice")) btn.classList.toggle("is-selected", mine);
      var rec = btn.querySelector(".voice__rec");
      if (rec && btn.hasAttribute("data-pick-voice")) {
        if (mine) rec.textContent = "Selected";
        else if (btn.getAttribute("data-pick-voice") === "adam-deeper") rec.textContent = "Default";
        else if (state.voices.filter(function (v) { return v.id === btn.getAttribute("data-pick-voice"); })[0] &&
                 state.voices.filter(function (v) { return v.id === btn.getAttribute("data-pick-voice"); })[0].tier === "free") rec.textContent = "Free";
        else rec.textContent = "";
      }
    });
    if (play) playSample(id, $(".voice[data-pick-voice='" + id + "']") || $(".voice[data-voice='" + id + "']"));
  }

  /* ------------------------------------------------------------------ */
  /* cast wall                                                          */
  /* ------------------------------------------------------------------ */
  var CAST = [
    "Boy", "Girl", "Teen", "Teen Girl", "Best Friend", "Cat Hood Kid", "Raincoat Kid", "Smart Kid",
    "Flame Kid", "Bully", "Jock", "Goth", "Popular Girl", "Mom", "Dad", "Grandpa", "Grandma", "Baby",
    "Little Sister", "Little Brother", "Neighbor", "Teacher", "Principal", "Coach", "Janitor",
    "Librarian", "Doctor", "Nurse", "Scientist", "Police Officer", "Security Guard", "Firefighter",
    "Judge", "Mayor", "Delivery Driver", "Construction Worker", "Farmer", "Chef", "Baker", "Pizza Guy",
    "King", "Queen", "Clown", "Thief", "Pirate", "Wizard"
  ];
  var SKIN = ["#F2C6A0", "#E0AC7E", "#C68B59", "#A9714B", "#7A4A2B", "#F7D7B5"];
  var SHIRT = ["#3E6BB5", "#B5493E", "#4E9A6B", "#8A5BB5", "#C97B2E", "#3C8FA8", "#B54E86", "#5C6B7A"];
  var HAIR = ["#2B1B12", "#5A3A1E", "#C79A4B", "#17171F", "#7A2E2E", "#D9D3C7"];
  var BACK = [
    ["#2A3C63", "#101828"], ["#4A2B52", "#120C18"], ["#2E4A3A", "#0C1712"],
    ["#6B3A2A", "#1A0E0B"], ["#3B3B63", "#12121E"], ["#5A4A2A", "#171208"]
  ];

  function hash(str) {
    var h = 2166136261;
    for (var i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return Math.abs(h);
  }

  function avatar(name, idx) {
    var h = hash(name);
    var skin = SKIN[h % SKIN.length];
    var shirt = SHIRT[(h >> 3) % SHIRT.length];
    var hair = HAIR[(h >> 6) % HAIR.length];
    var bg = BACK[(h >> 9) % BACK.length];
    var gid = "pcg" + idx;
    var hairStyle = (h >> 12) % 4;
    var hairShape = "";

    if (hairStyle === 0) {
      hairShape = '<rect x="110" y="150" width="100" height="30" rx="12" fill="' + hair + '"/>';
    } else if (hairStyle === 1) {
      hairShape = '<path d="M108 180v-18c0-24 20-38 52-38s52 14 52 38v18h-16v-12c-12 6-26 8-36 8s-24-2-36-8v12Z" fill="' + hair + '"/>';
    } else if (hairStyle === 2) {
      hairShape = '<rect x="106" y="148" width="108" height="22" rx="10" fill="' + hair + '"/><rect x="104" y="168" width="18" height="58" rx="8" fill="' + hair + '"/><rect x="198" y="168" width="18" height="58" rx="8" fill="' + hair + '"/>';
    } else {
      hairShape = '<circle cx="160" cy="150" r="54" fill="' + hair + '"/>';
    }

    return '' +
      '<svg viewBox="0 0 320 569" role="img" aria-label="' + esc(name) + '" xmlns="http://www.w3.org/2000/svg">' +
        '<defs>' +
          '<linearGradient id="' + gid + '" x1="0" y1="0" x2="1" y2="1">' +
            '<stop offset="0" stop-color="' + bg[0] + '"/><stop offset="1" stop-color="' + bg[1] + '"/>' +
          '</linearGradient>' +
          '<linearGradient id="' + gid + 's" x1="0" y1="0" x2="0" y2="1">' +
            '<stop offset="0" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".55"/>' +
          '</linearGradient>' +
        '</defs>' +
        '<rect width="320" height="569" fill="url(#' + gid + ')"/>' +
        '<circle cx="160" cy="120" r="120" fill="#fff" opacity=".05"/>' +
        '<ellipse cx="160" cy="500" rx="104" ry="20" fill="#000" opacity=".3"/>' +
        '<rect x="116" y="404" width="34" height="94" rx="14" fill="#20202B"/>' +
        '<rect x="170" y="404" width="34" height="94" rx="14" fill="#20202B"/>' +
        '<rect x="104" y="486" width="52" height="24" rx="10" fill="#0D0D13"/>' +
        '<rect x="164" y="486" width="52" height="24" rx="10" fill="#0D0D13"/>' +
        '<rect x="98" y="286" width="124" height="140" rx="30" fill="' + shirt + '"/>' +
        '<rect x="98" y="286" width="124" height="140" rx="30" fill="#000" opacity=".12"/>' +
        '<rect x="144" y="286" width="32" height="34" rx="12" fill="' + skin + '"/>' +
        '<rect x="72" y="300" width="34" height="118" rx="17" fill="' + shirt + '"/>' +
        '<rect x="214" y="300" width="34" height="118" rx="17" fill="' + shirt + '"/>' +
        '<circle cx="89" cy="424" r="17" fill="' + skin + '"/>' +
        '<circle cx="231" cy="424" r="17" fill="' + skin + '"/>' +
        '<rect x="104" y="150" width="112" height="126" rx="34" fill="' + skin + '"/>' +
        hairShape +
        '<rect x="126" y="208" width="16" height="20" rx="8" fill="#1A1620"/>' +
        '<rect x="178" y="208" width="16" height="20" rx="8" fill="#1A1620"/>' +
        '<rect x="142" y="248" width="36" height="8" rx="4" fill="#7A3A32"/>' +
        '<circle cx="120" cy="240" r="9" fill="#E8896F" opacity=".35"/>' +
        '<circle cx="200" cy="240" r="9" fill="#E8896F" opacity=".35"/>' +
        '<rect y="440" width="320" height="129" fill="#000" opacity=".18"/>' +
        '<rect width="320" height="569" fill="url(#' + gid + 's)"/>' +
      '</svg>';
  }

  function fillWall() {
    var a = $("#wall-a"), b = $("#wall-b");
    if (!a || !b) return;
    var half = Math.ceil(CAST.length / 2);
    var rows = [CAST.slice(0, half), CAST.slice(half)];
    [a, b].forEach(function (track, row) {
      var names = rows[row];
      var doubled = names.concat(names);
      track.innerHTML = doubled.map(function (name, i) {
        return '<figure class="pc">' + avatar(name, row * 100 + i) + '<figcaption>' + esc(name) + '</figcaption></figure>';
      }).join("");
      track.style.setProperty("--dur", (row === 0 ? 58 : 68) + "s");
    });
  }

  function addCastCard(name) {
    var track = $("#wall-a");
    if (!track) return;
    var figure = document.createElement("figure");
    figure.className = "pc pc--mine";
    figure.innerHTML = avatar(name, 900 + hash(name) % 99) + "<figcaption>" + esc(name) + "</figcaption>";
    track.appendChild(figure);
  }

  function castNames() {
    return String(state.castName || "")
      .split(/[,;]+|\band\b/i)
      .map(function (name) { return name.trim().replace(/^@/, ""); })
      .filter(Boolean)
      .slice(0, 3);
  }

  function updateCastNote() {
    var note = $("#cast-note");
    if (!note) return;
    var names = castNames();
    note.textContent = names.length
      ? "Starring " + names.join(", ") + " in your next story."
      : "Type up to three names, separated by commas. They star in your next story.";
  }

  /* ------------------------------------------------------------------ */
  /* demo chat                                                          */
  /* ------------------------------------------------------------------ */
  var msgs = $("#demo-msgs");
  var input = $("#demo-input");
  var send = $("#demo-send");

  function scrollMsgs() {
    if (msgs) msgs.scrollTop = msgs.scrollHeight;
  }

  function el(tag, cls, html) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (html != null) node.innerHTML = html;
    return node;
  }

  function aiBlock(said) {
    return '<div class="rs-msg rs-msg--ai">' +
      '<p class="rs-who"><span class="rs-av"><svg class="ic" width="13" height="13" viewBox="0 0 24 24" aria-hidden="true"><use href="#spark"/></svg></span>SUBANIMATIONS</p>' +
      '<p class="rs-said">' + said + '</p></div>';
  }

  function scriptText(story) {
    return (story.lines || []).map(function (line) {
      if (line.kind === "dialogue" && line.speakerName) return line.speakerName + ": " + line.text;
      return line.text;
    }).join("\n");
  }

  function storyCardHTML(story, sid, cost) {
    var cast = (story.cast || []).slice(0, 3).map(function (c) {
      return '<span class="is-ai">' + esc(c.name) + '</span>';
    }).join("");
    var script = scriptText(story);
    var words = story.wordCount || 0;
    var shots = (story.lines || []).length;
    return '<div class="rs-msg rs-msg--ai"><div class="rs-card" data-card="' + esc(sid) + '">' +
      '<p class="rs-card__eyebrow">Review your story</p>' +
      '<p class="rs-card__title">' + esc(story.title) + '</p>' +
      '<div class="rs-card__tags"><span>' + shots + ' shots</span><span>' + words + ' words</span>' +
        '<span>' + esc(genreLabel(story.genre)) + '</span>' + cast + '</div>' +
      '<p class="rs-card__script" data-view>' + esc(script) + '</p>' +
      '<textarea class="rs-card__edit" data-edit rows="7" spellcheck="false" hidden>' + esc(script) + '</textarea>' +
      '<p class="rs-card__hint">' + (state.freeMode || !cost ? 'Free while in beta. ' :
        'Filming costs ' + cost + ' credits. ') +
        'Edit the story, then press Film it.</p>' +
      '<div class="rs-card__btns">' +
        '<button type="button" class="rs-solid" data-act="film">▶ Film it</button>' +
        '<button type="button" class="rs-textbtn" data-act="edit">Edit story</button>' +
        '<button type="button" class="rs-textbtn" data-act="discard">Discard</button>' +
      '</div></div></div>';
  }

  function setSendBusy(busy) {
    state.busy = busy;
    if (send) {
      send.disabled = busy;
      send.classList.toggle("is-busy", busy);
    }
  }

  function autosize() {
    if (!input) return;
    input.style.height = "auto";
    input.style.height = Math.min(84, input.scrollHeight) + "px";
  }

  function sendPrompt(raw) {
    var text = String(raw || "").trim();
    if (!text) {
      if (input) input.focus();
      return;
    }
    if (state.busy) {
      say("One moment — still working on the last one.");
      return;
    }
    if (text.length < 3) {
      say("Give me a few more words to work with.");
      return;
    }
    if (!msgs) return;

    setSendBusy(true);
    var empty = $("#demo-empty");
    if (empty) empty.remove();
    if (input) {
      input.value = "";
      autosize();
    }

    msgs.appendChild(el("div", "rs-msg rs-msg--you", '<p class="rs-bubble">' + esc(text) + "</p>"));
    var typing = el("div", "rs-msg rs-msg--ai", '<span class="rs-typing"><i></i><i></i><i></i></span>');
    msgs.appendChild(typing);
    scrollMsgs();

    api("/api/story", {
      method: "POST",
      body: {
        prompt: text,
        mode: state.mode,
        genre: state.genre,
        voice: state.voice,
        cast: castNames()
      }
    }).then(function (data) {
      if (typing.parentElement) typing.remove();
      state.stories[data.id] = { story: data.story, cost: data.cost };
      var said = state.mode === "script"
        ? "Got it. I kept every word. Here's the story card — check it before filming."
        : "Writing your story. You can read it before filming.";
      msgs.insertAdjacentHTML("beforeend", aiBlock(said));
      msgs.insertAdjacentHTML("beforeend", storyCardHTML(data.story, data.id, data.cost));
      scrollMsgs();
      setSendBusy(false);
      if (data.credits != null && state.me) {
        state.me.credits = data.credits;
        renderCredits();
      }
    }).catch(function (err) {
      if (typing.parentElement) typing.remove();
      msgs.insertAdjacentHTML("beforeend", aiBlock(
        "I could not write that one: " + esc(err.message) + ". Try again in a moment."
      ));
      scrollMsgs();
      setSendBusy(false);
    });
  }

  function saveStory(card) {
    var sid = card.getAttribute("data-card");
    var edit = $("[data-edit]", card);
    var text = edit ? edit.value.trim() : "";
    if (text.length < 3) {
      say("Keep at least a few words in the script.");
      return;
    }
    var entry = state.stories[sid];
    api("/api/story/" + encodeURIComponent(sid), {
      method: "PATCH",
      body: {
        script: text,
        genre: entry ? entry.story.genre : state.genre,
        cast: castNames()
      }
    }).then(function (data) {
      state.stories[sid] = { story: data.story, cost: data.cost };
      var wrap = card.closest(".rs-msg");
      if (wrap) wrap.outerHTML = storyCardHTML(data.story, sid, data.cost);
      scrollMsgs();
      say("Story saved. Press Film it when ready.");
    }).catch(function (err) {
      say(err.message || "Could not save that story.");
    });
  }

  function toggleEdit(card) {
    var view = $("[data-view]", card);
    var edit = $("[data-edit]", card);
    var btn = $('[data-act="edit"]', card);
    if (!view || !edit) return;
    if (edit.hidden) {
      edit.hidden = false;
      view.hidden = true;
      if (btn) btn.textContent = "Save story";
      edit.focus();
      edit.setSelectionRange(edit.value.length, edit.value.length);
    } else {
      saveStory(card);
    }
  }

  function filmCard(card) {
    var sid = card.getAttribute("data-card");
    var entry = state.stories[sid];
    if (!entry) {
      say("That story expired. Send the idea again.");
      return;
    }
    if (state.filming) {
      say("One render at a time. This one is already filming.");
      return;
    }
    state.filming = true;
    setSendBusy(true);
    $$("button", card).forEach(function (b) { b.disabled = true; });

    api("/api/jobs", {
      method: "POST",
      body: { storyId: sid, voice: state.voice, fast: state.fast }
    }).then(function (data) {
      setSendBusy(false);
      if (data.credits != null && state.me) {
        state.me.credits = data.credits;
        renderCredits();
      }
      var wrap = card.closest(".rs-msg");
      var box = el("div", "rs-msg rs-msg--ai");
      box.innerHTML = progressHTML(data.job);
      if (wrap) wrap.replaceWith(box);
      scrollMsgs();
      pollJob(data.job.id, box);
    }).catch(function (err) {
      state.filming = false;
      setSendBusy(false);
      $$("button", card).forEach(function (b) { b.disabled = false; });
      if (err.status === 402) {
        msgs.insertAdjacentHTML("beforeend", '<div class="rs-msg rs-msg--ai">' +
          '<p class="rs-said">Not enough credits for this one. You need ' + esc((err.data && err.data.cost) || "more") +
          ' credits, and you have ' + esc((err.data && err.data.credits) || 0) + '.</p>' +
          '<div class="rs-chips"><button type="button" data-act="buy" data-item="pack_try">Buy 375 credits · $5.99</button>' +
          '<button type="button" data-act="buy" data-item="pack_small">Buy 1,250 credits · $14.99</button></div></div>');
      } else {
        msgs.insertAdjacentHTML("beforeend", aiBlock(
          "I could not start the render: " + esc(err.message) + "."
        ));
      }
      scrollMsgs();
      loadMe();
    });
  }

  /* Mirrors server/render.py STEPS and server/editor.py export stages. */
  var RENDER_STEPS = [
    { label: "Reading your script", at: 0.03 },
    { label: "Getting the camera angles", at: 0.06 },
    { label: "Recording the voiceover", at: 0.08 },
    { label: "Adding audio & music", at: 0.27 },
    { label: "Building the scenes", at: 0.36 },
    { label: "Filming shot by shot", at: 0.48 },
    { label: "Adding subtitles", at: 0.81 },
    { label: "Rendering the final cut", at: 0.84 },
    { label: "Packing your download", at: 0.98 }
  ];
  var EXPORT_STEPS = [
    { label: "Preparing the edit", at: 0.02 },
    { label: "Mixing the audio", at: 0.05 },
    { label: "Cutting the clips", at: 0.24 },
    { label: "Adding subtitles", at: 0.52 },
    { label: "Rendering the final cut", at: 0.56 },
    { label: "Packing your download", at: 0.95 }
  ];

  function stepsFor(job) {
    return job && job.kind === "export" ? EXPORT_STEPS : RENDER_STEPS;
  }

  function stepIndex(steps, pct) {
    var idx = 0;
    for (var i = 0; i < steps.length; i++) {
      if (pct >= steps[i].at) idx = i;
    }
    return idx;
  }

  function progressHTML(job) {
    var steps = stepsFor(job);
    return '<div class="rs-progress" data-kind="' + esc((job && job.kind) || "render") + '" data-p="0">' +
      '<div class="rs-progress__row"><b data-stage>' + esc((job && job.stage) || "Queued") + '</b><span data-pct>0%</span></div>' +
      '<div class="rs-progress__bar"><i data-fill style="width:0%"></i></div>' +
      '<ol class="rs-steps" aria-label="Render steps">' + steps.map(function (s, i) {
        return '<li data-step="' + i + '"><i aria-hidden="true"></i><span>' + esc(s.label) + '</span></li>';
      }).join("") + '</ol>' +
      '<p class="rs-progress__sub" data-sub></p>' +
      '</div>';
  }

  /* Updates the progress card in place so steps fade and the bar moves
     smoothly between polls instead of restarting on every refresh. */
  function paintProgress(box, job) {
    if (!box) return;
    var root = $(".rs-progress", box);
    if (!root || (root.getAttribute("data-kind") || "render") !== ((job && job.kind) || "render")) {
      box.innerHTML = progressHTML(job);
      root = $(".rs-progress", box);
    }
    if (!root) return;
    var steps = stepsFor(job);
    var prev = Number(root.getAttribute("data-p") || 0);
    var raw = Number(job && job.progress || 0);
    if (!isFinite(raw)) raw = 0;
    if (job && job.status === "done") raw = 1;
    var pct = Math.max(prev, Math.min(1, raw));
    root.setAttribute("data-p", String(pct));
    var idx = stepIndex(steps, pct);
    var activeLabel = steps[idx].label;
    var stage = (job && job.stage) || activeLabel;
    var stageEl = $("[data-stage]", root);
    if (stageEl) stageEl.textContent = stage;
    var pctEl = $("[data-pct]", root);
    if (pctEl) pctEl.textContent = Math.round(pct * 100) + "%";
    var fill = $("[data-fill]", root);
    if (fill) fill.style.width = (pct * 100).toFixed(1) + "%";
    var sub = $("[data-sub]", root);
    if (sub) {
      sub.textContent = (stage && stage !== activeLabel) ? stage :
        ((job && job.fast ? "Quick test · 1080 × 1920" : "1080 × 1920 · 30 fps") +
          (job && job.watermark ? " · watermark" : " · no watermark"));
    }
    $$("li[data-step]", root).forEach(function (li, i) {
      var want = i < idx ? "is-done" : (i === idx ? "is-now" : "is-next");
      if (li.className !== want) li.className = want;
      if (i === idx) li.setAttribute("aria-current", "step");
      else li.removeAttribute("aria-current");
    });
  }

  function pollJob(jid, box) {
    clearTimeout(state.pollTimer);
    api("/api/jobs/" + encodeURIComponent(jid)).then(function (data) {
      var job = data.job;
      if (!job) throw new Error("That render disappeared.");
      if (job.status === "done") {
        state.filming = false;
        renderJobDone(box, job);
        loadMe();
        return;
      }
      if (job.status === "error") {
        state.filming = false;
        renderJobError(box, job);
        loadMe();
        return;
      }
      paintProgress(box, job);
      state.pollTimer = setTimeout(function () { pollJob(jid, box); }, 900);
    }).catch(function (err) {
      state.filming = false;
      box.innerHTML = aiBlock("I lost contact with the renderer: " + esc(err.message) + ". Refreshing the account.");
      loadMe();
    });
  }

  function renderJobDone(box, job) {
    var v = job.video;
    if (!v) {
      box.innerHTML = aiBlock("The render finished, but the file is not available yet. Open your account in a moment.");
      return;
    }
    box.className = "rs-msg rs-msg--ai";
    box.innerHTML = '<div class="rs-done">' +
      '<p class="rs-done__t">Your short is ready.</p>' +
      '<video class="rs-done__video" src="' + esc(v.src) + '"' + (v.poster ? ' poster="' + esc(v.poster) + '"' : '') +
        ' controls playsinline preload="metadata"></video>' +
      '<p class="rs-done__s">1080 × 1920 · ' + fmtDuration(v.duration) + ' · code <b>' + esc(v.code) + '</b>' +
        (v.watermark ? ' · watermarked' : ' · no watermark') + '</p>' +
      '<div class="rs-done__btns">' +
        '<a class="rs-solid" href="' + esc(v.src) + '" download="' + esc(v.code) + '.mp4" data-dl="' + esc(v.code) + '">Download</a>' +
        '<button type="button" class="rs-textbtn" data-open-editor="' + esc(v.code) + '">Edit video</button>' +
        '<button type="button" class="rs-textbtn" data-act="copy" data-copy="' + esc(v.code) + '">Copy code</button>' +
        '<button type="button" class="rs-textbtn" data-act="open-video" data-code="' + esc(v.code) + '">Share page</button>' +
      '</div></div>';
    scrollMsgs();
  }

  function renderJobError(box, job) {
    box.innerHTML = '<div class="rs-done rs-done--bad">' +
      '<p class="rs-done__t">That render failed.</p>' +
      '<p class="rs-done__s">' + esc(job.error || "The renderer stopped.") +
        (state.freeMode ? ' Nothing was charged — press Film it again.' : ' Your credits were refunded.') + '</p>' +
      '<div class="rs-done__btns">' +
      (state.freeMode
        ? '<button type="button" class="rs-solid" data-act="open-account">Open account</button>'
        : '<button type="button" class="rs-solid" data-act="buy" data-item="pack_try">Buy credits</button>' +
          '<button type="button" class="rs-textbtn" data-act="open-account">Open account</button>') +
      '</div></div>';
    scrollMsgs();
  }

  /* ------------------------------------------------------------------ */
  /* reel                                                               */
  /* ------------------------------------------------------------------ */
  var reel = $("#reel-video");
  var reelPlay = $("#reel-play");
  var phoneSound = $("#phone-sound");

  function setReelSound(on) {
    if (!reel) return;
    reel.muted = !on;
    if (phoneSound) {
      phoneSound.setAttribute("aria-pressed", on ? "true" : "false");
      phoneSound.setAttribute("aria-label", on ? "Turn sound off" : "Turn sound on");
      var label = $(".phone__soundlabel", phoneSound);
      if (label) label.textContent = on ? "Sound on" : "Sound";
    }
  }

  function reelMissing() {
    if (reel) reel.hidden = true;
    if (reelPlay) reelPlay.hidden = true;
    if (phoneSound) phoneSound.hidden = true;
  }

  if (reel) {
    reel.addEventListener("error", reelMissing);
    reel.addEventListener("playing", function () {
      if (reelPlay) reelPlay.hidden = true;
      setReelSound(!reel.muted);
    });
    reel.addEventListener("pause", function () {
      if (reelPlay && !reel.ended) reelPlay.hidden = false;
    });
    reel.addEventListener("ended", function () {
      if (reelPlay) {
        reelPlay.hidden = false;
        var tx = $(".phone__playtx", reelPlay);
        if (tx) tx.textContent = "Watch again";
      }
    });
  }

  if (reelPlay) {
    reelPlay.addEventListener("click", function () {
      if (!reel || reel.hidden) {
        say("The demo video is still rendering. Try again in a moment.");
        return;
      }
      setReelSound(true);
      var attempt = reel.play();
      if (attempt && attempt.catch) {
        attempt.catch(function () {
          setReelSound(false);
          var p = reel.play();
          if (p && p.catch) p.catch(function () { say("Your browser blocked the demo."); });
          say("Tap Sound to hear the demo.");
        });
      }
    });
  }

  if (phoneSound) {
    phoneSound.addEventListener("click", function () {
      if (!reel || reel.hidden) {
        say("The demo video is still rendering. Try again in a moment.");
        return;
      }
      var on = reel.muted;
      setReelSound(on);
      if (on) {
        var attempt = reel.play();
        if (attempt && attempt.catch) attempt.catch(function () { setReelSound(false); });
      }
    });
  }

  /* ------------------------------------------------------------------ */
  /* account                                                            */
  /* ------------------------------------------------------------------ */
  function renderAccount() {
    var body = $("#account-body");
    if (!body) return;
    var u = state.me;
    if (!u) {
      if (state.meError) {
        var whoErr = $("#acct-who");
        if (whoErr) whoErr.textContent = "Account server offline";
        var acctCreditsErr = $("#acct-credits");
        if (acctCreditsErr) acctCreditsErr.textContent = "—";
        var acctLabelErr = $("#acct-credit-label");
        if (acctLabelErr) acctLabelErr.textContent = "offline";
        body.innerHTML = '<section class="acct__sec">' +
          '<h3>Could not reach the account server</h3>' +
          '<p class="acct__note">' + esc(state.meError) + ' The page loaded, but the live ' +
            'account and render server is not connected right now.</p>' +
          '<p class="acct__note">Press <b>Try again</b> in a moment. If this keeps happening, ' +
            'the online backend needs to be running and connected to this site.</p>' +
          '<button class="btn btn--fire btn--sm" type="button" data-act="retry-me">Try again</button>' +
          '</section>';
        return;
      }
      body.innerHTML = '<p class="acct__loading">Loading your account…</p>';
      return;
    }
    var plan = u.plan && u.plan !== "free" ? u.plan : "free";
    var planName = plan !== "free" && state.pricing && state.pricing.plans && state.pricing.plans[plan]
      ? state.pricing.plans[plan].name : "Free";
    var who = $("#acct-who");
    if (who) {
      who.textContent = u.guest
        ? "Guest account · saved in this browser"
        : (u.email || u.name || "Signed in") + (plan === "free" ? " · Free plan" : " · " + planName + " plan");
    }
    var html = "";

    if (state.freeMode) {
      html += '<section class="acct__sec">' +
        '<div class="acct__sechead"><h3>Access</h3><span class="pill is-on">Free beta</span></div>' +
        '<div class="acct__stats">' +
          '<div><b>∞</b><span>videos</span></div>' +
          '<div><b>19</b><span>voices</span></div>' +
          '<div><b>0</b><span>watermarks</span></div>' +
        '</div>' +
        '<p class="acct__note">Everything is unlocked: unlimited renders, every voice, clean MP4s. ' +
          'No card, no credits and no trial clock.</p>' +
        '</section>';
    } else {
      html += '<section class="acct__sec">' +
        '<div class="acct__sechead"><h3>Credits</h3>' +
        '<button class="btn btn--quiet btn--sm" type="button" data-buy="pack_small">Buy credits</button></div>' +
        '<div class="acct__stats">' +
          '<div><b>' + Number(u.credits || 0).toLocaleString() + '</b><span>total</span></div>' +
          '<div><b>' + Number(u.freeCredits || 0).toLocaleString() + '</b><span>free</span></div>' +
          '<div><b>' + Number(u.paidCredits || 0).toLocaleString() + '</b><span>paid</span></div>' +
        '</div>' +
        '<p class="acct__note">' + (plan === "free"
          ? "Free plan · 100 credits every 7 days. Any pack or plan removes the watermark."
          : esc(planName) + " plan" + (u.planRenewsAt ? " · renews " + esc(fmtDate(u.planRenewsAt)) : "") +
            ". Any purchase removes the watermark.") + '</p>' +
        (plan !== "free" ? '<button class="btn btn--quiet btn--sm" type="button" data-act="cancel-plan">Cancel plan</button>' : '') +
        '</section>';
    }

    if (u.guest) {
      html += '<section class="acct__sec">' +
        '<h3>Save your account</h3>' +
        '<p class="acct__note">You are using a guest account. Add an email so your videos and link codes follow you to another device.</p>' +
        '<div class="acct__forms">' +
          '<form class="acct__form" data-form="signup" novalidate>' +
            '<p class="acct__formtitle">Create account</p>' +
            '<div class="acct__field">' +
              '<label for="su-name">Name <i>(optional)</i></label>' +
              '<input id="su-name" name="name" type="text" maxlength="60" autocomplete="name" placeholder="Your name">' +
              '<em class="acct__err" data-err="name" hidden></em>' +
            '</div>' +
            '<div class="acct__field">' +
              '<label for="su-email">Email</label>' +
              '<input id="su-email" name="email" type="email" maxlength="200" autocomplete="email" placeholder="name@gmail.com" required aria-describedby="su-email-err">' +
              '<button class="acct__suggest" type="button" data-suggest hidden></button>' +
              '<em class="acct__err" id="su-email-err" data-err="email" hidden></em>' +
            '</div>' +
            '<div class="acct__field">' +
              '<label for="su-password">Password</label>' +
              '<input id="su-password" name="password" type="password" minlength="8" autocomplete="new-password" placeholder="At least 8 characters" required aria-describedby="su-pw-hint">' +
              '<div class="pw-meter" data-pw-meter data-score="0" aria-hidden="true"><i></i><i></i><i></i><i></i></div>' +
              '<p class="acct__pwhint" id="su-pw-hint" data-pw-hint>Use 8+ characters with letters and at least one number.</p>' +
              '<em class="acct__err" data-err="password" hidden></em>' +
            '</div>' +
            '<p class="acct__msg" data-msg hidden></p>' +
            '<button class="btn btn--fire btn--sm" type="submit">Create account</button>' +
          '</form>' +
          '<form class="acct__form" data-form="login" novalidate>' +
            '<p class="acct__formtitle">Sign in</p>' +
            '<div class="acct__field">' +
              '<label for="li-email">Email</label>' +
              '<input id="li-email" name="email" type="email" maxlength="200" autocomplete="email" placeholder="name@gmail.com" required>' +
              '<button class="acct__suggest" type="button" data-suggest hidden></button>' +
              '<em class="acct__err" data-err="email" hidden></em>' +
            '</div>' +
            '<div class="acct__field">' +
              '<label for="li-password">Password</label>' +
              '<input id="li-password" name="password" type="password" autocomplete="current-password" placeholder="Your password" required>' +
              '<em class="acct__err" data-err="password" hidden></em>' +
            '</div>' +
            '<p class="acct__msg" data-msg hidden></p>' +
            '<button class="btn btn--quiet btn--sm" type="submit">Sign in</button>' +
          '</form>' +
        '</div></section>';
    } else {
      html += '<section class="acct__sec">' +
        '<div class="acct__sechead"><h3>Account</h3><button class="btn btn--quiet btn--sm" type="button" data-act="signout">Sign out</button></div>' +
        '<p class="acct__note"><b>' + esc(u.email || "") + '</b> · signed in as ' + esc(u.name || "you") + '.</p>' +
        '</section>';
    }

    html += '<section class="acct__sec">' +
      '<div class="acct__sechead"><h3>Studio plugin</h3><span class="pill' + (state.linked ? " is-on" : "") + '">' +
        (state.linked ? "Linked" : "Not linked") + '</span></div>' +
      '<p class="acct__note">Linking lets the Roblox Studio plugin film and render videos under this account ' +
        'without ever seeing your password.</p>' +
      '<ol class="linksteps">' +
        '<li>Press <b>Create link code</b> here. You get a 6-character code that works once and expires in 15 minutes.</li>' +
        '<li>In Studio, open <b>Plugins → SUBANIMATIONS</b> → <b>Link account</b> and type the code.</li>' +
        '<li>The plugin trades the code for its own private access key, saved in Studio\'s plugin settings. ' +
          'Press <b>Unlink Studio</b> here to revoke that key at any time.</li>' +
      '</ol>' +
      (state.linked
        ? '<p class="acct__note"><b>Studio is linked.</b> Roblox Studio can film videos with this account. Unlink if you sold or reset the machine.</p>' +
          '<button class="btn btn--quiet btn--sm" type="button" data-act="unlink">Unlink Studio</button>'
        : '<p class="acct__note">Studio is not linked yet. Create a code to connect it.</p>' +
          '<button class="btn btn--fire btn--sm" type="button" data-act="plugin-code">Create link code</button>' +
          (state.pluginCode
            ? '<div class="linkcode"><p class="linkcode__label">Your one-time code</p><p class="linkcode__code">' +
              esc(state.pluginCode) + '</p><p class="linkcode__hint">Expires in 15 minutes and works once. Open Roblox Studio → ' +
              'Plugins → SUBANIMATIONS → Link account and type it there.</p><button class="btn btn--quiet btn--sm" type="button" ' +
              'data-act="copy" data-copy="' + esc(state.pluginCode) + '">Copy code</button></div>'
            : "")) +
      '</section>';

    html += '<section class="acct__sec">' +
      '<div class="acct__sechead"><h3>My videos</h3><span class="acct__count">' + state.videos.length + '</span></div>';
    if (!state.videos.length) {
      html += '<p class="acct__empty">No videos yet. Make one in the demo above or in Studio.</p>';
    } else {
      html += '<ul class="acct__videos">' + state.videos.map(function (v) {
        return '<li class="acct__video">' +
          '<span class="acct__thumb"' + (v.poster ? ' style="background-image:url(' + esc(v.poster) + ')"' : "") + '></span>' +
          '<div class="acct__vinfo"><b>' + esc(v.title) + '</b><span>' + fmtDuration(v.duration) + ' · code ' +
            esc(v.code) + (v.watermark ? " · watermarked" : "") + '</span></div>' +
          '<div class="acct__vbtns">' +
            '<a class="btn btn--quiet btn--sm" href="' + esc(v.src) + '" download="' + esc(v.code) + '.mp4" data-dl="' +
              esc(v.code) + '">Download</a>' +
            '<button class="btn btn--quiet btn--sm" type="button" data-open-editor="' +
              esc(v.code) + '">Edit</button>' +
            '<button class="btn btn--quiet btn--sm" type="button" data-act="open-video" data-code="' +
              esc(v.code) + '">Open</button>' +
          '</div></li>';
      }).join("") + '</ul>';
    }
    html += '</section>';

    if (!state.freeMode || state.payments.length) {
      html += '<section class="acct__sec"><h3>Billing</h3>';
      if (!state.payments.length) {
        html += '<p class="acct__empty">No purchases yet. Packs and plans appear here with a receipt.</p>';
      } else {
        html += '<ul class="acct__pays">' + state.payments.map(function (p) {
          return '<li><div><b>' + esc(p.item) + '</b><span>' + esc(fmtDate(p.createdAt)) + ' · ' +
            Number(p.credits || 0).toLocaleString() + ' credits</span></div>' +
            '<div class="acct__payright"><b>' + money(p.amount * 100) + '</b><span>receipt ' + esc(p.receipt || "") + '</span></div></li>';
        }).join("") + '</ul>';
      }
      html += '<p class="acct__note">Receipts are stored with this account. See the <a href="/refunds">Refund Policy</a>.</p></section>';
    }

    body.innerHTML = html;
  }

  function openAccount() {
    closeAllDialogs();
    openDialog($("#account-dialog"));
    var body = $("#account-body");
    if (body && !state.me) body.innerHTML = '<p class="acct__loading">Loading your account…</p>';
    renderAccount();
    loadMe();
  }

  /* ------------------------------------------------------------------ */
  /* auth: client-side checks that mirror server/auth.py                */
  /* ------------------------------------------------------------------ */
  var EMAIL_RE = /^[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$/;
  var DISPOSABLE = ("10minutemail.com 10minutemail.net 20minutemail.com 33mail.com burnermail.io dispostable.com " +
    "emailondeck.com fakeinbox.com getairmail.com getnada.com grr.la guerrillamail.biz guerrillamail.com " +
    "guerrillamail.de guerrillamail.info guerrillamail.net guerrillamail.org guerrillamailblock.com harakirimail.com " +
    "inboxbear.com mailcatch.com maildrop.cc mailinator.com mailnesia.com mintemail.com moakt.com mohmal.com " +
    "pokemail.net sharklasers.com spam4.me temp-mail.io temp-mail.org tempail.com tempmail.com tempmail.net " +
    "tempmailo.com tempr.email throwawaymail.com thrashmail.com yopmail.com yopmail.fr yopmail.net emailfake.com " +
    "fakemail.net mailsac.com mail.tm").split(" ").reduce(function (m, d) { m[d] = 1; return m; }, {});
  var NO_MAIL = { "example.com": 1, "example.org": 1, "example.net": 1, "localhost": 1, "test.com": 1 };
  var DOMAIN_TYPOS = {
    "gmial.com": "gmail.com", "gmai.com": "gmail.com", "gamil.com": "gmail.com", "gmail.co": "gmail.com",
    "gmail.con": "gmail.com", "gmail.cm": "gmail.com", "gmail.om": "gmail.com", "gmaill.com": "gmail.com",
    "gnail.com": "gmail.com", "gmailcom": "gmail.com", "yaho.com": "yahoo.com", "yahooo.com": "yahoo.com",
    "yahoo.co": "yahoo.com", "yahoo.con": "yahoo.com", "yhaoo.com": "yahoo.com", "hotmial.com": "hotmail.com",
    "hotmai.com": "hotmail.com", "hotmal.com": "hotmail.com", "hotmail.co": "hotmail.com", "hotmail.con": "hotmail.com",
    "outlok.com": "outlook.com", "outloo.com": "outlook.com", "outlook.co": "outlook.com", "outlook.con": "outlook.com",
    "iclod.com": "icloud.com", "icloud.co": "icloud.com", "icloud.con": "icloud.com", "protonmai.com": "protonmail.com",
    "proton.me.con": "proton.me"
  };
  var EASY_PW = { "password1": 1, "password123": 1, "12345678a": 1, "qwerty123": 1, "abc12345": 1, "letmein1": 1 };
  var PW_WORDS = [
    "Use 8+ characters with letters and at least one number.",
    "Weak — add length or a number.",
    "Okay — add capitals or a symbol to make it stronger.",
    "Good password.",
    "Strong password."
  ];

  function emailCheck(raw) {
    var email = String(raw || "").trim().toLowerCase();
    if (!email) return { error: "Enter your email address." };
    if (/\s/.test(email)) return { error: "Email addresses cannot contain spaces." };
    if (email.length > 254) return { error: "That email address is too long." };
    if (email.split("@").length !== 2) return { error: "Enter one email address, like name@gmail.com." };
    var at = email.lastIndexOf("@");
    var local = email.slice(0, at);
    var domain = email.slice(at + 1);
    if (!local) return { error: "Add the part before the @ in your email." };
    if (!domain) return { error: "Add the part after the @ in your email." };
    if (local.length > 64) return { error: "The part before the @ is too long." };
    if (/^\.|\.$|\.\./.test(local)) return { error: "The dots in your email are in the wrong place." };
    if (/^\.|\.$|\.\./.test(domain)) return { error: "The domain in your email is not valid." };
    if (domain.indexOf("www.") === 0) {
      return { error: 'Remove "www." — did you mean ' + local + "@" + domain.slice(4) + "?" };
    }
    var suggestion = (DOMAIN_TYPOS[domain] && local) ? local + "@" + DOMAIN_TYPOS[domain] : "";
    if (!EMAIL_RE.test(email)) {
      return { error: "That does not look like a real email address. Check for typos, like name@gmail.com.", suggestion: suggestion };
    }
    var tld = domain.split(".").pop();
    if (tld.length < 2 || !/^[a-z]+$/.test(tld)) return { error: "The ending of that email domain is not valid." };
    if (NO_MAIL[domain] || /\.example$|\.invalid$/.test(domain)) {
      return { error: "Use a real email address you can receive mail at." };
    }
    if (DISPOSABLE[domain]) return { error: "Disposable inboxes aren't accepted. Use a permanent email address." };
    return { error: "", suggestion: suggestion };
  }

  function passwordCheck(pw, email) {
    pw = pw || "";
    if (!pw) return "Choose a password.";
    if (pw.length < 8) return "Use at least 8 characters for the password.";
    if (pw.length > 128) return "That password is too long — keep it under 128 characters.";
    if (!/[A-Za-z]/.test(pw) || !/\d/.test(pw)) return "Mix at least one letter and one number into your password.";
    if (EASY_PW[pw.toLowerCase()]) return "That password is too easy to guess. Pick something less common.";
    var local = String(email || "").trim().toLowerCase().split("@")[0];
    if (local && local.length >= 4 && pw.toLowerCase() === local) return "Don't use your email name as your password.";
    return "";
  }

  function passwordScore(pw) {
    pw = pw || "";
    var s = 0;
    if (pw.length >= 8) s++;
    if (pw.length >= 12) s++;
    if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) s++;
    if (/\d/.test(pw) && /[^A-Za-z0-9]/.test(pw)) s++;
    return Math.min(4, s);
  }

  function formField(form, name) {
    return form ? $('[name="' + name + '"]', form) : null;
  }

  function clearFieldError(form, name) {
    var field = formField(form, name);
    if (field) { field.classList.remove("is-bad"); field.removeAttribute("aria-invalid"); }
    var err = form ? $('[data-err="' + name + '"]', form) : null;
    if (err) { err.hidden = true; err.textContent = ""; }
  }

  function setFieldError(form, name, message, suggestion) {
    var field = formField(form, name);
    if (field) {
      if (message) { field.classList.add("is-bad"); field.setAttribute("aria-invalid", "true"); }
      else { field.classList.remove("is-bad"); field.removeAttribute("aria-invalid"); }
    }
    var err = form ? $('[data-err="' + name + '"]', form) : null;
    if (err) { err.hidden = !message; err.textContent = message || ""; }
    var btn = form ? $("[data-suggest]", form) : null;
    if (btn) {
      if (suggestion && name === "email") {
        btn.hidden = false;
        btn.textContent = "Use " + suggestion;
        btn.setAttribute("data-suggestion", suggestion);
      } else {
        btn.hidden = true;
        btn.removeAttribute("data-suggestion");
      }
    }
  }

  function clearFormErrors(form) {
    if (!form) return;
    $$("[data-err]", form).forEach(function (el) { el.hidden = true; el.textContent = ""; });
    $$("input", form).forEach(function (el) { el.classList.remove("is-bad"); el.removeAttribute("aria-invalid"); });
    var btn = $("[data-suggest]", form);
    if (btn) { btn.hidden = true; btn.removeAttribute("data-suggestion"); }
    var msg = $("[data-msg]", form);
    if (msg) { msg.hidden = true; msg.textContent = ""; }
  }

  function paintPasswordMeter(form) {
    var pw = formField(form, "password");
    var meter = $("[data-pw-meter]", form);
    var hint = $("[data-pw-hint]", form);
    if (!pw || !meter || !hint) return;
    var val = pw.value || "";
    var score = val ? passwordScore(val) : 0;
    meter.setAttribute("data-score", String(score));
    hint.textContent = val ? PW_WORDS[score] : PW_WORDS[0];
    hint.classList.toggle("is-weak", score > 0 && score < 3);
    hint.classList.toggle("is-ok", score >= 3);
  }

  /* ------------------------------------------------------------------ */
  /* checkout                                                           */
  /* ------------------------------------------------------------------ */
  function clearCardBad() {
    $$("#checkout-form input").forEach(function (i) { i.classList.remove("is-bad"); });
    var msg = $("#checkout-msg");
    if (msg) msg.textContent = "";
  }

  function renderOrder(q) {
    var summary = $("#checkout-summary");
    if (!summary) return;
    var kind = q.kind === "plan" ? "Monthly plan" : "One-time pack";
    summary.innerHTML = '<div class="order__main"><p class="order__name">' + esc(q.name) + '</p>' +
      '<p class="order__meta">' + Number(q.credits || 0).toLocaleString() + ' credits · ' + kind +
      (q.bonusCredits ? ' · +' + Number(q.bonusCredits).toLocaleString() + ' bonus' : "") +
      '</p></div><p class="order__price">' + esc(q.priceLabel) + '</p>';
    var pay = $("#checkout-pay");
    if (pay) {
      pay.disabled = false;
      var label = $(".btn__label", pay);
      if (label) label.textContent = "Pay " + q.priceLabel;
      else pay.textContent = "Pay " + q.priceLabel;
    }
  }

  function loadQuote(item, code) {
    var summary = $("#checkout-summary");
    var msg = $("#checkout-msg");
    var pay = $("#checkout-pay");
    if (summary) summary.innerHTML = '<span class="order__spinner" aria-hidden="true"></span><p>Loading your order…</p>';
    if (pay) pay.disabled = true;
    return api("/api/checkout/quote", {
      method: "POST",
      body: { item: item, creatorCode: code || "" }
    }).then(function (q) {
      state.quote = q;
      renderOrder(q);
      if (msg) msg.textContent = "";
      var hint = $("#checkout-creator-hint");
      if (hint) {
        hint.textContent = code && q.bonusCredits
          ? "Code applied: +" + Number(q.bonusCredits).toLocaleString() + " bonus credits."
          : "Creator codes add bonus credits.";
      }
    }).catch(function (err) {
      state.quote = null;
      if (summary) summary.innerHTML = '<p class="order__err">' + esc(err.message) + '</p>';
      if (msg) msg.textContent = err.message;
      if (pay) pay.disabled = true;
    });
  }

  function openCheckout(item) {
    if (!item) item = "pack_try";
    closeAllDialogs();
    state.checkoutItem = item;
    state.quote = null;
    var form = $("#checkout-form");
    var receipt = $("#checkout-receipt");
    if (form) form.hidden = false;
    if (receipt) receipt.hidden = true;
    var creator = $("#checkout-creator");
    if (creator) creator.value = "";
    ["card-name", "card-number", "card-expiry", "card-cvc"].forEach(function (id) {
      var field = $("#" + id);
      if (field) field.value = "";
    });
    var hint = $("#checkout-creator-hint");
    if (hint) hint.textContent = "Creator codes add bonus credits.";
    clearCardBad();
    openDialog($("#checkout-dialog"));
    loadQuote(item, "");
  }

  function payFailed(message, field) {
    var msg = $("#checkout-msg");
    if (msg) msg.textContent = message;
    if (field) {
      var ids = { name: "card-name", number: "card-number", expiry: "card-expiry", cvc: "card-cvc" };
      var input = $("#" + (ids[field] || field));
      if (input) {
        input.classList.add("is-bad");
        input.focus();
      }
    }
  }

  function submitPayment(event) {
    event.preventDefault();
    clearCardBad();
    var name = $("#card-name");
    var number = $("#card-number");
    var expiry = $("#card-expiry");
    var cvc = $("#card-cvc");
    var creator = $("#checkout-creator");
    var pay = $("#checkout-pay");

    if (!name || name.value.trim().length < 2) return payFailed("Enter the name on the card.", "card-name");
    if (!number || digits(number.value).length < 13) return payFailed("That card number doesn't look right.", "card-number");
    if (!expiry || !/^\d{2}\/\d{2}$/.test(expiry.value.trim())) return payFailed("Use MM/YY for the expiry.", "card-expiry");
    if (!cvc || digits(cvc.value).length < 3) return payFailed("The security code is 3 or 4 digits.", "card-cvc");
    if (!state.quote) return payFailed("Wait for the order to load, then try again.");

    var label = pay ? $(".btn__label", pay) : null;
    if (pay) pay.disabled = true;
    if (label) label.textContent = "Processing…";

    api("/api/checkout/pay", {
      method: "POST",
      body: {
        item: state.checkoutItem,
        creatorCode: creator ? creator.value.trim() : "",
        card: {
          name: name.value.trim(),
          number: digits(number.value),
          expiry: expiry.value.trim(),
          cvc: digits(cvc.value)
        }
      }
    }).then(function (data) {
      state.me = data.user || state.me;
      state.hasPaid = true;
      renderCredits();
      var form = $("#checkout-form");
      var receipt = $("#checkout-receipt");
      if (form) form.hidden = true;
      if (receipt) receipt.hidden = false;
      var body = $("#receipt-body");
      if (body) {
        body.innerHTML =
          '<div class="receipt__row"><span>Item</span><b>' + esc(data.item) + '</b></div>' +
          '<div class="receipt__row"><span>Charged</span><b>$' + Number(data.amount || 0).toFixed(2) + '</b></div>' +
          '<div class="receipt__row"><span>Credits added</span><b>' + Number(data.credits || 0).toLocaleString() + '</b></div>' +
          (data.bonus ? '<div class="receipt__row"><span>Creator bonus</span><b>+' + Number(data.bonus).toLocaleString() + '</b></div>' : "") +
          '<div class="receipt__row"><span>Card</span><b>' + esc(data.brand || "Card") + ' ···· ' + esc(data.last4 || "") + '</b></div>' +
          '<div class="receipt__row"><span>Receipt</span><b>' + esc(data.receipt || "") + '</b></div>' +
          '<p class="receipt__fine">Keep this receipt. A copy is in Account → Billing.</p>';
      }
      if (pay) pay.disabled = false;
      if (label) label.textContent = "Pay";
      say("Payment complete. " + Number(data.credits || 0).toLocaleString() + " credits added.");
      loadMe();
    }).catch(function (err) {
      if (pay) pay.disabled = false;
      if (label) label.textContent = state.quote ? "Pay " + state.quote.priceLabel : "Pay";
      payFailed(err.message || "The payment failed.", err.data && err.data.field);
    });
  }

  /* ------------------------------------------------------------------ */
  /* get video                                                          */
  /* ------------------------------------------------------------------ */
  function resetGet() {
    var form = $("#get-form");
    var result = $("#get-result");
    if (form) form.hidden = false;
    if (result) result.hidden = true;
    var input = $("#get-code");
    if (input) {
      input.value = "";
      input.classList.remove("is-bad");
    }
    var msg = $("#get-msg");
    if (msg) msg.textContent = "";
    var video = $("#get-video");
    if (video) {
      try { video.pause(); } catch (e) { /* ignore */ }
      video.removeAttribute("src");
      video.removeAttribute("poster");
      video.load();
    }
  }

  function openGet() {
    closeAllDialogs();
    resetGet();
    openDialog($("#get-dialog"));
    setTimeout(function () {
      var input = $("#get-code");
      if (input) input.focus();
    }, 40);
  }

  function showVideo(v) {
    var form = $("#get-form");
    var result = $("#get-result");
    if (form) form.hidden = true;
    if (result) result.hidden = false;
    var title = $("#get-result-title");
    if (title) title.textContent = v.title || "Your video";
    var video = $("#get-video");
    if (video) {
      video.src = v.src;
      if (v.poster) video.poster = v.poster;
      else video.removeAttribute("poster");
      video.load();
    }
    var meta = $("#get-meta");
    if (meta) {
      meta.textContent = "1080 × 1920 · " + fmtDuration(v.duration) + " · code " + v.code +
        (v.watermark ? " · watermarked" : " · no watermark");
    }
    var download = $("#get-download");
    if (download) {
      download.href = v.src;
      download.setAttribute("download", v.code + ".mp4");
      download.setAttribute("data-dl", v.code);
    }
  }

  function submitGet(event) {
    event.preventDefault();
    var input = $("#get-code");
    var msg = $("#get-msg");
    var code = input ? input.value.trim().toUpperCase().replace(/\s+/g, "") : "";
    if (code.length < 4) {
      if (msg) msg.textContent = "That code looks too short. It is 6 characters in the plugin.";
      if (input) {
        input.classList.add("is-bad");
        input.focus();
      }
      return;
    }
    api("/api/redeem", { method: "POST", body: { code: code } }).then(function (data) {
      showVideo(data.video);
    }).catch(function (err) {
      if (msg) msg.textContent = err.message || "No video with that code.";
      if (input) input.classList.add("is-bad");
    });
  }

  /* ------------------------------------------------------------------ */
  /* contact                                                            */
  /* ------------------------------------------------------------------ */
  function openContact() {
    closeAllDialogs();
    var name = $("#contact-name");
    var email = $("#contact-email");
    if (state.me) {
      if (name && !name.value) name.value = state.me.name || "";
      if (email && !email.value) email.value = state.me.email || "";
    }
    var msg = $("#contact-msg");
    if (msg) msg.textContent = "";
    openDialog($("#contact-dialog"));
  }

  function submitContact(event) {
    event.preventDefault();
    var name = $("#contact-name");
    var email = $("#contact-email");
    var subject = $("#contact-subject");
    var body = $("#contact-body");
    var msg = $("#contact-msg");
    if (!body || body.value.trim().length < 5) {
      if (msg) msg.textContent = "Write a message first.";
      if (body) body.focus();
      return;
    }
    api("/api/contact", {
      method: "POST",
      body: {
        name: name ? name.value.trim() : "",
        email: email ? email.value.trim() : "",
        subject: subject ? subject.value : "Website message",
        body: body.value.trim()
      }
    }).then(function (data) {
      if (msg) msg.textContent = data.message || "Message sent.";
      if (body) body.value = "";
      say("Message sent. We reply by email.");
      clearTimeout(state.contactTimer);
      state.contactTimer = setTimeout(function () { closeDialog($("#contact-dialog")); }, 1500);
    }).catch(function (err) {
      if (msg) msg.textContent = err.message || "Could not send that message.";
    });
  }

  /* ------------------------------------------------------------------ */
  /* video editor                                                       */
  /* ------------------------------------------------------------------ */
  var ed = {
    code: "", project: null, selected: "", outPos: 0, playingIdx: -1,
    version: 0, dirty: false, saveTimer: 0, pollTimer: 0, raf: 0,
    exporting: false, audioEl: null, audioId: "", loading: false
  };
  var AUDIO_ACCEPT = ["mp3", "wav", "m4a", "ogg", "aac", "flac"];

  function r3(n) { return Math.round(Number(n || 0) * 1000) / 1000; }
  function edNewId(prefix) { return prefix + Date.now().toString(36) + Math.random().toString(36).slice(2, 5); }
  function edRoot() { return $("#editor-dialog"); }
  function edClips() { return (ed.project && ed.project.clips) || []; }
  function edCaps() { return (ed.project && ed.project.captions) || []; }
  function edTracks() { return (ed.project && ed.project.audio) || []; }
  function edStyle() { return (ed.project && ed.project.subtitleStyle) || { size: "md", color: "white", enabled: true }; }
  function edClipDur(c) { return Math.max(0, Number(c.end) - Number(c.start)); }
  function edTotal() { return edClips().reduce(function (s, c) { return s + edClipDur(c); }, 0); }
  function edOffsetOf(idx) {
    var s = 0, cs = edClips();
    for (var i = 0; i < idx && i < cs.length; i++) s += edClipDur(cs[i]);
    return s;
  }
  function edLocateOut(pos) {
    var cs = edClips(), cum = 0;
    for (var i = 0; i < cs.length; i++) {
      var d = edClipDur(cs[i]);
      if (pos < cum + d - 1e-6 || i === cs.length - 1) {
        return { idx: i, clip: cs[i], at: Math.max(0, Math.min(d, pos - cum)), cum: cum, dur: d };
      }
      cum += d;
    }
    return null;
  }
  function edSelClip() {
    var cs = edClips();
    for (var i = 0; i < cs.length; i++) if (cs[i].id === ed.selected) return cs[i];
    return null;
  }
  function edVideo() { return $("#editor-dialog [data-ed-video]"); }
  function edFindTrack(id) {
    return edTracks().filter(function (t) { return t.id === id; })[0] || null;
  }
  function edFindCap(id) {
    return edCaps().filter(function (c) { return c.id === id; })[0] || null;
  }

  function apiForm(path, formData) {
    return fetch(path, { method: "POST", body: formData, credentials: "same-origin", cache: "no-store" }).then(function (res) {
      return res.text().then(function (text) {
        var data;
        try { data = text ? JSON.parse(text) : {}; }
        catch (e) { data = { error: text || ("Request failed (" + res.status + ")") }; }
        if (!res.ok) {
          var err = new Error(data.error || ("Request failed (" + res.status + ")"));
          err.status = res.status;
          err.data = data;
          throw err;
        }
        return data;
      });
    });
  }

  function edSkeleton(p) {
    var burned = !!p.burnedCaptions;
    var note = burned
      ? '<p class="ed__note is-warn"><b>Built-in demo:</b> this demo was rendered before the editor existed, so its captions are already baked into the picture and it has no caption-free master. You can still trim or split clips, add and style new subtitles and upload audio — your export is a brand-new MP4 and the demo itself stays untouched.</p>'
      : '<p class="ed__note">You are editing the <b>clean master</b> (no burned-in captions). Subtitles, clip cuts and audio levels are added fresh when you export. Your original video is never changed.</p>';
    return '<div class="ed__grid">' +
      '<div class="ed__left">' +
        '<div class="ed__player" data-ed-player>' +
          '<video data-ed-video playsinline preload="metadata" src="' + esc(p.master) + '"' +
            (p.poster ? ' poster="' + esc(p.poster) + '"' : '') + '></video>' +
          '<div class="ed__cap" data-ed-cap></div>' +
          '<button class="ed__bigplay" type="button" data-ed="toggle" aria-label="Play preview"></button>' +
        '</div>' +
        '<div class="ed__transport">' +
          '<button class="btn btn--fire btn--sm" type="button" data-ed="toggle"><span class="btn__label" data-ed-playlabel>Play</span></button>' +
          '<span class="ed__time"><b data-ed-cur>0:00</b> / <span data-ed-total>0:00</span></span>' +
          '<span class="ed__src">' + (burned ? "Final cut · captions burned in" : "Clean master") + '</span>' +
        '</div>' +
        note +
      '</div>' +
      '<div class="ed__right">' +
        '<section class="ed__panel">' +
          '<div class="ed__ph"><h3>Timeline</h3><span class="ed__count" data-ed-total2></span>' +
            '<button class="ed__mini is-fire" type="button" data-ed="split" title="Cut the clip under the playhead in two">Split at playhead</button>' +
            '<button class="ed__mini is-danger" type="button" data-ed="delclip" title="Remove the selected clip from the timeline">Remove clip</button>' +
          '</div>' +
          '<div class="ed__timeline" data-ed-timeline role="slider" aria-label="Timeline" aria-valuemin="0" tabindex="0"></div>' +
          '<div data-ed-trimbox></div>' +
          '<p class="ed__hint">Click a clip to select it or click the ruler to move the playhead. <b>Split</b> cuts the clip under the playhead in two. Trim the selected clip with the sliders (in seconds of the source video), then export.</p>' +
        '</section>' +
        '<section class="ed__panel">' +
          '<div class="ed__ph"><h3>Subtitles</h3><span class="ed__count" data-ed-capcount></span>' +
            '<button class="ed__mini is-fire" type="button" data-ed="addcap">+ Add subtitle</button>' +
          '</div>' +
          '<div class="ed__style">' +
            '<label>Size <select data-ed-style="size"><option value="sm">Small</option><option value="md">Medium</option><option value="lg">Large</option></select></label>' +
            '<label>Colour <select data-ed-style="color"><option value="white">White</option><option value="yellow">Yellow</option><option value="orange">Orange</option><option value="pink">Pink</option><option value="mint">Mint</option></select></label>' +
            '<label><input type="checkbox" data-ed-style="enabled"> Show subtitles</label>' +
          '</div>' +
          '<div class="ed__caps" data-ed-caps></div>' +
          '<p class="ed__hint">Start and end times are on the edited timeline (after cuts), in seconds. Clear a line\'s text to drop it from the export.</p>' +
        '</section>' +
        '<section class="ed__panel">' +
          '<div class="ed__ph"><h3>Audio</h3><span class="ed__count" data-ed-trkcount></span></div>' +
          '<div class="ed__tracks" data-ed-tracks></div>' +
          '<div class="ed__upload">' +
            '<input type="file" accept=".mp3,.wav,.m4a,.ogg,.aac,.flac,audio/*" data-ed-file aria-label="Choose an audio file to upload">' +
            '<button class="ed__mini is-fire" type="button" data-ed="upload">Upload audio</button>' +
          '</div>' +
          '<p class="ed__hint">MP3, WAV, M4A, OGG, AAC or FLAC up to 40 MB. Uploaded tracks start at 0:00. <b>Hear</b> plays a track on its own; volume and mute are mixed in when you export.</p>' +
          '<p class="ed__msg" data-ed-audioerr></p>' +
        '</section>' +
        '<section class="ed__panel ed__export">' +
          '<div class="ed__ph"><h3>Save &amp; export</h3><span class="ed__count" data-ed-state>Saved</span></div>' +
          '<div class="ed__exportrow">' +
            '<input type="text" maxlength="90" data-ed-title aria-label="Video title" placeholder="Video title">' +
            '<button class="ed__mini" type="button" data-ed="save">Save draft</button>' +
            '<button class="ed__mini is-fire" type="button" data-ed="export"><span data-ed-exportlabel>Export MP4</span></button>' +
          '</div>' +
          '<p class="ed__summary" data-ed-summary></p>' +
          '<div data-ed-job class="ed__export"></div>' +
        '</section>' +
      '</div>' +
    '</div>';
  }

  function edPaintTimeline() {
    var tl = $("#editor-dialog [data-ed-timeline]");
    if (!tl) return;
    var cs = edClips(), total = edTotal() || 1, cum = 0, html = "";
    cs.forEach(function (c, i) {
      var d = edClipDur(c);
      var left = cum / total * 100;
      var w = d / total * 100;
      html += '<div class="ed__clip' + (c.id === ed.selected ? " is-on" : "") + '" data-clip="' + esc(c.id) + '"' +
        ' style="left:' + left.toFixed(3) + '%;width:' + Math.max(0.2, w).toFixed(3) + '%"' +
        ' title="' + esc((c.label || ("Clip " + (i + 1))) + " · " + d.toFixed(1) + "s") + '">' +
        '<b>' + esc(c.label || ("Clip " + (i + 1))) + '</b><span>' + d.toFixed(1) + 's · ' + (i + 1) + '</span></div>';
      cum += d;
    });
    html += '<div class="ed__playhead" data-ed-playhead style="left:0%"></div>';
    tl.innerHTML = html;
  }

  function edPaintTrim() {
    var box = $("#editor-dialog [data-ed-trimbox]");
    if (!box) return;
    var c = edSelClip();
    var masterDur = Number((ed.project && ed.project.duration) || 0);
    if (!c) {
      box.innerHTML = '<p class="ed__hint">Select a clip above to trim its start and end.</p>';
      return;
    }
    var minDur = 0.2;
    var maxStart = Math.max(0, c.end - minDur);
    var minEnd = Math.min(masterDur, c.start + minDur);
    box.innerHTML = '<div class="ed__trimrow" data-trimrow="' + esc(c.id) + '">' +
      '<b>' + esc(c.label || "Clip") + ' <i>' + edClipDur(c).toFixed(2) + 's long · source ' + fmtDuration(masterDur) + '</i></b>' +
      '<label>Start <input type="range" min="0" max="' + maxStart.toFixed(2) + '" step="any" value="' + Math.min(c.start, maxStart).toFixed(2) + '" data-trim="start">' +
        '<output data-trim-out="start">' + Number(c.start).toFixed(2) + 's</output></label>' +
      '<label>End <input type="range" min="' + minEnd.toFixed(2) + '" max="' + masterDur.toFixed(2) + '" step="any" value="' + Math.max(c.end, minEnd).toFixed(2) + '" data-trim="end">' +
        '<output data-trim-out="end">' + Number(c.end).toFixed(2) + 's</output></label>' +
      '</div>';
  }

  function edPaintCaps() {
    var box = $("#editor-dialog [data-ed-caps]");
    if (!box) return;
    var cs = edCaps(), st = edStyle();
    var count = $("#editor-dialog [data-ed-capcount]");
    if (count) count.textContent = cs.length + (cs.length === 1 ? " line" : " lines");
    $$("#editor-dialog [data-ed-style]").forEach(function (el) {
      var key = el.getAttribute("data-ed-style");
      if (key === "enabled") el.checked = st.enabled !== false;
      else el.value = st[key] || (key === "size" ? "md" : "white");
    });
    if (!cs.length) {
      box.innerHTML = '<p class="ed__hint">No subtitles yet. Press <b>+ Add subtitle</b> to add a line at the playhead.</p>';
      return;
    }
    box.innerHTML = cs.map(function (c, i) {
      return '<div class="ed__caprow" data-caprow="' + esc(c.id) + '">' +
        '<input type="number" min="0" step="0.1" data-cap="start" data-id="' + esc(c.id) + '" value="' + Number(c.start).toFixed(1) + '" aria-label="Subtitle ' + (i + 1) + ' start time in seconds" title="Start (seconds)">' +
        '<input type="number" min="0" step="0.1" data-cap="end" data-id="' + esc(c.id) + '" value="' + Number(c.end).toFixed(1) + '" aria-label="Subtitle ' + (i + 1) + ' end time in seconds" title="End (seconds)">' +
        '<input type="text" maxlength="180" data-cap="text" data-id="' + esc(c.id) + '" value="' + esc(c.text) + '" aria-label="Subtitle ' + (i + 1) + ' text" placeholder="Subtitle text">' +
        '<button class="ed__x" type="button" data-ed="delcap" data-id="' + esc(c.id) + '" aria-label="Remove subtitle ' + (i + 1) + '" title="Remove subtitle">×</button>' +
      '</div>';
    }).join("");
  }

  function edPaintAudio() {
    var box = $("#editor-dialog [data-ed-tracks]");
    if (!box) return;
    var ts = edTracks();
    var count = $("#editor-dialog [data-ed-trkcount]");
    if (count) count.textContent = ts.length + (ts.length === 1 ? " track" : " tracks");
    if (!ts.length) {
      box.innerHTML = '<p class="ed__hint">No audio tracks. Upload one below.</p>';
      return;
    }
    box.innerHTML = ts.map(function (t) {
      var vol = Math.round(Number(t.volume == null ? 1 : t.volume) * 100);
      var hint = t.kind === "voice" ? "Voiceover stem" : t.kind === "music" ? "Music & score stem" :
        t.kind === "mix" ? "Mixed audio stem" : t.kind === "original" ? "Original audio from the video" : "Uploaded audio";
      return '<div class="ed__track' + (t.muted ? " is-muted" : "") + '" data-track="' + esc(t.id) + '">' +
        '<div class="ed__tinfo"><b>' + esc(t.name || "Audio") + '</b><span>' + hint +
          (t.custom && t.duration ? " · " + fmtDuration(t.duration) : "") + '</span></div>' +
        '<div class="ed__tctl">' +
          (t.src ? '<button class="ed__mini" type="button" data-ed="audition" data-id="' + esc(t.id) + '">Hear</button>' : "") +
          '<label class="ed__mute"><input type="checkbox" data-audio="muted" data-id="' + esc(t.id) + '"' + (t.muted ? " checked" : "") + '> Mute</label>' +
          '<input type="range" min="0" max="200" step="5" value="' + vol + '" data-audio="volume" data-id="' + esc(t.id) + '" aria-label="' + esc((t.name || "Audio") + " volume") + '">' +
          '<output data-audio-out="' + esc(t.id) + '">' + vol + '%</output>' +
          (t.custom ? '<button class="ed__x" type="button" data-ed="delaudio" data-id="' + esc(t.id) + '" aria-label="Remove ' + esc(t.name || "audio track") + '" title="Remove audio track">×</button>' : "") +
        '</div></div>';
    }).join("");
  }

  function edPaintSummary() {
    var box = $("#editor-dialog [data-ed-summary]");
    if (!box || !ed.project) return;
    var cs = edClips(), ts = edTracks(), st = edStyle();
    var total = edTotal();
    var notes = edCaps().filter(function (c) { return String(c.text || "").trim() && st.enabled !== false; }).length;
    var audible = ts.filter(function (t) { return !t.muted && Number(t.volume) > 0; }).length;
    box.innerHTML = 'Timeline <b>' + fmtDuration(total) + '</b> from ' + cs.length + ' clip' + (cs.length === 1 ? "" : "s") +
      ' · <b>' + notes + '</b> subtitle line' + (notes === 1 ? "" : "s") +
      ' · <b>' + audible + '</b> of ' + ts.length + ' audio track' + (ts.length === 1 ? "" : "s") + ' audible' +
      (ed.dirty ? ' · <b>unsaved changes</b>' : "");
  }

  function edPaintPlayhead() {
    var total = edTotal();
    var pos = Math.max(0, Math.min(total, ed.outPos));
    var pct = total > 0 ? (pos / total * 100) : 0;
    var ph = $("#editor-dialog [data-ed-playhead]");
    if (ph) ph.style.left = pct.toFixed(3) + "%";
    var cur = $("#editor-dialog [data-ed-cur]");
    if (cur) cur.textContent = fmtDuration(pos);
    var tl = $("#editor-dialog [data-ed-timeline]");
    if (tl) tl.setAttribute("aria-valuenow", pos.toFixed(1));
  }

  function edPaintCaption() {
    var capEl = $("#editor-dialog [data-ed-cap]");
    if (!capEl || !ed.project) return;
    var st = edStyle(), pos = ed.outPos, live = null;
    edCaps().forEach(function (c) {
      if (pos >= Number(c.start) - 0.001 && pos < Number(c.end) - 0.001) live = c;
    });
    capEl.setAttribute("data-size", st.size || "md");
    capEl.setAttribute("data-color", st.color || "white");
    capEl.textContent = (st.enabled !== false && live) ? String(live.text || "").toUpperCase() : "";
    $$("#editor-dialog [data-caprow]").forEach(function (row) {
      row.classList.toggle("is-live", !!live && row.getAttribute("data-caprow") === live.id);
    });
  }

  function edPaintState() {
    var el = $("#editor-dialog [data-ed-state]");
    if (el) el.textContent = ed.dirty ? "Unsaved changes" : "Saved";
  }

  function edPaintTotals() {
    if (!ed.project) return;
    var total = edTotal();
    var c2 = $("#editor-dialog [data-ed-total2]");
    if (c2) c2.textContent = fmtDuration(total) + " cut";
    var tEl = $("#editor-dialog [data-ed-total]");
    if (tEl) tEl.textContent = fmtDuration(total);
    var sub = $("#ed-sub");
    if (sub) {
      sub.textContent = "Code " + ed.project.code + " · " + fmtDuration(total) + " cut" +
        (ed.project.fps ? " · " + ed.project.fps + " fps" : "") + " · exports as a new MP4, never overwriting the original";
    }
  }

  function edPanels() {
    if (!ed.project) return;
    edPaintTotals();
    edPaintTimeline();
    edPaintTrim();
    edPaintCaps();
    edPaintAudio();
    edPaintSummary();
    edPaintState();
    edPaintPlayhead();
    edPaintCaption();
  }

  function edMarkDirty() {
    ed.version++;
    ed.dirty = true;
    edPaintState();
    edPaintSummary();
    clearTimeout(ed.saveTimer);
    ed.saveTimer = setTimeout(function () { edSaveNow(false); }, 1400);
  }

  function edUpdateTransport() {
    var root = edRoot();
    if (!root) return;
    var v = edVideo();
    var playing = !!(v && !v.paused && !v.ended);
    var player = $("[data-ed-player]", root);
    if (player) player.classList.toggle("is-playing", playing);
    $$("[data-ed-playlabel]", root).forEach(function (el) { el.textContent = playing ? "Pause" : "Play"; });
  }

  function edTick() {
    ed.raf = 0;
    var v = edVideo();
    if (!v || !ed.project) return;
    var cs = edClips();
    if (!v.paused && !v.ended && cs.length) {
      var idx = ed.playingIdx;
      if (idx < 0 || idx >= cs.length) idx = 0;
      var c = cs[idx];
      if (v.currentTime >= c.end - 0.04) {
        var base = edOffsetOf(idx) + edClipDur(c);
        if (idx + 1 < cs.length) {
          ed.playingIdx = idx + 1;
          try { v.currentTime = cs[idx + 1].start + 0.001; } catch (e) { /* ignore */ }
          ed.outPos = base;
        } else {
          ed.outPos = edTotal();
          ed.playingIdx = -1;
          v.pause();
        }
      } else {
        if (v.currentTime < c.start - 0.05) {
          try { v.currentTime = c.start; } catch (e) { /* ignore */ }
        }
        var local = Math.max(0, Math.min(edClipDur(c), v.currentTime - c.start));
        ed.outPos = Math.min(edTotal(), edOffsetOf(idx) + local);
      }
      edPaintPlayhead();
      edPaintCaption();
    }
    if (v && !v.paused && !v.ended) ed.raf = requestAnimationFrame(edTick);
    else edUpdateTransport();
  }

  function edToggle() {
    var v = edVideo();
    if (!v || !ed.project) return;
    if (!v.paused) { v.pause(); return; }
    var total = edTotal();
    if (total <= 0) return;
    if (ed.outPos >= total - 0.05) ed.outPos = 0;
    var loc = edLocateOut(ed.outPos);
    if (!loc) { ed.outPos = 0; loc = edLocateOut(0); }
    if (!loc) return;
    ed.playingIdx = loc.idx;
    var at = Math.max(loc.clip.start, Math.min(loc.clip.end - 0.02, loc.clip.start + loc.at));
    edStopAudition();
    var start = function () {
      try { v.currentTime = at; } catch (e) { /* ignore */ }
      var p = v.play();
      if (p && p.catch) p.catch(function () { say("Tap Play again to start the preview."); });
    };
    if (v.readyState >= 1) start();
    else {
      v.addEventListener("loadedmetadata", start, { once: true });
      try { v.load(); } catch (e) { /* ignore */ }
    }
  }

  function edSeekOut(pos) {
    var total = edTotal();
    if (!total) return;
    ed.outPos = Math.max(0, Math.min(total - 0.005, pos));
    var loc = edLocateOut(ed.outPos);
    var v = edVideo();
    if (v && loc) {
      ed.playingIdx = loc.idx;
      var src = Math.max(loc.clip.start, Math.min(loc.clip.end - 0.02, loc.clip.start + loc.at));
      try { v.currentTime = src; } catch (e) { /* ignore */ }
    }
    edPaintPlayhead();
    edPaintCaption();
  }

  function edMountVideo() {
    var v = edVideo();
    if (!v) return;
    v.addEventListener("play", function () {
      if (!ed.raf) ed.raf = requestAnimationFrame(edTick);
      edUpdateTransport();
    });
    v.addEventListener("pause", function () {
      if (ed.raf) { try { cancelAnimationFrame(ed.raf); } catch (e) { /* ignore */ } ed.raf = 0; }
      edUpdateTransport();
    });
    v.addEventListener("ended", function () { edUpdateTransport(); });
    v.addEventListener("click", function () { edToggle(); });
  }

  function edPayload() {
    var p = ed.project;
    return {
      title: p.title || "Untitled",
      clips: edClips().map(function (c) {
        return { id: c.id, start: r3(c.start), end: r3(c.end), label: c.label || "Clip", kind: c.kind || "shot" };
      }),
      audio: edTracks().map(function (t) {
        var out = { id: t.id, kind: t.kind, name: t.name, volume: Number(t.volume), muted: !!t.muted };
        if (t.kind === "custom") { out.file = t.file; out.duration = t.duration; out.start = t.start; out.custom = true; }
        return out;
      }),
      captions: edCaps().map(function (c) { return { id: c.id, start: r3(c.start), end: r3(c.end), text: c.text }; }),
      subtitleStyle: { size: edStyle().size || "md", color: edStyle().color || "white", enabled: edStyle().enabled !== false }
    };
  }

  function edSaveNow(manual) {
    if (!ed.project || !ed.code) return Promise.resolve(false);
    clearTimeout(ed.saveTimer);
    ed.saveTimer = 0;
    var vAt = ed.version;
    var code = ed.code;
    var stateEl = $("#editor-dialog [data-ed-state]");
    if (stateEl && ed.dirty) stateEl.textContent = "Saving…";
    return api("/api/videos/" + encodeURIComponent(code) + "/edit", {
      method: "PATCH",
      body: { project: edPayload() }
    }).then(function (data) {
      if (ed.code !== code || !ed.project) return true;
      if (data.project) {
        ed.project.master = data.project.master;
        ed.project.src = data.project.src;
        ed.project.poster = data.project.poster;
        ed.project.hasClean = data.project.hasClean;
        ed.project.hasStems = data.project.hasStems;
        ed.project.burnedCaptions = data.project.burnedCaptions;
        ed.project.edited = data.project.edited;
      }
      if (ed.version === vAt) {
        ed.dirty = false;
        edPaintState();
        edPaintSummary();
        if (manual) say("Draft saved. Press Export MP4 when you are ready.");
      } else {
        ed.saveTimer = setTimeout(function () { edSaveNow(false); }, 800);
      }
      return true;
    }).catch(function (err) {
      if (ed.code !== code) return false;
      if (stateEl) stateEl.textContent = "Not saved";
      if (manual) say(err.message || "Could not save the draft.");
      return false;
    });
  }

  function edAdoptAudio(dataProject) {
    if (!dataProject || !ed.project) return;
    ed.project.audio = dataProject.audio || [];
    ed.project.hasClean = dataProject.hasClean;
    ed.project.hasStems = dataProject.hasStems;
    ed.project.master = dataProject.master;
    ed.project.burnedCaptions = dataProject.burnedCaptions;
  }

  function edAddCaption() {
    if (!ed.project) return;
    var total = edTotal() || Number(ed.project.duration) || 1;
    var start = Math.max(0, Math.min(total - 0.3, ed.outPos));
    var end = Math.min(total, start + Math.min(2.2, Math.max(0.8, total - start)));
    if (end - start < 0.3) start = Math.max(0, end - 0.8);
    var cap = { id: edNewId("k"), start: r3(start), end: r3(end), text: "New subtitle" };
    edCaps().push(cap);
    edCaps().sort(function (a, b) { return a.start - b.start; });
    edPaintCaps();
    edPaintCaption();
    edMarkDirty();
    var input = $('#editor-dialog [data-caprow="' + cap.id + '"] [data-cap="text"]');
    if (input) { input.focus(); input.select(); }
  }

  function edDeleteCaption(id) {
    if (!ed.project) return;
    ed.project.captions = edCaps().filter(function (c) { return c.id !== id; });
    edPaintCaps();
    edPaintCaption();
    edMarkDirty();
  }

  function edSplit() {
    if (!ed.project) return;
    var cs = edClips();
    var loc = edLocateOut(ed.outPos);
    if (!loc) return;
    var c = loc.clip;
    var base = String(c.label || "Clip").replace(/ · [AB]$/, "");
    var cut = Number(c.start) + loc.at;
    if (cut - Number(c.start) < 0.15 || Number(c.end) - cut < 0.15) {
      say("Move the playhead inside a clip (a moment away from its edges) before splitting.");
      return;
    }
    var v = edVideo();
    if (v && !v.paused) v.pause();
    var oldEnd = Number(c.end);
    c.end = r3(cut);
    c.label = base + " · A";
    var second = { id: edNewId("c"), start: r3(cut), end: r3(oldEnd), label: base + " · B", kind: c.kind || "shot" };
    cs.splice(loc.idx + 1, 0, second);
    ed.selected = second.id;
    ed.outPos = edOffsetOf(loc.idx) + edClipDur(c);
    edPaintTimeline();
    edPaintTrim();
    edPaintSummary();
    edPaintPlayhead();
    edPaintCaption();
    edMarkDirty();
    say("Clip split in two at the playhead. Trim or remove either half.");
  }

  function edDeleteClip() {
    if (!ed.project) return;
    var cs = edClips();
    if (cs.length <= 1) { say("Keep at least one clip on the timeline."); return; }
    var idx = -1;
    for (var i = 0; i < cs.length; i++) if (cs[i].id === ed.selected) idx = i;
    if (idx < 0) { var loc = edLocateOut(ed.outPos); if (loc) idx = loc.idx; }
    if (idx < 0) return;
    var v = edVideo();
    if (v && !v.paused) v.pause();
    cs.splice(idx, 1);
    var total = edTotal();
    var pick = Math.min(idx, cs.length - 1);
    ed.selected = cs[pick].id;
    ed.project.captions = edCaps().map(function (c) {
      var s = Math.min(Number(c.start), Math.max(0, total - 0.2));
      var e = Math.min(Number(c.end), total);
      if (e - s < 0.12) e = Math.min(total, s + 0.4);
      c.start = r3(s);
      c.end = r3(e);
      return c;
    });
    ed.outPos = Math.min(Math.max(0, total - 0.005), edOffsetOf(pick));
    edPaintTimeline();
    edPaintTrim();
    edPaintTotals();
    edPaintCaps();
    edPaintSummary();
    edSeekOut(ed.outPos);
    edMarkDirty();
    say("Clip removed from the timeline.");
  }

  function edStopAudition() {
    var prevId = ed.audioId;
    if (ed.audioEl) {
      try { ed.audioEl.pause(); } catch (e) { /* ignore */ }
      ed.audioEl = null;
    }
    ed.audioId = "";
    if (prevId) {
      var b = $('#editor-dialog [data-ed="audition"][data-id="' + prevId + '"]');
      if (b) b.textContent = "Hear";
    }
  }

  function edAudition(id) {
    var t = edFindTrack(id);
    if (!t || !t.src) return;
    var same = ed.audioId === id;
    edStopAudition();
    if (same) return;
    var v = edVideo();
    if (v && !v.paused) v.pause();
    var a = new Audio(t.src);
    a.volume = Math.max(0.05, Math.min(1, Number(t.volume == null ? 1 : t.volume)));
    a.addEventListener("ended", function () { if (ed.audioEl === a) edStopAudition(); });
    ed.audioEl = a;
    ed.audioId = id;
    var b = $('#editor-dialog [data-ed="audition"][data-id="' + id + '"]');
    if (b) b.textContent = "Stop";
    var p = a.play();
    if (p && p.catch) p.catch(function () { edStopAudition(); say("Could not play that track here."); });
  }

  function edDeleteAudio(id) {
    var t = edFindTrack(id);
    if (!t || !t.custom) return;
    if (ed.audioId === id) edStopAudition();
    var errEl = $("#editor-dialog [data-ed-audioerr]");
    if (errEl) errEl.textContent = "";
    var code = ed.code;
    edSaveNow(false).then(function () {
      return api("/api/videos/" + encodeURIComponent(code) + "/editor/audio/" + encodeURIComponent(id), { method: "DELETE" });
    }).then(function (data) {
      if (ed.code !== code) return;
      edAdoptAudio(data.project);
      edPaintAudio();
      edPaintSummary();
      say("Audio track removed.");
    }).catch(function (err) {
      if (errEl) errEl.textContent = err.message || "Could not remove that track.";
    });
  }

  function edUpload() {
    var fileEl = $("#editor-dialog [data-ed-file]");
    var errEl = $("#editor-dialog [data-ed-audioerr]");
    if (errEl) errEl.textContent = "";
    var file = fileEl && fileEl.files && fileEl.files[0];
    if (!file) { if (errEl) errEl.textContent = "Choose an audio file first."; return; }
    var ext = (file.name.split(".").pop() || "").toLowerCase();
    if (AUDIO_ACCEPT.indexOf(ext) < 0) {
      if (errEl) errEl.textContent = "Use an MP3, WAV, M4A, OGG, AAC or FLAC file.";
      return;
    }
    if (file.size > 40 * 1024 * 1024) {
      if (errEl) errEl.textContent = "That audio file is over 40 MB. Pick a smaller file.";
      return;
    }
    var btn = $('#editor-dialog [data-ed="upload"]');
    if (btn) { btn.disabled = true; btn.textContent = "Uploading…"; }
    var code = ed.code;
    var fd = new FormData();
    fd.append("file", file);
    edSaveNow(false).then(function () {
      return apiForm("/api/videos/" + encodeURIComponent(code) + "/editor/audio", fd);
    }).then(function (data) {
      if (ed.code !== code) return;
      edAdoptAudio(data.project);
      if (fileEl) fileEl.value = "";
      edPaintAudio();
      edPaintSummary();
      say("Audio added to the timeline.");
    }).catch(function (err) {
      if (errEl) errEl.textContent = err.message || "Could not add that audio.";
    }).then(function () {
      if (ed.code !== code) return;
      var b = $('#editor-dialog [data-ed="upload"]');
      if (b) { b.disabled = false; b.textContent = "Upload audio"; }
    });
  }

  function edExport() {
    if (!ed.project || !ed.code || ed.exporting) return;
    var jobBox = $("#editor-dialog [data-ed-job]");
    var btn = $('#editor-dialog [data-ed="export"]');
    var label = $("#editor-dialog [data-ed-exportlabel]");
    ed.exporting = true;
    if (btn) btn.disabled = true;
    if (label) label.textContent = "Exporting…";
    if (jobBox) jobBox.innerHTML = "";
    clearTimeout(ed.saveTimer);
    ed.saveTimer = 0;
    var code = ed.code;
    api("/api/videos/" + encodeURIComponent(code) + "/export", {
      method: "POST",
      body: { project: edPayload(), fast: false }
    }).then(function (data) {
      if (ed.code !== code) return;
      ed.dirty = false;
      ed.version++;
      edPaintState();
      edPaintSummary();
      var job = data.job;
      if (!job || !job.id) throw new Error("The export did not start.");
      paintProgress(jobBox, job);
      edPollJob(job.id, code);
    }).catch(function (err) {
      if (ed.code !== code) return;
      ed.exporting = false;
      if (label) label.textContent = "Export MP4";
      if (btn) btn.disabled = false;
      if (jobBox) {
        jobBox.innerHTML = '<div class="ed__result is-bad"><p class="ed__result__t">Could not export</p>' +
          '<p class="ed__result__s">' + esc(err.message || "The export failed.") + '</p></div>';
      }
    });
  }

  function edPollJob(jid, code) {
    clearTimeout(ed.pollTimer);
    api("/api/jobs/" + encodeURIComponent(jid)).then(function (data) {
      if (ed.code !== code) return;
      var job = data.job;
      var jobBox = $("#editor-dialog [data-ed-job]");
      if (!job) throw new Error("That export disappeared.");
      if (job.status === "done") {
        ed.exporting = false;
        edFinishExport(jobBox, job);
        loadMe();
        return;
      }
      if (job.status === "error") {
        ed.exporting = false;
        var btn = $('#editor-dialog [data-ed="export"]');
        var label = $("#editor-dialog [data-ed-exportlabel]");
        if (btn) btn.disabled = false;
        if (label) label.textContent = "Export MP4";
        if (jobBox) {
          jobBox.innerHTML = '<div class="ed__result is-bad"><p class="ed__result__t">That export failed</p>' +
            '<p class="ed__result__s">' + esc(job.error || "The renderer stopped.") +
            ' Your draft is saved — press Export MP4 to try again.</p></div>';
        }
        return;
      }
      paintProgress(jobBox, job);
      ed.pollTimer = setTimeout(function () { edPollJob(jid, code); }, 900);
    }).catch(function (err) {
      if (ed.code !== code) return;
      ed.exporting = false;
      var btn = $('#editor-dialog [data-ed="export"]');
      var label = $("#editor-dialog [data-ed-exportlabel]");
      if (btn) btn.disabled = false;
      if (label) label.textContent = "Export MP4";
      var jobBox = $("#editor-dialog [data-ed-job]");
      if (jobBox) {
        jobBox.innerHTML = '<div class="ed__result is-bad"><p class="ed__result__t">Lost contact with the exporter</p>' +
          '<p class="ed__result__s">' + esc(err.message || "") +
          '. Refresh your account in a moment to find the finished video.</p></div>';
      }
    });
  }

  function edFinishExport(jobBox, job) {
    var btn = $('#editor-dialog [data-ed="export"]');
    var label = $("#editor-dialog [data-ed-exportlabel]");
    if (btn) btn.disabled = false;
    if (label) label.textContent = "Export MP4";
    var v = job.video;
    if (!v) {
      if (jobBox) {
        jobBox.innerHTML = '<div class="ed__result is-bad"><p class="ed__result__t">Export finished</p>' +
          '<p class="ed__result__s">The file is not listed yet — open your account in a moment to find it.</p></div>';
      }
      return;
    }
    if (jobBox) {
      jobBox.innerHTML = '<div class="ed__result">' +
        '<p class="ed__result__t">Your edited video is ready.</p>' +
        '<video src="' + esc(v.src) + '"' + (v.poster ? ' poster="' + esc(v.poster) + '"' : "") + ' controls playsinline preload="metadata"></video>' +
        '<p class="ed__result__s">1080 × 1920 · ' + fmtDuration(v.duration) + ' · code <b>' + esc(v.code) + '</b>' +
          (v.watermark ? " · watermarked" : " · no watermark") + '</p>' +
        '<div class="ed__result__btns">' +
          '<a class="btn btn--fire btn--sm" href="' + esc(v.src) + '" download="' + esc(v.code) + '.mp4" data-dl="' + esc(v.code) + '"><span class="btn__label">Download MP4</span></a>' +
          '<button class="btn btn--quiet btn--sm" type="button" data-ed="editexport" data-code="' + esc(v.code) + '"><span class="btn__label">Edit this cut</span></button>' +
          '<button class="btn btn--quiet btn--sm" type="button" data-ed="open" data-code="' + esc(v.code) + '"><span class="btn__label">Share page</span></button>' +
        '</div></div>';
    }
    say("Export ready: " + v.code + ".");
  }

  function closeEditorState() {
    clearTimeout(ed.saveTimer);
    ed.saveTimer = 0;
    clearTimeout(ed.pollTimer);
    ed.pollTimer = 0;
    ed.exporting = false;
    if (ed.raf) {
      try { cancelAnimationFrame(ed.raf); } catch (e) { /* ignore */ }
      ed.raf = 0;
    }
    var v = edVideo();
    if (v) { try { v.pause(); } catch (e) { /* ignore */ } }
    edStopAudition();
    ed.project = null;
    ed.loading = false;
  }

  function openEditor(code) {
    var dialog = $("#editor-dialog");
    if (!dialog || !code) return;
    closeAllDialogs();
    closeEditorState();
    ed = {
      code: String(code).toUpperCase(), project: null, selected: "", outPos: 0, playingIdx: -1,
      version: 0, dirty: false, saveTimer: 0, pollTimer: 0, raf: 0,
      exporting: false, audioEl: null, audioId: "", loading: true
    };
    var wantCode = ed.code;
    var titleEl = $("#editor-title");
    var sub = $("#ed-sub");
    var status = $("#ed-status");
    var body = $("#ed-body");
    if (titleEl) titleEl.textContent = "Video editor";
    if (sub) sub.textContent = "Loading project " + wantCode + "…";
    if (status) { status.textContent = "Loading"; status.className = "pill"; }
    if (body) body.innerHTML = '<p class="acct__loading">Loading the editor…</p>';
    openDialog(dialog);
    api("/api/videos/" + encodeURIComponent(wantCode) + "/edit").then(function (data) {
      if (!ed.code || ed.code !== wantCode || !dialog.open) return;
      var p = data.project;
      if (!p || !p.clips) throw new Error("That video has no editable project.");
      p.captions = p.captions || [];
      p.audio = p.audio || [];
      p.clips = p.clips || [];
      ed.project = p;
      ed.loading = false;
      ed.selected = p.clips.length ? p.clips[0].id : "";
      ed.outPos = 0;
      var tEl = $("#editor-title");
      if (tEl) tEl.textContent = p.title || "Video editor";
      if (sub) {
        sub.textContent = "Code " + p.code + " · " + fmtDuration(edTotal()) + " cut" +
          (p.fps ? " · " + p.fps + " fps" : "") + " · exports as a new MP4, never overwriting the original";
      }
      if (status) {
        status.textContent = p.burnedCaptions ? "Legacy master" : "Clean master";
        status.className = "pill is-on";
      }
      if (body) body.innerHTML = edSkeleton(p);
      var titleInput = $("#editor-dialog [data-ed-title]");
      if (titleInput) titleInput.value = p.title || "";
      edMountVideo();
      edPanels();
      edUpdateTransport();
    }).catch(function (err) {
      if (!ed.code || ed.code !== wantCode) return;
      ed.loading = false;
      if (status) { status.textContent = "Could not open"; status.className = "pill"; }
      if (sub) sub.textContent = "Code " + wantCode;
      if (body) {
        body.innerHTML = '<div class="ed__result is-bad"><p class="ed__result__t">Could not open that video in the editor</p>' +
          '<p class="ed__result__s">' + esc(err.message || "Try again in a moment.") + '</p>' +
          '<div class="ed__result__btns">' +
            '<button class="btn btn--quiet btn--sm" type="button" data-ed="retry"><span class="btn__label">Try again</span></button>' +
            '<button class="btn btn--quiet btn--sm" type="button" data-close-dialog><span class="btn__label">Close</span></button>' +
          '</div></div>';
      }
    });
  }

  function onEditorClick(event) {
    var root = edRoot();
    if (!root) return;
    var tl = event.target.closest("[data-ed-timeline]");
    if (tl) {
      var rect = tl.getBoundingClientRect();
      var frac = rect.width > 0 ? Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width)) : 0;
      var total = edTotal();
      var clipEl = event.target.closest("[data-clip]");
      if (clipEl) {
        var id = clipEl.getAttribute("data-clip");
        if (ed.selected !== id) {
          ed.selected = id;
          edPaintTimeline();
          edPaintTrim();
        }
      }
      edSeekOut(frac * total);
      return;
    }
    var btn = event.target.closest("[data-ed]");
    if (!btn) return;
    var act = btn.getAttribute("data-ed");
    if (act === "toggle") { event.preventDefault(); edToggle(); return; }
    if (act === "split") { event.preventDefault(); edSplit(); return; }
    if (act === "delclip") { event.preventDefault(); edDeleteClip(); return; }
    if (act === "addcap") { event.preventDefault(); edAddCaption(); return; }
    if (act === "delcap") { event.preventDefault(); edDeleteCaption(btn.getAttribute("data-id")); return; }
    if (act === "audition") { event.preventDefault(); edAudition(btn.getAttribute("data-id")); return; }
    if (act === "delaudio") { event.preventDefault(); edDeleteAudio(btn.getAttribute("data-id")); return; }
    if (act === "upload") { event.preventDefault(); edUpload(); return; }
    if (act === "save") { event.preventDefault(); edSaveNow(true); return; }
    if (act === "export") { event.preventDefault(); edExport(); return; }
    if (act === "editexport") {
      event.preventDefault();
      var nextCode = btn.getAttribute("data-code");
      if (nextCode) openEditor(nextCode);
      return;
    }
    if (act === "open") {
      event.preventDefault();
      var openCode = btn.getAttribute("data-code");
      if (openCode) window.open("/v/" + encodeURIComponent(openCode), "_blank", "noopener");
      return;
    }
    if (act === "retry") { event.preventDefault(); openEditor(ed.code); return; }
  }

  function onEditorInput(event) {
    if (!ed.project) return;
    var t = event.target;
    var capField = t.getAttribute("data-cap");
    if (capField) {
      var cap = edFindCap(t.getAttribute("data-id"));
      if (!cap) return;
      if (capField === "text") {
        cap.text = t.value;
        if (cap.id) {
          var row = t.closest("[data-caprow]");
          if (row) { /* keep focus */ }
        }
        edPaintCaption();
        edMarkDirty();
      } else {
        var val = parseFloat(t.value);
        if (!isFinite(val)) return;
        var total = edTotal() || 1;
        val = Math.max(0, Math.min(total, val));
        cap[capField] = r3(val);
        edPaintCaption();
        edMarkDirty();
      }
      return;
    }
    var audioField = t.getAttribute("data-audio");
    if (audioField === "volume") {
      var tr = edFindTrack(t.getAttribute("data-id"));
      if (!tr) return;
      var vol = Math.max(0, Math.min(200, Number(t.value) || 0));
      tr.volume = Math.round(vol) / 100;
      var out = $('#editor-dialog [data-audio-out="' + tr.id + '"]');
      if (out) out.textContent = Math.round(vol) + "%";
      edPaintSummary();
      edMarkDirty();
      return;
    }
    var trimField = t.getAttribute("data-trim");
    if (trimField) {
      var c = edSelClip();
      if (!c) return;
      var masterDur = Number(ed.project.duration || 0) || 1e9;
      var v = Math.round((parseFloat(t.value) || 0) / 0.05) * 0.05;
      if (!isFinite(v)) return;
      if (trimField === "start") {
        c.start = r3(Math.max(0, Math.min(Number(c.end) - 0.2, v)));
      } else {
        c.end = r3(Math.min(masterDur, Math.max(Number(c.start) + 0.2, v)));
      }
      var row2 = t.closest(".ed__trimrow");
      if (row2) {
        var sIn = $('[data-trim="start"]', row2);
        var eIn = $('[data-trim="end"]', row2);
        if (sIn) { sIn.max = Math.max(0, c.end - 0.2).toFixed(2); sIn.value = Number(c.start).toFixed(2); }
        if (eIn) { eIn.min = Math.min(masterDur, c.start + 0.2).toFixed(2); eIn.value = Math.max(Number(c.end), Number(eIn.min)).toFixed(2); }
        var sOut = $('[data-trim-out="start"]', row2);
        var eOut = $('[data-trim-out="end"]', row2);
        if (sOut) sOut.textContent = Number(c.start).toFixed(2) + "s";
        if (eOut) eOut.textContent = Number(c.end).toFixed(2) + "s";
        var b = $("b", row2);
        if (b) {
          var old = $("i", b);
          var label = String(c.label || "Clip");
          b.firstChild.nodeValue = label + " ";
          if (old) old.textContent = edClipDur(c).toFixed(2) + "s long · source " + fmtDuration(masterDur === 1e9 ? 0 : masterDur);
        }
      }
      if (ed.outPos > edTotal() - 0.01) ed.outPos = Math.max(0, edTotal() - 0.01);
      edPaintTimeline();
      edPaintTotals();
      edPaintPlayhead();
      edPaintCaption();
      edPaintSummary();
      edMarkDirty();
      return;
    }
    if (t.hasAttribute("data-ed-title")) {
      ed.project.title = t.value.slice(0, 90);
      var titleEl = $("#editor-title");
      if (titleEl) titleEl.textContent = ed.project.title.trim() || "Video editor";
      edMarkDirty();
    }
  }

  function onEditorChange(event) {
    if (!ed.project) return;
    var t = event.target;
    var capField = t.getAttribute("data-cap");
    if (capField) {
      var cap = edFindCap(t.getAttribute("data-id"));
      if (!cap) return;
      if (capField === "text") return;
      var total = edTotal() || 1;
      var s = Math.max(0, Math.min(total, Number(cap.start) || 0));
      var e = Math.max(0, Math.min(total, Number(cap.end) || 0));
      if (e - s < 0.12) {
        if (capField === "end") e = Math.min(total, s + 0.4);
        else s = Math.max(0, e - 0.4);
      }
      cap.start = r3(s);
      cap.end = r3(e);
      ed.project.captions = edCaps().sort(function (a, b) { return a.start - b.start; });
      edPaintCaps();
      edPaintCaption();
      edMarkDirty();
      return;
    }
    if (t.hasAttribute("data-ed-style")) {
      var key = t.getAttribute("data-ed-style");
      var st = ed.project.subtitleStyle = ed.project.subtitleStyle || {};
      if (key === "enabled") st.enabled = !!t.checked;
      else st[key] = t.value;
      edPaintCaption();
      edMarkDirty();
      return;
    }
    if (t.getAttribute("data-audio") === "muted") {
      var tr = edFindTrack(t.getAttribute("data-id"));
      if (!tr) return;
      tr.muted = !!t.checked;
      if (tr.muted && ed.audioId === tr.id) edStopAudition();
      var row = t.closest(".ed__track");
      if (row) row.classList.toggle("is-muted", tr.muted);
      edPaintSummary();
      edMarkDirty();
      return;
    }
    if (t.getAttribute("data-trim")) {
      edMarkDirty();
    }
  }

  function onEditorKey(event) {
    if (!ed.project) return;
    var tag = (event.target.tagName || "").toUpperCase();
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA" || event.target.isContentEditable) return;
    if (event.key === " " || event.code === "Space") {
      if (tag === "BUTTON") return;
      event.preventDefault();
      edToggle();
      return;
    }
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      edSeekOut(ed.outPos + (event.key === "ArrowRight" ? 1 : -1) * (event.shiftKey ? 1 : 0.25));
    }
  }

  var editorDialog = $("#editor-dialog");
  if (editorDialog) {
    editorDialog.addEventListener("click", onEditorClick);
    editorDialog.addEventListener("input", onEditorInput);
    editorDialog.addEventListener("change", onEditorChange);
    editorDialog.addEventListener("keydown", onEditorKey);
    editorDialog.addEventListener("close", function () {
      if (ed.project && ed.code && ed.dirty) {
        // flush a pending draft so closing right after an edit does not lose it
        api("/api/videos/" + encodeURIComponent(ed.code) + "/edit", {
          method: "PATCH",
          body: { project: edPayload() }
        }).catch(function () { /* draft stays as last autosave */ });
      }
      closeEditorState();
      ed.code = "";
    });
  }

  /* ------------------------------------------------------------------ */
  /* delegated actions                                                  */
  /* ------------------------------------------------------------------ */
  document.addEventListener("click", function (event) {
    var openInstall = event.target.closest("[data-open-install]");
    if (openInstall) {
      event.preventDefault();
      closeAllDialogs();
      openDialog($("#install-dialog"));
      return;
    }
    var openAccountLink = event.target.closest("[data-open-account]");
    if (openAccountLink) {
      event.preventDefault();
      openAccount();
      return;
    }
    var openEditorBtn = event.target.closest("[data-open-editor]");
    if (openEditorBtn) {
      event.preventDefault();
      var edCode = openEditorBtn.getAttribute("data-open-editor") || "";
      if (!edCode) {
        var dlBtn = $("#get-download");
        edCode = (dlBtn && dlBtn.getAttribute("data-dl")) || "";
      }
      if (edCode) openEditor(edCode);
      return;
    }
    var openGetLink = event.target.closest("[data-open-get]");
    if (openGetLink) {
      event.preventDefault();
      openGet();
      return;
    }
    var openContactLink = event.target.closest("[data-open-contact]");
    if (openContactLink) {
      event.preventDefault();
      openContact();
      return;
    }
    var openCosts = event.target.closest("[data-open-costs]");
    if (openCosts) {
      event.preventDefault();
      closeAllDialogs();
      openDialog($("#costs-dialog"));
      return;
    }
    var close = event.target.closest("[data-close-dialog]");
    if (close) {
      event.preventDefault();
      closeDialog(close.closest("dialog"));
      return;
    }
    var buy = event.target.closest("[data-buy]");
    if (buy) {
      event.preventDefault();
      openCheckout(buy.getAttribute("data-buy"));
      return;
    }

    var voiceBtn = event.target.closest("[data-voice], [data-pick-voice]");
    if (voiceBtn) {
      event.preventDefault();
      var id = voiceBtn.getAttribute("data-voice") || voiceBtn.getAttribute("data-pick-voice");
      selectVoice(id, true);
      return;
    }

    var actionBtn = event.target.closest("[data-act]");
    if (!actionBtn) return;
    var action = actionBtn.getAttribute("data-act");
    var card = actionBtn.closest(".rs-card");

    if (action === "film" && card) {
      event.preventDefault();
      filmCard(card);
      return;
    }
    if (action === "edit" && card) {
      event.preventDefault();
      toggleEdit(card);
      return;
    }
    if (action === "discard" && card) {
      event.preventDefault();
      var wrap = card.closest(".rs-msg");
      if (wrap) wrap.remove();
      if (msgs) {
        msgs.insertAdjacentHTML("beforeend", aiBlock("Discarded. Send another idea whenever you're ready."));
        scrollMsgs();
      }
      return;
    }
    if (action === "buy") {
      event.preventDefault();
      openCheckout(actionBtn.getAttribute("data-item") || "pack_try");
      return;
    }
    if (action === "copy") {
      event.preventDefault();
      copyText(actionBtn.getAttribute("data-copy") || "", "Copied.");
      return;
    }
    if (action === "open-video") {
      event.preventDefault();
      var code = actionBtn.getAttribute("data-code") || "";
      if (code) window.open("/v/" + encodeURIComponent(code), "_blank", "noopener");
      return;
    }
    if (action === "open-account") {
      event.preventDefault();
      openAccount();
      return;
    }
    if (action === "retry-me") {
      event.preventDefault();
      state.meError = "";
      renderAccount();
      loadMe();
      return;
    }
    if (action === "retry-voices") {
      event.preventDefault();
      var voicesList = $("#voices-list");
      if (voicesList) {
        voicesList.innerHTML = '<li class="voice voice--ghost"><span class="voice__play"></span>' +
          '<span class="voice__name">Loading voices…</span>' +
          '<span class="voice__meta">Real neural samples</span></li>';
      }
      loadVoices();
      return;
    }
    if (action === "signout") {
      event.preventDefault();
      api("/api/auth/logout", { method: "POST" }).then(function () {
        state.pluginCode = "";
        return loadMe();
      }).then(function () {
        renderAccount();
        say("Signed out. You are on a guest account now.");
      }).catch(function (err) { say(err.message); });
      return;
    }
    if (action === "cancel-plan") {
      event.preventDefault();
      if (!window.confirm("Cancel your monthly plan? You keep the credits already in your account.")) return;
      api("/api/account/cancel-plan", { method: "POST" }).then(function (data) {
        state.me = data.user || state.me;
        renderCredits();
        renderAccount();
        say("Plan cancelled. Your credits stay in the account.");
        loadMe();
      }).catch(function (err) { say(err.message); });
      return;
    }
    if (action === "plugin-code") {
      event.preventDefault();
      api("/api/plugin/code", { method: "POST" }).then(function (data) {
        state.pluginCode = data.code;
        renderAccount();
        say("Link code ready. It expires in 15 minutes.");
      }).catch(function (err) { say(err.message); });
      return;
    }
    if (action === "unlink") {
      event.preventDefault();
      api("/api/plugin/unlink", { method: "POST" }).then(function () {
        state.linked = false;
        state.pluginCode = "";
        renderAccount();
        say("Studio unlinked.");
      }).catch(function (err) { say(err.message); });
      return;
    }
  });

  document.addEventListener("click", function (event) {
    var dl = event.target.closest("[data-dl]");
    if (!dl) return;
    var code = dl.getAttribute("data-dl");
    if (!code) return;
    try {
      fetch("/api/videos/" + encodeURIComponent(code) + "/download", {
        method: "POST",
        credentials: "same-origin",
        keepalive: true
      }).catch(function () { /* download still works */ });
    } catch (e) { /* ignore */ }
  });

  /* forms */
  var demoVoice = $("#demo-voice");
  if (demoVoice) {
    demoVoice.addEventListener("click", function () {
      stopSample();
      renderVoicePicker();
      openDialog($("#voice-dialog"));
    });
  }

  $$("#demo [data-mode]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      state.mode = btn.getAttribute("data-mode");
      $$("#demo [data-mode]").forEach(function (b) {
        b.setAttribute("aria-pressed", String(b === btn));
      });
      if (input) input.placeholder = state.mode === "script" ? "Paste your script here" : "Describe your video idea";
      if (input) input.focus();
    });
  });

  $$(".styles [data-genre]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      state.genre = btn.getAttribute("data-genre");
      state.fast = btn.hasAttribute("data-fast");
      $$(".styles li").forEach(function (li) { li.classList.remove("is-on"); });
      var li = btn.closest("li");
      if (li) li.classList.add("is-on");
      say(state.fast
        ? "Quick test selected: lower quality, faster render."
        : genreLabel(state.genre) + " style selected.");
    });
  });

  if (send && input) {
    send.addEventListener("click", function () { sendPrompt(input.value); });
    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendPrompt(input.value);
      }
    });
    input.addEventListener("input", autosize);
    autosize();
  }

  if (msgs) {
    msgs.addEventListener("click", function (e) {
      var chip = e.target.closest("[data-prompt]");
      if (chip) sendPrompt(chip.getAttribute("data-prompt"));
    });
  }

  var castForm = $("#cast-form");
  if (castForm) {
    castForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var field = $("#cast-name");
      var names = (field ? field.value : "").split(/[,;]+|\band\b/i)
        .map(function (name) { return name.trim().replace(/^@/, ""); })
        .filter(Boolean)
        .slice(0, 3);
      if (!names.length) {
        say("Type one to three names, separated by commas.");
        if (field) field.focus();
        return;
      }
      var bad = names.filter(function (name) {
        return !/^[A-Za-z0-9_][A-Za-z0-9 _.-]{1,19}$/.test(name);
      })[0];
      if (bad) {
        say("\u201c" + bad + "\u201d is too long or has characters we cannot use. Keep names under 20 letters.");
        if (field) field.focus();
        return;
      }
      state.castName = names.join(", ");
      try { localStorage.setItem("subanimations.castName", state.castName); } catch (err) { /* ignore */ }
      names.forEach(addCastCard);
      updateCastNote();
      if (field) field.value = "";
      say("Cast saved: " + names.join(", ") + ". They star in your next story.");
    });
  }

  var checkoutForm = $("#checkout-form");
  if (checkoutForm) checkoutForm.addEventListener("submit", submitPayment);

  var apply = $("#checkout-apply");
  if (apply) {
    apply.addEventListener("click", function () {
      var code = $("#checkout-creator");
      loadQuote(state.checkoutItem, code ? code.value.trim() : "");
    });
  }

  var creator = $("#checkout-creator");
  if (creator) {
    creator.addEventListener("input", function () { creator.value = creator.value.toUpperCase(); });
    creator.addEventListener("keydown", function (e) {
      if (e.key === "Enter") {
        e.preventDefault();
        loadQuote(state.checkoutItem, creator.value.trim());
      }
    });
  }

  var cardNumber = $("#card-number");
  if (cardNumber) {
    cardNumber.addEventListener("input", function () {
      var raw = digits(cardNumber.value).slice(0, 19);
      cardNumber.value = raw.replace(/(\d{4})(?=\d)/g, "$1 ");
    });
  }
  var cardExpiry = $("#card-expiry");
  if (cardExpiry) {
    cardExpiry.addEventListener("input", function () {
      var raw = digits(cardExpiry.value).slice(0, 4);
      cardExpiry.value = raw.length > 2 ? raw.slice(0, 2) + "/" + raw.slice(2) : raw;
    });
  }
  var cardCvc = $("#card-cvc");
  if (cardCvc) {
    cardCvc.addEventListener("input", function () {
      cardCvc.value = digits(cardCvc.value).slice(0, 4);
    });
  }

  var getForm = $("#get-form");
  if (getForm) getForm.addEventListener("submit", submitGet);
  var getCode = $("#get-code");
  if (getCode) {
    getCode.addEventListener("input", function () {
      getCode.value = getCode.value.toUpperCase().replace(/\s+/g, "");
    });
  }
  var getCopy = $("#get-copy");
  if (getCopy) {
    getCopy.addEventListener("click", function () {
      var code = ($("#get-download") && $("#get-download").getAttribute("data-dl")) || "";
      copyText(code ? location.origin + "/v/" + code : location.href, "Link copied.");
    });
  }

  var contactForm = $("#contact-form");
  if (contactForm) contactForm.addEventListener("submit", submitContact);

  var accountBody = $("#account-body");
  if (accountBody) {
    accountBody.addEventListener("input", function (event) {
      var form = event.target.closest("form[data-form]");
      if (!form) return;
      var name = event.target.getAttribute("name");
      if (!name) return;
      clearFieldError(form, name);
      if (form.getAttribute("data-form") === "signup" && name === "password") paintPasswordMeter(form);
    });

    accountBody.addEventListener("click", function (event) {
      var btn = event.target.closest("[data-suggest]");
      if (!btn) return;
      event.preventDefault();
      var form = btn.closest("form[data-form]");
      var email = formField(form, "email");
      var fixed = btn.getAttribute("data-suggestion") || "";
      if (!form || !email || !fixed) return;
      email.value = fixed;
      setFieldError(form, "email", "");
      email.focus();
      say("Email fixed to " + fixed + ". Press the button again to continue.");
    });

    accountBody.addEventListener("submit", function (event) {
      var form = event.target.closest("form[data-form]");
      if (!form) return;
      event.preventDefault();
      var kind = form.getAttribute("data-form");
      var data = {};
      new FormData(form).forEach(function (value, key) { data[key] = value; });
      clearFormErrors(form);
      var email = String(data.email || "").trim();
      var password = String(data.password || "");
      var bad = false;

      if (kind === "signup") {
        var e = emailCheck(email);
        if (e.error) {
          setFieldError(form, "email", e.error, e.suggestion);
          bad = true;
        } else if (e.suggestion && e.suggestion !== email.toLowerCase()) {
          setFieldError(form, "email", "Did you mean " + e.suggestion + "? That domain looks misspelled.", e.suggestion);
          bad = true;
        }
        if (!bad) {
          var pw = passwordCheck(password, email);
          if (pw) { setFieldError(form, "password", pw); bad = true; }
        }
        if (bad) {
          var firstBad = $("input.is-bad", form);
          if (firstBad) firstBad.focus();
          return;
        }
      } else {
        if (!email) { setFieldError(form, "email", "Enter your email address."); bad = true; }
        else if (email.split("@").length !== 2 || email.split("@")[1].indexOf(".") < 0) {
          setFieldError(form, "email", "That email address doesn't look right. Check for typos, like name@gmail.com.", "");
          bad = true;
        }
        if (!password) { setFieldError(form, "password", "Enter your password."); bad = true; }
        if (bad) {
          var firstBadLogin = $("input.is-bad", form);
          if (firstBadLogin) firstBadLogin.focus();
          return;
        }
      }

      var submitBtn = $('button[type="submit"]', form);
      if (submitBtn) submitBtn.disabled = true;
      var msg = $("[data-msg]", form);
      var path = kind === "signup" ? "/api/auth/signup" : "/api/auth/login";
      api(path, { method: "POST", body: data }).then(function () {
        return loadMe();
      }).then(function () {
        state.pluginCode = "";
        renderAccount();
        say(kind === "signup" ? "Account created. Your videos and link codes are saved to it." : "Signed in.");
      }).catch(function (err) {
        if (submitBtn) submitBtn.disabled = false;
        var ed = err.data || {};
        if (ed.field) {
          setFieldError(form, ed.field, err.message || "Check that field.", ed.suggestion || "");
          var f = formField(form, ed.field);
          if (f) f.focus();
        } else if (msg) {
          msg.hidden = false;
          msg.textContent = err.message || "Could not sign in.";
        }
      });
    });
  }

  /* dialog backdrop + close reset */
  $$("dialog").forEach(function (dialog) {
    dialog.addEventListener("click", function (e) {
      if (e.target === dialog) closeDialog(dialog);
    });
    dialog.addEventListener("close", function () {
      if (dialog.id === "get-dialog") resetGet();
      if (dialog.id === "voice-dialog") stopSample();
    });
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") stopSample();
  });

  /* ------------------------------------------------------------------ */
  /* boot                                                               */
  /* ------------------------------------------------------------------ */
  fillWall();
  updateCastNote();
  castNames().forEach(addCastCard);
  renderCredits();
  updateVoiceLabel();

  var params = new URLSearchParams(location.search);
  var promptParam = params.get("prompt");
  if (promptParam && input) input.value = promptParam;

  Promise.allSettled([loadMe(), loadVoices()]).then(function () {
    updateVoiceLabel();
    if (params.get("code")) {
      openGet();
      var codeField = $("#get-code");
      if (codeField) codeField.value = params.get("code").toUpperCase();
    } else if (location.hash === "#account") {
      openAccount();
    } else if (location.hash === "#get") {
      openGet();
    } else if (location.hash === "#contact") {
      openContact();
    }
  });
})();
