// Page code only. All decisions come from the Python API.
const ICON = { pass: "✓", ask: "?", fail: "✕" };
const WORD = { pass: "Yes", ask: "Not stated", fail: "No" };
const $ = (selector, from = document) => from.querySelector(selector);
const esc = (text) => String(text).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const form = $("#needs");
let jobs = [], selected = "", hideBad = false, pasted = "", current = null, latest = 0;
let mine = [], student = "";
const VIEWS = ["paste", "mine"]; // Views that are not a job.
const applied = (id) => mine.some((a) => a.job_id === id);

const needs = () => ({ country: form.country.value, workplace: form.workplace.value, study: form.study.value, sponsorship: form.sponsorship.checked });
async function api(path, body, method = body ? "POST" : "GET") {
  const reply = await fetch(path, { method, ...(body && { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }) });
  if (!reply.ok) throw new Error(reply.status);
  return reply.status === 204 ? null : reply.json();
}
function toast(text) {
  $("#toast").textContent = text; $("#toast").classList.add("show");
  clearTimeout(toast.timer); toast.timer = setTimeout(() => $("#toast").classList.remove("show"), 2600);
}
const failed = () => toast("Something went wrong. Please try again.");
const logo = (job) => `<span class="logo" style="background:${esc(job.color)}" aria-hidden="true">${esc(job.company[0])}</span>`;
const badge = (fit) => `<span class="badge ${fit.status}">${ICON[fit.status]} ${esc(fit.label)}</span>`;

