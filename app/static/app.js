// SPDX-License-Identifier: AGPL-3.0-only
"use strict";
const $ = (selector) => document.querySelector(selector);
const duration = (value) => `${Math.floor(value / 60)}:${String(Math.floor(value % 60)).padStart(2, "0")}`;
const date = (value) => new Intl.DateTimeFormat("de-CH", {day:"2-digit",month:"short",year:"numeric"}).format(new Date(value));
const element = (tag, className, text) => {const node = document.createElement(tag); node.className = className; if (text !== undefined) node.textContent = text; return node;};
const loginRequired = response => {
  if (response.status === 401 && response.headers.get("X-Login-Required") === "1") {
    window.location.assign("/auth/login"); return true;
  }
  return false;
};

if ($("#dashboard")) {
  // Keep links to the former inline YouTube form working after the move.
  function followYouTubeBookmark() {
    if (window.location.hash === "#youtube-url") window.location.replace(($("#youtube-tab")?.href || "/youtube") + "#youtube-url");
  }
  followYouTubeBookmark();
  window.addEventListener("hashchange", followYouTubeBookmark);
  let currentPage = 1;
  let pages = 1;
  let timer;
  let controller;
  const pageSize = $("#page-size");
  const pageNumber = $("#page-number");
  async function loadJobs() {
    clearTimeout(timer);
    if (controller) controller.abort();
    const current = new AbortController(); controller = current;
    try {
      const params = new URLSearchParams({page: currentPage, page_size: pageSize.value, q: $("#search").value});
      const response = await fetch(`/api/jobs?${params}`, {signal:current.signal});
      if (loginRequired(response)) return;
      if (!response.ok) throw new Error("Die Aufnahmen können gerade nicht geladen werden.");
      const data = await response.json();
      if (current.signal.aborted) return;
      $("#list-error").hidden = true;
      $("#worker-label").textContent = data.worker.label;
      $("#worker-dot").className = `dot ${data.worker.state}`;
      $("#total-count").textContent = Object.values(data.counts).reduce((sum, value) => sum + value, 0);
      const active = (data.counts.running || 0) + (data.counts.queued || 0) + (data.counts.importing || 0) + (data.counts.cancelling || 0);
      $("#summary").textContent = `${data.counts.completed || 0} fertig${active ? ` · ${active} in Verarbeitung` : ""}${data.counts.failed ? ` · ${data.counts.failed} fehlgeschlagen` : ""}${data.counts.cancelled ? ` · ${data.counts.cancelled} abgebrochen` : ""}`;
      const list = $("#jobs-list"); list.replaceChildren();
      data.jobs.forEach(job => {
        const row = element("a", "job-row"); row.href = job.url;
        const icon = element("span", "file-icon", "≋"); icon.setAttribute("aria-hidden", "true");
        const info = element("div", "job-info");
        info.append(element("span", "job-name", job.filename), element("div", "job-meta", `${date(job.created_at)} · ${job.duration_seconds ? duration(job.duration_seconds) + " Min." : "Dauer nach Import"} · ${job.language} · ${job.source_label}`));
        let statusLabel = job.status === "running" && Number.isInteger(job.progress?.percent) ? `${job.status_label} · ${job.progress.percent} %` : job.status_label;
        if (["recording", "live_transcribing", "preview_interrupted"].includes(job.progress?.stage)) statusLabel = job.progress.label;
        if (job.queue) {
          if (Number.isInteger(job.queue.position)) statusLabel += ` · Position ${job.queue.position}`;
          info.append(element("div", "job-queue", job.queue.wait_label));
        }
        row.append(icon, info, element("span", `status ${job.status}`, statusLabel), element("span", "row-arrow", "→")); list.append(row);
      });
      $("#empty-state").hidden = data.jobs.length > 0;
      $("#empty-state h3").textContent = $("#search").value ? "Keine passende Aufnahme gefunden." : "Noch keine Aufnahmen";
      $("#empty-state p").textContent = $("#search").value ? "Versuche es mit einem anderen Dateinamen." : "Lade eine Audiodatei hoch, um zu starten.";
      currentPage = data.page;
      pages = data.pages;
      if (pageNumber.options.length !== pages) {
        const options = document.createDocumentFragment();
        for (let page = 1; page <= pages; page++) {
          options.append(new Option(`${page} von ${pages}`, String(page)));
        }
        pageNumber.replaceChildren(options);
      }
      pageNumber.value = String(currentPage);
      pageNumber.disabled = pages < 2;
      $("#pagination").hidden = pages < 2;
      $("#page-label").textContent = `${currentPage} / ${pages}`;
      $("#previous-page").disabled = currentPage <= 1;
      $("#next-page").disabled = currentPage >= pages;
    } catch (error) {
      if (error.name !== "AbortError") {$("#list-error").textContent = "Keine Verbindung zur Anwendung. Wir versuchen es automatisch erneut."; $("#list-error").hidden = false;}
    } finally {
      if (controller === current) timer = setTimeout(loadJobs, 5000);
    }
  }
  let searchTimer;
  function loadFirstPage() {
    currentPage = 1;
    loadJobs();
  }
  $("#search").addEventListener("input", () => {clearTimeout(searchTimer); searchTimer = setTimeout(loadFirstPage, 200);});
  pageSize.addEventListener("change", loadFirstPage);
  pageNumber.addEventListener("change", () => {
    currentPage = Number(pageNumber.value);
    loadJobs();
  });
  $("#previous-page").addEventListener("click", () => {currentPage = Math.max(1, currentPage - 1); loadJobs();});
  $("#next-page").addEventListener("click", () => {currentPage = Math.min(pages, currentPage + 1); loadJobs();});
  loadJobs();

  const form = $("#upload-form"), input = $("#audio"), dropzone = $("#dropzone"), button = $("#submit-button");
  const introduction = $("#first-visit");
  const panel = form.closest(".upload-panel");
  if (introduction) {
    panel.hidden = true;
    $(".recordings-section").hidden = true;
    $("#intro-file").addEventListener("click", () => input.click());
    const dialog = $("#sample-dialog"), audio = $("#sample-audio");
    $("#sample-open").addEventListener("click", () => dialog.showModal());
    dialog.addEventListener("close", () => audio.pause());
    const cues = Array.from(dialog.querySelectorAll("[data-seconds]"));
    for (const cue of cues) cue.addEventListener("click", () => {
      audio.currentTime = Number(cue.dataset.seconds);
      audio.play().catch(() => audio.focus());
    });
    audio.addEventListener("timeupdate", () => {
      const current = cues.filter(cue => Number(cue.dataset.seconds) <= audio.currentTime).at(-1);
      for (const cue of cues) {
        if (cue === current && !audio.ended) cue.parentElement.setAttribute("aria-current", "time");
        else cue.parentElement.removeAttribute("aria-current");
      }
    });
  }
  function selectionChanged() {
    if (introduction && input.files.length) {
      panel.hidden = false;
      introduction.hidden = true;
      $("#language").focus();
    }
    const file = input.files[0];
    $("#file-title").textContent = file ? file.name : "Audiodatei hier ablegen";
    $("#file-description").textContent = file ? `${(file.size / 1024 / 1024).toFixed(1)} MB · Klicken, um die Datei zu wechseln` : "oder Datei auswählen";
    $("#upload-error").hidden = true;
  }
  input.addEventListener("change", selectionChanged);
  ["dragenter", "dragover"].forEach(type => dropzone.addEventListener(type, event => {event.preventDefault(); dropzone.classList.add("dragging");}));
  ["dragleave", "drop"].forEach(type => dropzone.addEventListener(type, () => dropzone.classList.remove("dragging")));
  dropzone.addEventListener("drop", event => {
    event.preventDefault();
    if (event.dataTransfer.files.length) {const transfer = new DataTransfer(); transfer.items.add(event.dataTransfer.files[0]); input.files = transfer.files; selectionChanged();}
  });
  form.addEventListener("submit", event => {
    event.preventDefault();
    const file = input.files[0];
    const fail = message => {$("#upload-error").textContent = message; $("#upload-error").hidden = false; button.disabled = false; button.textContent = "Transkribieren"; $("#upload-progress").hidden = true;};
    if (!file) return fail("Bitte wähle eine Audiodatei aus.");
    if (file.size > Number(form.dataset.maxMb) * 1024 * 1024) return fail(`Die Datei ist zu gross. Maximal ${form.dataset.maxMb} MB.`);
    button.disabled = true; button.textContent = "Wird übertragen …"; $("#upload-error").hidden = true; $("#upload-progress").hidden = false;
    const xhr = new XMLHttpRequest(); xhr.open("POST", form.action); xhr.setRequestHeader("Accept", "application/json");
    xhr.upload.addEventListener("progress", event => {
      if (event.lengthComputable) {const percent = Math.round(event.loaded / event.total * 100); $("#progress-bar").value = percent; $("#progress-label").textContent = percent === 100 ? "Aufnahme wird geprüft und gespeichert …" : `Datei wird übertragen · ${percent} %`;}
    });
    xhr.addEventListener("load", () => {
      if (xhr.status === 401 && xhr.getResponseHeader("X-Login-Required") === "1") {window.location.assign("/auth/login"); return;}
      let data; try {data = JSON.parse(xhr.responseText);} catch {return fail("Die Anwendung ist gerade nicht erreichbar. Bitte versuche es erneut.");}
      if (xhr.status === 201) {window.location.assign(data.url);} else {fail(data.error || "Die Aufnahme konnte nicht gespeichert werden.");}
    });
    xhr.addEventListener("error", () => fail("Die Verbindung wurde unterbrochen. Prüfe die Auftragsübersicht, bevor du erneut hochlädst."));
    xhr.send(new FormData(form));
  });
}

