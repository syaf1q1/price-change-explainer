// Price change explainer - page behaviour. No inline scripts (Content-Security-Policy).
(function () {
  "use strict";
  const csrf = document.querySelector('meta[name="csrf"]').content;
  const $ = (id) => document.getElementById(id);

  async function post(url, body) {
    const r = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify(body || {}),
    });
    let data = {};
    try { data = await r.json(); } catch (e) { data = { message: "Unexpected answer from the program." }; }
    data.httpOk = r.ok;
    return data;
  }
  function say(el, text, cls) { if (!el) return; el.textContent = text; el.className = cls || ""; }

  // ---------- product page: fetch the AI answer, show progress, keep the program's answer on failure
  const answer = $("answer");
  async function loadAnswer(fresh) {
    if (!answer || answer.dataset.ai !== "1") {
      say($("ai-status"), "AI is not set up; showing the answer worked out by the program.", "muted");
      return;
    }
    const status = $("ai-status");
    const started = Date.now();
    const timer = setInterval(() => {
      say(status, "Asking the AI to summarise the reasons… " + Math.round((Date.now() - started) / 1000) + " s (the table below is already final)", "muted");
    }, 500);
    $("btn-ask") && ($("btn-ask").disabled = true);
    try {
      const data = await post("/api/explain/" + encodeURIComponent(answer.dataset.pid) + (fresh ? "?fresh=1" : ""));
      if (data.html) answer.innerHTML = data.html; // server-rendered and escaped by Jinja
      if (data.mode === "ai") {
        const m = data.meta || {};
        say(status, "AI answer in " + m.seconds + " s · " + m.tokens_in + " tokens in, " + m.tokens_out + " out · about US$" + (m.cost_usd || 0).toFixed(4), "muted");
      } else {
        say(status, "AI not used: " + ((data.meta && data.meta.fallback_reason) || "unavailable").replace(/\.$/, "") + ". The answer above was worked out by the program.", "flag");
      }
      if (data.key_rejected) {
        say(status, "The AI service rejected the key. Opening Settings…", "flag");
        setTimeout(() => { window.location.href = "/setup"; }, 1500);
      }
    } catch (e) {
      say(status, "Could not reach the program for the AI answer; the answer above was worked out by the program.", "flag");
    } finally {
      clearInterval(timer);
      $("btn-ask") && ($("btn-ask").disabled = false);
    }
  }
  if (answer) {
    loadAnswer(false);
    $("btn-ask") && $("btn-ask").addEventListener("click", () => loadAnswer(true));
  }

  // ---------- index page
  $("btn-clean") && $("btn-clean").addEventListener("click", async () => {
    say($("clean-result"), "Writing…");
    const d = await post("/api/clean");
    say($("clean-result"), d.folder ? "Saved " + Object.keys(d.files).length + " CSV files in " + d.folder : "Failed.");
  });
  $("btn-reload") && $("btn-reload").addEventListener("click", async () => {
    await post("/api/reload"); window.location.reload();
  });

  // ---------- setup pop-up
  const form = $("setup-form");
  if (form) {
    let keyOk = false, foldersOk = false;
    const save = $("btn-save");
    const refresh = () => { save.disabled = !(keyOk && foldersOk); };
    $("key").addEventListener("input", () => { keyOk = false; refresh(); });
    $("model").addEventListener("input", () => { keyOk = false; refresh(); });

    $("btn-test").addEventListener("click", async () => {
      say($("test-result"), "Testing…");
      const d = await post("/api/setup/test-key", { key: $("key").value, model: $("model").value });
      keyOk = !!d.ok;
      say($("test-result"), (d.ok ? "✔ " : "✖ ") + (d.message || ""), d.ok ? "ok" : "flag");
      refresh();
    });

    function describe(d) {
      const out = [];
      if (d.exports) out.push(d.exports.ok ? "✔ SAP exports: all " + d.exports.found.length + " files found."
        : "✖ SAP exports: missing " + d.exports.missing.join(", ") + ".");
      if (d.company) out.push(d.company.ok ? "✔ Company files: " + d.company.price_lists + " price lists and " + d.company.old_boms + " old BOM files."
        : "✖ Company files: need 'price_lists' and 'Old Product Bom' folders with .xlsx files (found " + d.company.price_lists + " price lists, " + d.company.old_boms + " old BOMs).");
      return out.join(" ");
    }
    async function check() {
      const body = { exports: $("exports").value, company: $("company").value, use_sample: $("use_sample").checked };
      const d = await post("/api/setup/check-folders", body);
      foldersOk = !!(d.exports && d.exports.ok && d.company && d.company.ok);
      say($("folder-result"), describe(d), foldersOk ? "ok" : "flag");
      refresh();
    }
    $("btn-check").addEventListener("click", check);
    $("use_sample").addEventListener("change", () => {
      const s = $("use_sample").checked;
      $("exports").disabled = s; $("company").disabled = s;
      check();
    });
    document.querySelectorAll("[data-browse]").forEach((b) => b.addEventListener("click", async () => {
      const d = await post("/api/setup/browse");
      if (d.folder) { $(b.dataset.browse).value = d.folder; check(); }
      else if (d.message) say($("folder-result"), d.message, "flag");
    }));
    if ($("use_sample").checked) { $("exports").disabled = true; $("company").disabled = true; }
    if ($("exports").value || $("use_sample").checked) check();

    save.addEventListener("click", async () => {
      say($("save-result"), "Saving…");
      const d = await post("/api/setup/save", {
        key: $("key").value, model: $("model").value, exports: $("exports").value,
        company: $("company").value, use_sample: $("use_sample").checked,
      });
      if (d.ok) { window.location.href = "/"; }
      else say($("save-result"), "✖ " + (d.message || "Could not save."), "flag");
    });
  }
})();
