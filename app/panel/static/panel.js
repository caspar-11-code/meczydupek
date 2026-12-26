// Panel administratora: motyw, menu na telefonie, powiadomienia, potwierdzenia, niezapisane zmiany, walidacja pól,
// logowanie (pokaż hasło, Caps Lock), wgrywanie plików, odświeżanie po wykonaniu prośby przez bota, filtr podglądu.
// Bez bibliotek i bez skryptów w HTML (CSP: script-src 'self'). Teksty bierzemy z atrybutów data-* w HTML.
(function () {
  "use strict";
  var root = document.documentElement;
  var body = document.body;

  // --- motyw jasny / ciemny ----------------------------------------------------------------
  function effectiveTheme() {
    var chosen = root.getAttribute("data-theme");
    if (chosen) { return chosen; }
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  function syncThemeButtons() {
    var dark = effectiveTheme() === "dark";
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.setAttribute("aria-pressed", dark ? "true" : "false");
      var label = btn.getAttribute(dark ? "data-label-light" : "data-label-dark");
      if (label) { btn.setAttribute("aria-label", label); btn.setAttribute("title", label); }
    });
  }
  document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var next = effectiveTheme() === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { window.localStorage.setItem("mdk-theme", next); } catch (e) { /* tylko na tę stronę */ }
      syncThemeButtons();
    });
  });
  syncThemeButtons();

  // --- menu boczne na telefonie ---------------------------------------------------------------
  var navToggle = document.querySelector("[data-nav-toggle]");
  function setNav(open) {
    body.classList.toggle("nav-open", open);
    if (navToggle) { navToggle.setAttribute("aria-expanded", open ? "true" : "false"); }
  }
  if (navToggle) {
    navToggle.addEventListener("click", function () { setNav(!body.classList.contains("nav-open")); });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && body.classList.contains("nav-open")) { setNav(false); navToggle.focus(); }
    });
    document.addEventListener("click", function (e) {
      if (!body.classList.contains("nav-open")) { return; }
      var side = document.getElementById("side");
      if (side && !side.contains(e.target) && !navToggle.contains(e.target)) { setNav(false); }
    });
  }

  // --- powiadomienie po zapisie (znika samo) ----------------------------------------------------
  document.querySelectorAll("[data-toast]").forEach(function (toast) {
    function hide() { toast.classList.add("hide"); window.setTimeout(function () { toast.hidden = true; }, 320); }
    var close = toast.querySelector("[data-toast-close]");
    if (close) { close.addEventListener("click", hide); }
    var timer = window.setTimeout(hide, 7000);
    toast.addEventListener("mouseenter", function () { window.clearTimeout(timer); });
    toast.addEventListener("focusin", function () { window.clearTimeout(timer); });
  });

  // --- okno potwierdzenia (zamiast window.confirm) ------------------------------------------
  var dialog = null;
  function confirmBox(text, danger, done) {
    if (typeof HTMLDialogElement === "undefined") { done(window.confirm(text)); return; }
    if (!dialog) {
      dialog = document.createElement("dialog");
      dialog.className = "confirm";
      dialog.setAttribute("aria-labelledby", "confirm-text");
      var icon = document.querySelector("[data-confirm-icon]");
      dialog.innerHTML = '<div class="body"></div><div class="buttons"><button type="button" value="cancel"></button>' +
        '<button type="button" value="ok" class="primary"></button></div>';
      if (icon) { dialog.querySelector(".body").appendChild(icon.cloneNode(true)).hidden = false; }
      var p = document.createElement("p");
      p.id = "confirm-text";
      dialog.querySelector(".body").appendChild(p);
      dialog.querySelector('[value="cancel"]').textContent = body.getAttribute("data-cancel") || "Anuluj";
      dialog.querySelector('[value="ok"]').textContent = body.getAttribute("data-confirm-ok") || "OK";
      document.body.appendChild(dialog);
    }
    dialog.querySelector("#confirm-text").textContent = text;
    var ok = dialog.querySelector('[value="ok"]');
    ok.className = danger ? "danger" : "primary";
    var cancel = dialog.querySelector('[value="cancel"]');
    function finish(answer) {
      ok.removeEventListener("click", yes);
      cancel.removeEventListener("click", no);
      dialog.removeEventListener("cancel", no);
      dialog.close();
      done(answer);
    }
    function yes() { finish(true); }
    function no(e) { if (e) { e.preventDefault(); } finish(false); }
    ok.addEventListener("click", yes);
    cancel.addEventListener("click", no);
    dialog.addEventListener("cancel", no);
    dialog.showModal();
    cancel.focus();
  }
  document.addEventListener("submit", function (event) { // na dokumencie: także formularze dołożone po wczytaniu strony
    var form = event.target;
    if (!form.hasAttribute("data-confirm")) { return; }
    if (form.getAttribute("data-confirmed") === "1") { form.removeAttribute("data-confirmed"); return; }
    event.preventDefault();
    var submitter = event.submitter || null;
    confirmBox(form.getAttribute("data-confirm"), form.hasAttribute("data-danger"), function (yes) {
      if (!yes) { return; }
      form.setAttribute("data-confirmed", "1");
      var agreed = form.querySelector("input[name=confirmed]"); // serwer też sprawdza, czy było potwierdzenie
      if (agreed) { agreed.value = "1"; }
      if (form.requestSubmit) { form.requestSubmit(submitter); } else { form.submit(); }
    });
  }, true);

  // --- niezapisane zmiany ------------------------------------------------------------------------
  var dirtyForms = [];
  document.querySelectorAll("form[data-dirty]").forEach(function (form) {
    var note = form.querySelector(".dirty-note");
    var state = { form: form, dirty: false };
    dirtyForms.push(state);
    function mark() {
      if (state.dirty) { return; }
      state.dirty = true;
      if (note) { note.hidden = false; }
    }
    form.addEventListener("input", mark);
    form.addEventListener("change", mark);
    form.addEventListener("submit", function () { state.dirty = false; });
  });
  window.addEventListener("beforeunload", function (event) {
    if (dirtyForms.some(function (s) { return s.dirty; })) { event.preventDefault(); event.returnValue = ""; }
  });

  // --- walidacja pól na bieżąco -------------------------------------------------------------------
  function fieldError(el) {
    var id = el.id ? el.id + "-err" : null;
    var box = id ? document.getElementById(id) : null;
    if (!box) {
      box = document.createElement("span");
      box.className = "field-error";
      box.setAttribute("aria-live", "polite");
      if (id) { box.id = id; }
      var host = el.closest(".inputs, .field, .pw") || el;
      host.parentNode.insertBefore(box, host.nextSibling);
      if (id) {
        var described = (el.getAttribute("aria-describedby") || "").split(" ").filter(Boolean);
        if (described.indexOf(id) < 0) { described.push(id); el.setAttribute("aria-describedby", described.join(" ")); }
      }
    }
    return box;
  }
  function check(el) {
    if (!el.willValidate) { return; }
    var valid = el.validity.valid; // nie checkValidity(): ona wywołuje zdarzenie „invalid” (pętla)
    if (valid) {
      el.removeAttribute("aria-invalid");
      var old = el.id ? document.getElementById(el.id + "-err") : null;
      if (old) { old.textContent = ""; old.hidden = true; }
    } else {
      el.setAttribute("aria-invalid", "true");
      var box = fieldError(el);
      box.textContent = el.getAttribute("data-error") || el.validationMessage;
      box.hidden = false;
    }
  }
  document.querySelectorAll("form input:not([type=hidden]):not([type=checkbox]), form select, form textarea").forEach(function (el) {
    if (el.closest("[data-no-validate]")) { return; }
    // błąd dopiero po wpisaniu czegoś albo po próbie wysłania – samo przejście przez puste pole nic nie pokazuje
    el.addEventListener("change", function () { el.setAttribute("data-touched", "1"); check(el); });
    // pole plików wysyła tylko część wybranych; co jest nie tak, mówi lista pod nim, a błąd przy wyjściu z pola przesuwałby stronę
    if (el.type !== "file") { el.addEventListener("blur", function () { if (el.getAttribute("data-touched")) { check(el); } }); }
    el.addEventListener("input", function () { if (el.getAttribute("data-touched")) { check(el); } });
    el.addEventListener("invalid", function () { el.setAttribute("data-touched", "1"); check(el); });
  });

  // --- logowanie: pokaż hasło, Caps Lock --------------------------------------------------------------
  document.querySelectorAll("[data-pw-toggle]").forEach(function (btn) {
    var input = document.getElementById(btn.getAttribute("aria-controls"));
    if (!input) { return; }
    btn.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.setAttribute("aria-pressed", show ? "true" : "false");
      var label = btn.getAttribute(show ? "data-hide" : "data-show");
      if (label) { btn.setAttribute("aria-label", label); btn.setAttribute("title", label); }
      input.focus();
    });
  });
  document.querySelectorAll("[data-caps]").forEach(function (input) {
    var warning = document.getElementById(input.getAttribute("data-caps"));
    if (!warning) { return; }
    function update(e) {
      if (e && typeof e.getModifierState === "function") { warning.hidden = !e.getModifierState("CapsLock"); }
    }
    input.addEventListener("keydown", update);
    input.addEventListener("keyup", update);
    input.addEventListener("blur", function () { warning.hidden = true; });
  });

  // --- baza wiedzy: wybrane pliki z oceną przed wysłaniem; to samo sprawdza potem serwer ---------------------
  var upload = document.querySelector("form[data-upload]");
  if (upload) {
    var field = upload.querySelector("input[type=file]");
    var picked = upload.querySelector("[data-picked]");
    var again = upload.querySelector("input[name=replace]");
    var send = upload.querySelector("button[type=submit]");
    var busy = upload.querySelector("[data-busy]");
    var chosen = [];
    var say = function (key) { return upload.getAttribute("data-say-" + key); };
    var limit = function (key) { return Number(upload.getAttribute("data-" + key)); };
    var plainName = function (name) { return name.normalize("NFC").toLowerCase(); };
    var fileSize = function (bytes) {
      if (bytes < 1024) { return bytes + " B"; }
      if (bytes < 1048576) { return Math.round(bytes / 1024) + " KB"; }
      var text = (bytes / 1048576).toFixed(1) + " MB";
      return root.lang === "pl" ? text.replace(".", ",") : text;
    };
    var judge = function (file) { // powód, dla którego plik nie zostanie wysłany, albo „replace”, albo nic
      var type = (/\.[^.]*$/.exec(file.name.toLowerCase()) || [""])[0];
      if (upload.getAttribute("data-types").split(" ").indexOf(type) < 0) { return "type"; }
      if (!file.size) { return "empty"; }
      if (file.size > limit("max")) { return "big"; }
      var same = Array.prototype.some.call(document.querySelectorAll("[data-doc]"), function (row) {
        return plainName(row.getAttribute("data-doc")) === plainName(file.name);
      });
      return same ? (again.checked ? "replace" : "exists") : "";
    };
    var drawPicked = function () {
      var ready = [], bytes = 0, lines = [];
      picked.textContent = "";
      chosen.forEach(function (file) {
        var verdict = judge(file);
        var line = document.createElement("li");
        line.appendChild(document.createElement("strong")).textContent = file.name;
        line.appendChild(document.createElement("span")).textContent = fileSize(file.size);
        line.lastChild.className = "dim";
        if (verdict) {
          line.appendChild(document.createElement("span")).textContent = say(verdict);
          line.lastChild.className = "small " + (verdict === "replace" ? "warn-text" : "error-text");
        }
        picked.appendChild(line);
        if (verdict && verdict !== "replace") { return; }
        ready.push(file);
        bytes += file.size;
        lines.push("• " + file.name + (verdict ? " (" + say(verdict) + ")" : ""));
      });
      var many = ready.length > limit("count") || bytes > limit("total");
      if (many) {
        picked.appendChild(document.createElement("li")).textContent = say("many");
        picked.lastChild.className = "error-text";
      }
      picked.hidden = !chosen.length;
      send.disabled = many || (chosen.length > 0 && !ready.length);
      upload.setAttribute("data-confirm", [say("confirm")].concat(lines).join("\n"));
      var kept = new DataTransfer(); // przeglądarka wyśle tylko to, co serwer może przyjąć
      ready.forEach(function (file) { kept.items.add(file); });
      field.files = kept.files;
    };
    field.addEventListener("change", function () { chosen = Array.prototype.slice.call(field.files); drawPicked(); });
    again.addEventListener("change", drawPicked);
    upload.addEventListener("reset", function () { chosen = []; window.setTimeout(drawPicked, 0); });
    upload.addEventListener("submit", function (event) {
      if (event.defaultPrevented) { return; } // najpierw okno potwierdzenia
      busy.hidden = false;
      send.disabled = true;
    });
    window.addEventListener("pageshow", function () { busy.hidden = true; send.disabled = false; });
    ["dragenter", "dragleave", "drop"].forEach(function (name) {
      field.addEventListener(name, function () { field.parentNode.classList.toggle("over", name === "dragenter"); });
    });
    ["dragover", "drop"].forEach(function (name) { // plik upuszczony obok ramki nie otwiera się zamiast panelu
      document.addEventListener(name, function (event) { if (event.target !== field) { event.preventDefault(); } });
    });
  }

  // --- prośba w toku: co 2 s pytamy o stan, po zakończeniu przeładowujemy stronę z wynikiem ----------
  // Przeładowanie skasowałoby wybrane pliki, trwające wgrywanie, otwarte pytanie i niezapisane zmiany, więc wtedy czeka.
  function occupied() {
    return !!(dialog && dialog.open) || !!document.querySelector("[data-picked]:not([hidden]), [data-busy]:not([hidden])") ||
      dirtyForms.some(function (s) { return s.dirty; });
  }
  function showResult(el) {
    if (!occupied()) { window.location.reload(); return; }
    if (el.className !== "muted") {
      el.className = "muted";
      el.textContent = el.getAttribute("data-done");
      el.parentNode.querySelector(".chip").hidden = true; // „czeka” obok „Gotowe” już nie pasuje
    }
    window.setTimeout(function () { showResult(el); }, 1000);
  }
  document.querySelectorAll("[data-poll]").forEach(function (el) {
    var id = el.getAttribute("data-poll");
    var tries = 0;
    function poll() {
      tries += 1;
      fetch("/prosba/" + encodeURIComponent(id), { credentials: "same-origin", cache: "no-store" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (data) {
          if (data && data.done) { showResult(el); }
          else if (tries < 900) { window.setTimeout(poll, 2000); }
        })
        .catch(function () { if (tries < 900) { window.setTimeout(poll, 5000); } });
    }
    window.setTimeout(poll, 1500);
  });

  // --- podgląd: filtr odbiorcy -------------------------------------------------------------------
  var filter = document.querySelector("[data-filter]");
  if (filter) {
    filter.addEventListener("change", function () {
      var wanted = filter.value;
      document.querySelectorAll(".entry[data-to]").forEach(function (entry) {
        entry.hidden = wanted !== "" && entry.getAttribute("data-to") !== wanted;
      });
      document.querySelectorAll(".day-group").forEach(function (group) {
        group.hidden = !group.querySelector(".entry:not([hidden])");
      });
    });
  }

  // --- filtry zadań: zmiana listy od razu (bez JS – przycisk „Pokaż”) -------------------------------
  document.querySelectorAll("form[data-autosubmit]").forEach(function (form) {
    form.querySelectorAll("select").forEach(function (select) {
      select.addEventListener("change", function () { form.submit(); });
    });
  });

  // --- wygląd: wybraną ikonę widać od razu w całym panelu, zapisuje ją dopiero „Zapisz” -------------
  var look = document.querySelector("form[data-look]");
  function showIcon(name) {
    root.setAttribute("data-icon", name);
    var fav = document.querySelector("link[rel=icon]");
    if (fav) { fav.href = fav.href.replace(/ikona-[a-z]+\.svg/, "ikona-" + name + ".svg"); }
    var file = document.querySelector("[data-look-file]");
    if (file) { file.href = file.href.replace(/awatar-[a-z]+\.png/, "awatar-" + name + ".png"); }
  }
  if (look) {
    look.addEventListener("change", function (e) { if (e.target.name === "icon") { showIcon(e.target.value); } });
    var kept = look.querySelector("input[name=icon]:checked"); // przeglądarka pamięta wybór po odświeżeniu
    if (kept && !kept.defaultChecked) { showIcon(kept.value); }
  }

  // --- skrócony wynik prośby: cała treść w okienku po najechaniu myszą -------------------------------
  // Otwarte jest najwyżej jedno. Kliknięcie, dotknięcie albo Enter zostawia je otwarte (najechanie na inny wiersz go wtedy nie
  // zamienia); zamyka drugie kliknięcie, kliknięcie obok, Esc i przewinięcie strony.
  var peek = null; // otwarte <details class="peek">
  var pinned = false;
  var peekTimer = 0;
  function placePeek() { // pod wierszem, a gdy tam za ciasno, nad nim – nigdy pod górnym paskiem
    var box = peek.querySelector(".peek-box");
    var at = peek.querySelector("summary").getBoundingClientRect();
    var head = document.querySelector(".top");
    var below = window.innerHeight - at.bottom - 18;
    var above = at.top - (head ? head.getBoundingClientRect().bottom : 0) - 12;
    box.style.maxHeight = "";
    var up = box.offsetHeight > below && above > below;
    box.style.maxHeight = Math.max(90, Math.min(up ? above : below, window.innerHeight * 0.7)) + "px";
    box.style.left = Math.max(12, Math.min(at.left, window.innerWidth - box.offsetWidth - 12)) + "px";
    box.style.top = (up ? at.top - 6 - box.offsetHeight : at.bottom + 6) + "px";
  }
  function hidePeek() {
    window.clearTimeout(peekTimer);
    if (peek) { peek.open = false; }
    peek = null;
    pinned = false;
  }
  function showPeek(el, pin) {
    if (peek !== el) { hidePeek(); }
    window.clearTimeout(peekTimer);
    peek = el;
    pinned = pin;
    el.open = true;
    placePeek();
  }
  document.querySelectorAll("details.peek").forEach(function (el) {
    el.addEventListener("pointerenter", function (e) {
      if (e.pointerType !== "mouse" || pinned) { return; }
      window.clearTimeout(peekTimer);
      if (peek !== el) { peekTimer = window.setTimeout(function () { showPeek(el, false); }, 120); }
    });
    el.addEventListener("pointerleave", function (e) {
      if (e.pointerType !== "mouse" || pinned) { return; }
      window.clearTimeout(peekTimer);
      peekTimer = window.setTimeout(hidePeek, 220); // chwila na przejście myszą do okienka
    });
    el.querySelector("summary").addEventListener("click", function (e) {
      e.preventDefault();
      if (peek === el && pinned) { hidePeek(); } else { showPeek(el, true); }
    });
    el.addEventListener("toggle", function () { if (el.open && peek !== el) { showPeek(el, true); } }); // szukanie na stronie
    el.addEventListener("focusout", function (e) { if (peek === el && e.relatedTarget && !el.contains(e.relatedTarget)) { hidePeek(); } });
  });
  document.addEventListener("click", function (e) { if (peek && !peek.contains(e.target)) { hidePeek(); } });
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape" || !peek) { return; }
    if (peek.querySelector(".peek-box").contains(document.activeElement)) { peek.querySelector("summary").focus(); }
    hidePeek();
  });
  window.addEventListener("scroll", function (e) { if (peek && !peek.contains(e.target)) { hidePeek(); } }, true);
  window.addEventListener("resize", hidePeek);

  // --- przełącznik „włączone” chowa pola, których nie używa ----------------------------------------
  document.querySelectorAll("[data-toggle]").forEach(function (box) {
    var target = document.getElementById(box.getAttribute("data-toggle"));
    if (!target) { return; }
    function sync() { target.hidden = !box.checked; }
    box.addEventListener("change", sync);
    sync();
  });
})();