const detail = $("#job-detail");
if (detail && ["queued", "importing", "running", "cancelling"].includes(detail.dataset.status)) {
  const preview = $("#live-transcript-text"), scroll = $("#live-transcript-scroll"), follow = $("#follow-transcript");
  const scrollToLatest = () => {scroll.scrollTop = scroll.scrollHeight;};
  scrollToLatest();
  scroll.addEventListener("scroll", () => {follow.checked = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 40;});
  follow.addEventListener("change", () => {if (follow.checked) scrollToLatest();});
  async function poll() {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
      const response = await fetch(detail.dataset.statusUrl, {signal: controller.signal, cache: "no-store"});
      if (loginRequired(response)) return;
      if (!response.ok) throw new Error("connection");
      const data = await response.json();
      if (data.job.status !== detail.dataset.status) {window.location.reload(); return;}
      const queue = data.job.queue;
      $("#queue-details").hidden = !queue;
      $("#transcription-progress").hidden = Boolean(queue) || data.job.status === "cancelling";
      $("#processing-percent").hidden = Boolean(queue) || data.job.status === "cancelling";
      if (queue) {
        const position = Number.isInteger(queue.position) ? `Position ${queue.position}` : "Nach Dateiimport";
        if ($("#queue-position").textContent !== position) $("#queue-position").textContent = position;
        if ($("#queue-wait").textContent !== queue.wait_label) $("#queue-wait").textContent = queue.wait_label;
      }
      const progress = data.job.progress;
      const liveCapture = ["recording", "live_transcribing", "preview_interrupted"].includes(progress?.stage);
      $("#processing-note").textContent = liveCapture ? "Die Aufnahme läuft bis zum Streamende. Du kannst diese Seite schliessen." : data.job.status === "cancelling" ? "Die Verarbeitung wird beendet." : `${queue ? "Position unter den wartenden Aufträgen · Zeitangabe geschätzt." : "Geschätzter Gesamtfortschritt."} Du kannst diese Seite schliessen.`;
      if (progress) {
        if ($("#processing-title").textContent !== progress.label) $("#processing-title").textContent = progress.label;
        const percent = Number.isInteger(progress.percent) ? progress.percent : null;
        if (percent === null) $("#transcription-progress").removeAttribute("value");
        else $("#transcription-progress").value = percent;
        $("#processing-percent").textContent = percent === null ? (liveCapture ? "Live" : "Ausstehend") : `${percent} %`;
        $("#live-transcript-empty").textContent = ["recording", "preview_interrupted"].includes(progress.stage) ? "Die Transkription beginnt nach dem Streamende." : "Hier erscheint der Text, sobald die ersten Wörter erkannt sind.";
        if (preview.textContent !== progress.text) {
          preview.textContent = progress.text;
          $("#live-transcript-empty").hidden = Boolean(progress.text);
          if (follow.checked) scrollToLatest();
        }
        $("#preview-truncated").hidden = !progress.truncated;
      }
      $("#detail-connection").textContent = data.worker.state === "ready" ? "" : data.worker.label;
    } catch {
      $("#detail-connection").textContent = "Verbindung unterbrochen. Der Status wird automatisch erneut geprüft.";
      if (!$("#queue-details").hidden) $("#queue-wait").textContent = "Wartezeit wird aktualisiert …";
    }
    finally {clearTimeout(timeout);}
    setTimeout(poll, 1000);
  }
  poll();
}

