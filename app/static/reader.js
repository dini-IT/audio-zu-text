// SPDX-License-Identifier: AGPL-3.0-only
(() => {
  const reader = document.querySelector(".reader");
  const viewport = reader?.querySelector("#transcript-text");
  if (!viewport) return;

  const audio = document.querySelector(".audio-panel audio");
  const input = reader.querySelector("#reader-query");
  const count = reader.querySelector("#reader-count");
  const prev = reader.querySelector("#reader-prev");
  const next = reader.querySelector("#reader-next");
  const listen = reader.querySelector("#reader-listen");
  const status = reader.querySelector("#reader-playback-status");
  const passages = Array.from(viewport.querySelectorAll(".reader-passage"));
  const timed = passages.filter(p => p.hasAttribute("data-start"))
    .sort((a, b) => Number(a.dataset.start) - Number(b.dataset.start));
  const paragraphs = passages.map(p => {
    const spans = Array.from(p.querySelector(".reader-words").children);
    const texts = spans.map(s => s.textContent);
    return {spans, texts, text: texts.join("")};
  });
  let matches = [];
  let index = -1;
  let active = null;

  function playAt(ms) {
    if (!audio || ms === undefined) return;
    status.hidden = true;
    const failed = () => {
      status.textContent = "Die Aufnahme konnte an dieser Stelle nicht abgespielt werden.";
      status.hidden = false;
    };
    try {
      audio.currentTime = Number(ms) / 1000;
      audio.play().catch(failed);
    } catch { failed(); }
  }

  function syncPosition() {
    const now = audio.currentTime * 1000;
    let lo = 0, hi = timed.length;
    while (lo < hi) {
      const mid = Math.floor((lo + hi) / 2);
      if (Number(timed[mid].dataset.start) <= now) lo = mid + 1;
      else hi = mid;
    }
    const current = audio.ended ? null : timed[lo - 1];
    if (current === active) return;
    active?.removeAttribute("aria-current");
    current?.setAttribute("aria-current", "time");
    active = current;
  }

  if (audio) {
    for (const p of timed) {
      const button = p.querySelector("button.reader-time");
      button.disabled = false;
      button.addEventListener("click", () => playAt(p.dataset.start));
    }
    for (const event of ["timeupdate", "seeked", "ended"]) audio.addEventListener(event, syncPosition);
    syncPosition();
  }

  function selectMatch(number, scroll) {
    for (const mark of matches[index]?.marks || []) mark.classList.remove("selected");
    index = matches.length ? (number + matches.length) % matches.length : -1;
    const match = matches[index];
    if (match) {
      for (const mark of match.marks) mark.classList.add("selected");
      if (scroll) {
        const offset = match.marks[0].getBoundingClientRect().top - viewport.getBoundingClientRect().top;
        viewport.scrollTop += offset - viewport.clientHeight / 3;
      }
    }
    count.textContent = !input.value.trim() ? "" : match ? `${index + 1} von ${matches.length}` : "Keine Treffer";
    prev.disabled = next.disabled = matches.length < 2;
    if (listen) listen.hidden = match?.start === undefined;
  }

  function search() {
    const query = input.value.trim();
    const pattern = query && new RegExp(query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "giu");
    matches = [];
    index = -1;
    for (const {spans, texts, text} of paragraphs) {
      const ranges = pattern ? Array.from(text.matchAll(pattern), hit => {
        const match = {from: hit.index, to: hit.index + hit[0].length, marks: [], number: matches.length};
        matches.push(match);
        return match;
      }) : [];
      // A phrase can cross a noScribe bookmark. Paint both parts as one match.
      let offset = 0, r = 0;
      spans.forEach((span, i) => {
        const value = texts[i];
        const end = offset + value.length;
        if (r < ranges.length && ranges[r].from < end) {
          const parts = [];
          let cursor = 0;
          while (r < ranges.length && ranges[r].from < end) {
            const match = ranges[r];
            const left = Math.max(0, match.from - offset);
            const right = Math.min(value.length, match.to - offset);
            const mark = document.createElement("mark");
            mark.textContent = value.slice(left, right);
            mark.dataset.match = match.number;
            if (!match.marks.length) match.start = span.dataset.start;
            match.marks.push(mark);
            parts.push(value.slice(cursor, left), mark);
            cursor = right;
            if (match.to > end) break;
            r++;
          }
          span.replaceChildren(...parts, value.slice(cursor));
        } else if (span.childElementCount) {
          span.textContent = value;
        }
        offset = end;
      });
    }
    selectMatch(0, true);
  }

  reader.querySelector(".reader-tools").hidden = false;
  input.addEventListener("input", search);
  input.addEventListener("keydown", event => {
    if (event.key === "Enter") {
      event.preventDefault();
      selectMatch(index + (event.shiftKey ? -1 : 1), true);
    }
  });
  prev.addEventListener("click", () => selectMatch(index - 1, true));
  next.addEventListener("click", () => selectMatch(index + 1, true));
  listen?.addEventListener("click", () => playAt(matches[index]?.start));
  viewport.addEventListener("click", event => {
    const mark = event.target.closest("mark[data-match]");
    if (!mark) return;
    selectMatch(Number(mark.dataset.match), false);
    playAt(matches[index].start);
  });

  const copy = reader.querySelector("#copy-transcript");
  copy.hidden = false;
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(paragraphs.map(p => p.text).join("\n\n"));
      copy.textContent = "Kopiert ✓";
    } catch { copy.textContent = "Bitte TXT herunterladen"; }
  });
})();