function fitBox(fit, readBy) {
  const button = { ask: ["ask", "Write to the recruiter"], fail: ["fit", "Show jobs that fit me"] }[fit.status];
  return `<section class="fit" aria-labelledby="fit-title">
    <div class="fithead"><h3 id="fit-title">Can I apply?</h3>${badge(fit)}</div>
    <p class="lead"><strong>${esc(fit.heading)}.</strong> ${esc(fit.text)}</p>
    <ul class="checks">${fit.checks.map((c) => `<li class="${c.status}"><span class="dot" role="img" aria-label="${WORD[c.status]}">${ICON[c.status]}</span>
      <div><strong>${esc(c.title)}</strong><p>${esc(c.detail)}</p>${c.quote ? `<blockquote>“${esc(c.quote)}”</blockquote>` : ""}</div></li>`).join("")}</ul>
    ${button ? `<button type="button" class="btn dark" data-act="${button[0]}">${button[1]}</button>` : ""}<div id="draft"></div>
    <p class="by">${readBy === "ai" ? "Read by AI. Each quote was checked against the post." : "Read with simple text rules, so it can miss things."}</p></section>`;
}
function drawList() {
  const shown = jobs.filter((job) => !hideBad || job.fit.status !== "fail");
  if (!VIEWS.includes(selected) && !shown.some((job) => job.id === selected)) selected = shown[0]?.id || "";
  const good = jobs.filter((job) => job.fit.status === "pass").length;
  $("#count").textContent = `${shown.length} of ${jobs.length} jobs shown. ${good} good fit${good === 1 ? "" : "s"}.`;
  $("#jobs").innerHTML = shown.map((job) => `<li><button type="button" class="card" data-id="${job.id}" aria-current="${job.id === selected}">
    ${logo(job)}<span class="cardtext"><span class="co">${esc(job.company)}</span><strong>${esc(job.title)}</strong>
    <span class="meta">${esc(job.pay)} · ${esc(job.location)}</span>${badge(job.fit)}${applied(job.id) ? `<span class="applied">✓ You applied</span>` : ""}</span></button></li>`).join("")
    || `<li class="empty">No jobs fit what you need. Change your needs above.</li>`;
}
function drawDetail() {
  if (selected === "paste") return drawPaste();
  if (selected === "mine") return drawMine();
  const job = jobs.find((j) => j.id === selected);
  current = job?.fit;
  $("#detail").innerHTML = !job ? "" : `<div class="jobhead">${logo(job)}<div><strong>${esc(job.company)}</strong><p>${esc(job.industry)}</p></div></div>
    <h2 class="title">${esc(job.title)}</h2>
    <p class="meta">Posted ${esc(job.posted)} · ${esc(job.pay)} · ${esc(job.type)} · ${esc(job.workplace)}</p>
    ${fitBox(job.fit, job.read_by)}
    <div class="actions">${applied(job.id) ? `<strong>✓ You applied</strong><button type="button" class="btn" data-withdraw="${job.id}">Withdraw</button>`
      : `<button type="button" class="btn ${job.fit.status === "pass" ? "dark" : ""}" data-act="apply">${job.fit.status === "pass" ? "Apply" : "Apply anyway"}</button>`}</div>
    <form class="ask" id="ask"><h3>Ask about this job</h3><div class="row"><input name="question" required minlength="3" maxlength="500" aria-label="Your question" placeholder="Is there a coding test?"><button class="btn dark">Ask</button></div>
      <label class="tick"><input type="checkbox" name="all"> Search all jobs</label><div id="reply" aria-live="polite"></div></form>
    <h3 class="about">Job description</h3>${job.sections.map(([h, t]) => `<h4>${esc(h)}</h4><p>${esc(t)}</p>`).join("")}`;
}
function drawMine() {
  $("#detail").innerHTML = `<h2 class="title">My applications</h2><p class="lead">You are using the made-up student ${esc(student)}. No real details are saved.</p>
    ${mine.length ? "" : "<p>You have not applied to any job yet.</p>"}<ul class="mine">${mine.map((a) => {
      const job = jobs.find((j) => j.id === a.job_id);
      return job ? `<li><div><strong>${esc(job.title)}</strong><br><span class="meta">${esc(job.company)} · Applied ${new Date(a.created_at).toLocaleDateString()}</span></div>
        <button type="button" class="btn" data-withdraw="${job.id}">Withdraw</button></li>` : "";
    }).join("")}</ul>`;
}
async function loadMine() {
  const data = await api("/api/applications");
  mine = data.applications; student = data.student;
  $("#mine").textContent = `My applications (${mine.length})`;
  $("#avatar").textContent = student.split(" ").map((word) => word[0]).join("");
}
async function changeApplication(id, method, message) {
  await (method === "POST" ? api("/api/applications", { job_id: id, needs: needs() }) : api("/api/applications/" + id, null, "DELETE"));
  await loadMine(); drawList(); drawDetail(); toast(message);
}
function drawPaste() {
  $("#detail").innerHTML = `<h2 class="title">Check a job post</h2><p class="lead">Paste the full text of any job post. Leave out personal details.</p>
    <form id="check"><textarea name="text" rows="9" required minlength="80" maxlength="12000" aria-label="Job post text"></textarea><button class="btn dark">Check it</button></form><div id="result" aria-live="polite"></div>`;
  $("#check").text.value = pasted;
}
async function runCheck() {
  $("#result").innerHTML = "<p>Reading the post…</p>";
  const data = await api("/api/check", { text: pasted, needs: needs() });
  if (selected !== "paste") return;
  current = data.fit;
  $("#result").innerHTML = fitBox(data.fit, data.read_by);
}
async function runAsk(ask) {
  const job = selected;
  $("#reply").innerHTML = "<p>Looking in the posts…</p>";
  const data = await api("/api/ask", { question: ask.question.value, job_id: ask.all.checked ? null : job });
  if (selected !== job || !$("#reply")) return;
  const used = data.sources.filter((s) => s.cited);
  $("#reply").innerHTML = `<p class="answer">${esc(data.answer)}</p>${data.status === "unverified" ? "<p>This answer has no source. Check the post yourself.</p>" : ""}
    ${(data.status === "not_stated" ? [] : used.length ? used : data.sources).map((s) => `<blockquote><strong>[${s.number}] ${esc(s.company)}, ${esc(s.section)}</strong><br>${esc(s.text)}</blockquote>`).join("")}`;
}
async function refresh() {
  const turn = ++latest;
  const found = await api("/api/jobs?" + new URLSearchParams(needs()));
  if (turn !== latest) return; // A newer change is already on its way.
  jobs = found; drawList();
  if (selected === "paste") { if (pasted) await runCheck(); } else drawDetail();
}
form.addEventListener("submit", (e) => e.preventDefault());
form.addEventListener("change", () => refresh().catch(failed));
$("#hide").addEventListener("change", (e) => { hideBad = e.target.checked; drawList(); if (!VIEWS.includes(selected)) drawDetail(); });
function select(id) {
  selected = id; drawList(); drawDetail();
  if (matchMedia("(max-width: 860px)").matches) $("#detail").scrollIntoView();
}
$("#paste").addEventListener("click", () => select("paste"));
$("#mine").addEventListener("click", () => select("mine"));
$("#jobs").addEventListener("click", (e) => { const card = e.target.closest("[data-id]"); if (card) select(card.dataset.id); });
$("#detail").addEventListener("submit", (e) => {
  e.preventDefault();
  if (e.target.id === "ask") runAsk(e.target).catch(failed);
  if (e.target.id === "check") { pasted = e.target.text.value; runCheck().catch(failed); }
});
$("#detail").addEventListener("click", async (e) => {
  const act = e.target.closest("[data-act]")?.dataset.act;
  const button = e.target.closest("[data-act=apply], [data-withdraw]");
  if (button) {
    button.disabled = true;
    const id = button.dataset.withdraw;
    try { await (id ? changeApplication(id, "DELETE", "Application withdrawn") : changeApplication(selected, "POST", "Application saved")); }
    catch { button.disabled = false; failed(); }
  }
  if (act === "fit") { hideBad = true; $("#hide").checked = true; selected = ""; drawList(); drawDetail(); scrollTo(0, 0); }
  if (act === "ask") {
    $("#draft").innerHTML = `<label for="msg">Your message (you can edit it)</label><textarea id="msg" rows="9"></textarea><button type="button" class="btn" data-act="copy">Copy message</button>`;
    $("#msg").value = current.message; $("#msg").focus();
  }
  if (act === "copy") try { await navigator.clipboard.writeText($("#msg").value); toast("Message copied"); } catch { $("#msg").select(); toast("Press Ctrl+C to copy"); }
});
(async () => {
  form.country.innerHTML = (await api("/api/countries")).map((c) => `<option>${esc(c)}</option>`).join("");
  form.country.value = "Portugal";
  await loadMine();
  await refresh();
})().catch(failed);