if ($("#m365-browser")) {
  let location = {source:"onedrive", site:"", drive:"", folder:"", q:""};
  let history = [], next = null, controller, busy = false;
  const selected = new Map();
  const showError = message => {$("#cloud-error").textContent = message; $("#cloud-error").hidden = !message;};
  function selectionChanged() {
    $("#cloud-selected").textContent = `${selected.size} Dateien ausgewählt (max. 20)`;
    $("#cloud-submit").disabled = busy || selected.size === 0;
  }
  async function browse(append = false) {
    if (controller) controller.abort();
    const current = new AbortController(); controller = current;
    showError(""); $("#cloud-message").textContent = "Microsoft 365 wird geladen …";
    $("#cloud-more").disabled = true;
    if (!append) {$("#cloud-files").replaceChildren(); next = null;}
    const params = new URLSearchParams(location);
    if (append && next) params.set("cursor", next);
    try {
      const response = await fetch(`/m365/api/browse?${params}`, {signal:current.signal});
      if (loginRequired(response)) return;
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Microsoft 365 konnte nicht geladen werden.");
      $("#cloud-search").hidden = data.kind === "drives";
      $("#cloud-query").placeholder = data.kind === "sites" ? "SharePoint-Websites suchen" : "Audiodateien suchen";
      $("#cloud-location").textContent = [location.source === "onedrive" ? "OneDrive" : "SharePoint", ...history.map(h => h.name)].join(" / ");
      $("#cloud-back").disabled = history.length === 0 && !location.q;
      data.items.forEach(item => {
        if (item.kind === "audio") {
          const row = element("label", "cloud-row");
          const input = document.createElement("input"); input.type = "checkbox";
          // Selection tokens are stable for this result page and remain signed on the server.
          const key = `${location.source}:${location.drive}:${item.id}`;
          input.checked = selected.has(key);
          input.addEventListener("change", () => {
            if (input.checked && selected.size >= 20) {input.checked = false; return showError("Bitte wähle höchstens 20 Dateien aus.");}
            if (input.checked) selected.set(key, item.selection); else selected.delete(key);
            selectionChanged();
          });
          row.append(input, element("span", "cloud-name", item.name), element("span", "quiet", `${(item.size / 1024 / 1024).toFixed(1)} MB`));
          $("#cloud-files").append(row);
        } else {
          const button = element("button", "cloud-row folder", `${item.kind === "folder" ? "▱" : "▤"} ${item.name} →`); button.type = "button";
          button.addEventListener("click", () => {
            history.push({state:{...location}, name:item.name});
            if (item.kind === "sites") location.site = item.id;
            else if (item.kind === "drives") location.drive = item.id;
            else location.folder = item.id;
            location.q = ""; $("#cloud-query").value = ""; browse();
          });
          $("#cloud-files").append(button);
        }
      });
      next = data.next; $("#cloud-more").hidden = !next;
      $("#cloud-message").textContent = $("#cloud-files").children.length ? "" : (next ? "Keine passenden Dateien auf dieser Seite. Weitere Ergebnisse sind verfügbar." : "Keine passenden Einträge gefunden.");
    } catch (error) {
      if (error.name !== "AbortError") {showError(error.message); $("#cloud-message").textContent = "";}
    } finally {if (controller === current) $("#cloud-more").disabled = false;}
  }
  $("#cloud-source").addEventListener("change", () => {
    location = {source:$("#cloud-source").value, site:"", drive:"", folder:"", q:""};
    history = []; $("#cloud-query").value = ""; browse();
  });
  $("#cloud-search").addEventListener("submit", event => {event.preventDefault(); location.q = $("#cloud-query").value.trim(); browse();});
  $("#cloud-back").addEventListener("click", () => {
    if (location.q) location.q = "";
    else if (history.length) location = history.pop().state;
    $("#cloud-query").value = location.q; browse();
  });
  $("#cloud-more").addEventListener("click", () => browse(true));
  $("#cloud-clear").addEventListener("click", () => {
    selected.clear(); document.querySelectorAll("#cloud-files input").forEach(input => {input.checked = false;}); selectionChanged();
  });
  $("#cloud-enqueue").addEventListener("submit", async event => {
    event.preventDefault(); if (busy || !selected.size) return;
    busy = true; selectionChanged(); showError(""); $("#cloud-submit").textContent = "Aufträge werden angelegt …";
    try {
      const response = await fetch("/m365/api/jobs", {method:"POST", headers:{"Content-Type":"application/json", "X-CSRFToken":$("meta[name='csrf-token']").content},
        body:JSON.stringify({selections:[...selected.values()], language:$("#cloud-language").value, speakers:$("#cloud-speakers").value})});
      if (loginRequired(response)) return;
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Die Aufträge konnten nicht angelegt werden.");
      window.location.assign(data.jobs.length === 1 ? data.jobs[0].url : "/");
    } catch (error) {showError(error.message);}
    finally {busy = false; selectionChanged(); $("#cloud-submit").textContent = "Auswahl transkribieren";}
  });
  selectionChanged(); browse();
}

