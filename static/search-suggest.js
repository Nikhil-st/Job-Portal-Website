// Accessible search-as-you-type for job search inputs (WAI-ARIA combobox pattern).
// Progressive enhancement: without JS the input is a plain search box that submits normally.
(function () {
  const cache = new Map();

  // Build a highlighted label with DOM nodes (never innerHTML), so names can't inject markup.
  function highlight(text, q) {
    const frag = document.createDocumentFragment();
    const i = text.toLowerCase().indexOf(q.toLowerCase());
    if (!q || i < 0) { frag.append(text); return frag; }
    const mark = document.createElement("mark");
    mark.textContent = text.slice(i, i + q.length);
    frag.append(text.slice(0, i), mark, text.slice(i + q.length));
    return frag;
  }

  document.querySelectorAll("input[data-suggest]").forEach((input, n) => {
    const form = input.form;
    const API = input.dataset.suggestApi || "/api/v1/jobs/";
    const listId = `suggest-${n}`;
    const box = document.createElement("ul");
    box.id = listId;
    box.className = "suggest";
    box.setAttribute("role", "listbox");
    box.hidden = true;
    input.parentElement.style.position = "relative";
    input.parentElement.append(box);
    input.setAttribute("role", "combobox");
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-expanded", "false");
    input.setAttribute("aria-controls", listId);
    input.removeAttribute("list");

    let items = [], active = -1, timer = null, controller = null;

    function close() {
      box.hidden = true; active = -1;
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
    }

    function render(q) {
      box.replaceChildren();
      items.forEach((d, i) => {
        const li = document.createElement("li");
        li.id = `${listId}-${i}`;
        li.setAttribute("role", "option");
        li.dataset.url = d.url;
        const name = document.createElement("span");
        name.className = "s-name";
        name.append(highlight(d.label || d.name, q));
        const meta = document.createElement("span");
        meta.className = "s-meta";
        meta.textContent = d.meta || "";
        li.append(name, meta);
        li.addEventListener("mousedown", (e) => { e.preventDefault(); location.href = d.url; });
        box.append(li);
      });
      const all = document.createElement("li");
      all.id = `${listId}-all`;
      all.setAttribute("role", "option");
      all.className = "s-all";
      all.textContent = items.length ? `See all results for “${q}”` : `No matches for “${q}”. Search anyway`;
      all.addEventListener("mousedown", (e) => { e.preventDefault(); form.submit(); });
      box.append(all);
      box.hidden = false;
      input.setAttribute("aria-expanded", "true");
    }

    function move(delta) {
      const opts = box.querySelectorAll("[role=option]");
      if (!opts.length) return;
      active = (active + delta + opts.length) % opts.length;
      opts.forEach((o, i) => o.setAttribute("aria-selected", String(i === active)));
      input.setAttribute("aria-activedescendant", opts[active].id);
      opts[active].scrollIntoView({ block: "nearest" });
    }

    async function lookup(q) {
      const key = `${API}|${q}`;
      if (cache.has(key)) return cache.get(key);
      controller && controller.abort(); // only the latest keystroke's request matters
      controller = new AbortController();
      const res = await fetch(`${API}?q=${encodeURIComponent(q)}`, { signal: controller.signal, headers: { Accept: "application/json" } });
      if (!res.ok) throw new Error(res.status);
      const data = (await res.json()).results.slice(0, 6);
      cache.set(key, data);
      return data;
    }

    input.addEventListener("input", () => {
      clearTimeout(timer);
      const q = input.value.trim().slice(0, 100);
      if (q.length < 2) { close(); return; }
      timer = setTimeout(async () => {
        try { items = await lookup(q); if (input.value.trim().slice(0, 100) === q) render(q); }
        catch (err) { if (err.name !== "AbortError") close(); }
      }, 180);
    });

    input.addEventListener("keydown", (e) => {
      if (box.hidden) return;
      if (e.key === "ArrowDown") { e.preventDefault(); move(1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); move(-1); }
      else if (e.key === "Escape") { close(); }
      else if (e.key === "Enter" && active >= 0) {
        const opt = box.querySelectorAll("[role=option]")[active];
        e.preventDefault();
        if (opt.dataset.url) location.href = opt.dataset.url; else form.submit();
      }
    });
    input.addEventListener("blur", () => setTimeout(close, 120));
  });
})();
