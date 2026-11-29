(function () {
  const root = document.getElementById("gradatim-assistant");
  if (!root) return;
  const panel = root.querySelector(".ga-panel");
  const toggle = root.querySelector(".ga-toggle");
  const log = root.querySelector(".ga-log");
  const form = root.querySelector(".ga-form");
  const input = form.querySelector("input");

  function el(tag, text, cls) {
    const e = document.createElement(tag);
    if (text !== undefined) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  }

  function nodeLink(item) {
    const li = el("li");
    const a = el("a", item.node_id);
    a.href = "/node/" + encodeURIComponent(item.node_id) + "/";
    li.append(a, " ", el("span", [item.label, item.zone].filter(Boolean).join(" · "), "muted"));
    return li;
  }

  function tree(levels) {
    const ul = el("ul");
    for (const level of levels) {
      const li = nodeLink({node_id: level.id});
      if (level.up.length) li.append(tree(level.up));
      ul.append(li);
    }
    return ul;
  }

  function block(b) {
    if (b.type === "tree") return tree(b.tree);
    if (b.type === "changes") {
      const ul = el("ul");
      for (const c of b.items) ul.append(el("li", [c.at, c.actor, c.action, c.entity_id].join(" · ")));
      return ul;
    }
    if (b.type === "candidates") {
      const div = el("div");
      for (const item of b.items) {
        const pick = el("button", item.node_id + " (" + item.zone + ")", "ga-pick");
        pick.type = "button";
        pick.addEventListener("click", () => send(lastQuestion.replace(lastQuery, item.node_id)));
        div.append(pick);
      }
      return div;
    }
    const ul = el("ul");
    for (const item of b.items || []) ul.append(nodeLink(item));
    return ul;
  }

  let lastQuestion = "", lastQuery = "";

  async function send(question) {
    log.append(el("div", question, "ga-q"));
    const box = el("div", undefined, "ga-a");
    log.append(box);
    try {
      const resp = await fetch(root.dataset.endpoint, {
        method: "POST",
        credentials: "same-origin",
        headers: {"Content-Type": "application/json", "X-CSRFToken": root.dataset.csrf},
        body: JSON.stringify({question}),
      });
      const data = await resp.json();
      if (resp.status === 401) { window.location.href = "/login/?next=" + encodeURIComponent(location.pathname); return; }
      box.classList.add(data.status || "error");
      box.append(el("div", data.speech || data.error));
      for (const b of data.blocks || []) box.append(block(b));
      lastQuestion = question;
      lastQuery = (data.data && data.data.query) || "";
    } catch (err) {
      box.classList.add("error");
      box.append(el("div", "Request failed · 請求失敗"));
    }
    log.scrollTop = log.scrollHeight;
  }

  toggle.addEventListener("click", () => {
    panel.hidden = !panel.hidden;
    toggle.setAttribute("aria-expanded", String(!panel.hidden));
    if (!panel.hidden) input.focus();
  });
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = input.value.trim();
    if (!q) return;
    input.value = "";
    send(q);
  });
})();