// The mobile navigation uses the same links as the desktop sidebar.
const navigationToggle = $(".nav-toggle");
if (navigationToggle) {
  const closeNavigation = () => {
    navigationToggle.setAttribute("aria-expanded", "false");
    $(".sidebar").classList.remove("nav-open");
  };
  navigationToggle.addEventListener("click", () => {
    const expanded = navigationToggle.getAttribute("aria-expanded") !== "true";
    navigationToggle.setAttribute("aria-expanded", String(expanded));
    $(".sidebar").classList.toggle("nav-open", expanded);
  });
  $("#primary-nav").addEventListener("click", event => {
    if (event.target.closest("a")) {
      closeNavigation();
    }
  });
  $(".sidebar").addEventListener("keydown", event => {
    if (event.key === "Escape" && navigationToggle.getAttribute("aria-expanded") === "true") {
      closeNavigation();
      navigationToggle.focus();
    }
  });
}

const appearance = $("#appearance-form");
if (appearance) {
  const root = document.documentElement;
  const status = $("#appearance-status");
  let saved = root.dataset.theme;
  let saving = false;

  // Send only one update at a time so rapid keyboard changes cannot finish out of order.
  async function saveAppearance() {
    if (saving) return;
    saving = true;
    status.setAttribute("role", "status");
    status.textContent = "Wird gespeichert …";
    try {
      while (saved !== appearance.elements.theme.value) {
        const theme = appearance.elements.theme.value;
        const response = await fetch(appearance.action, {
          method: "POST",
          body: new FormData(appearance),
          headers: { Accept: "application/json" },
          keepalive: true,
        });
        if (loginRequired(response)) return;
        if (!response.ok || (await response.json()).theme !== theme) throw new Error();
        saved = theme;
      }
      status.textContent = "Gespeichert";
    } catch {
      appearance.elements.theme.value = saved;
      root.dataset.theme = saved;
      status.setAttribute("role", "alert");
      status.textContent = "Die Darstellung konnte nicht gespeichert werden. Bitte versuche es erneut.";
    } finally {
      saving = false;
    }
  }

  appearance.addEventListener("change", () => {
    root.dataset.theme = appearance.elements.theme.value;
    saveAppearance();
  });
}
