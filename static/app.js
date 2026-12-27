"use strict";

const $ = (id) => document.getElementById(id);
const STARTERS = [
  "What does the principle of transparency require?",
  "Why might a model that scores well on test data still fail once deployed?",
  "What should be checked before collecting data for an AI system?",
];
let conversationId = null;
let busy = false;

// Build an element. Text is always set as text, never as HTML, so document
// or model text can never run as code in the page.
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function pageLabel(hit) {
  return `PDF page ${hit.pdf_page}` + (hit.printed_page ? ` (printed ${hit.printed_page})` : "");
}

async function getJson(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  return response.json();
}

/* ---------- Evidence panel ---------- */

function showEvidenceHint(text) {
  $("evidence").replaceChildren(el("h2", "", "Evidence"), el("p", "hint", text));
}

function showEvidence(result, number) {
  const hit = result.hits[number - 1];
  const list = el("ul", "sources");
  result.hits.forEach((h, i) => {
    const button = el("button");
    button.append(el("span", "", `[${i + 1}] ${pageLabel(h)}`), el("span", "", `match ${h.score.toFixed(2)}`));
    if (i === number - 1) button.setAttribute("aria-current", "true");
    button.onclick = () => showEvidence(result, i + 1);
    const item = el("li");
    item.append(button);
    list.append(item);
  });

  const image = el("img", "page-image");
  image.alt = `Image of ${pageLabel(hit)}`;
  image.src = `/api/pages/${hit.pdf_page}.png`;
  image.onerror = () => image.replaceWith(el("p", "hint", "The page image could not be loaded."));

  const cited = result.citations.some((c) => c.n === number);
  $("evidence").replaceChildren(
    el("h2", "", "Passages searched"), list,
    el("h2", "", pageLabel(hit)),
    el("p", "where", `${hit.section}${cited ? "" : " (not cited in the answer)"}`),
    el("p", "passage", hit.text.replace(`[${hit.section}]\n`, "")), image);
  $("evidence").scrollTop = 0;
}

/* ---------- Conversation ---------- */

function showEmptyThread() {
  const box = el("div", "empty");
  box.append(el("h2", "", "What would you like to know?"),
    el("p", "", "Answers come only from this document, with the page to check. If it is not in there, ETHOS says so."));
  for (const text of STARTERS) {
    const button = el("button", "starter", text);
    button.onclick = () => ask(text);
    box.append(button);
  }
  $("thread").replaceChildren(box);
  showEvidenceHint("Ask a question, then select a citation to see the passage and its page.");
}

function addTurn(question) {
  const turn = el("article");
  turn.append(el("p", "asked", question));
  $("thread").querySelector(".empty")?.remove();
  $("thread").append(turn);
  return turn;
}

function addSearchedFor(turn, question, searchedFor) {
  if (searchedFor !== question) turn.append(el("p", "searched", `Searched for: ${searchedFor}`));
}

// Replace each [1] in the answer with a button that opens its passage.
function answerWithChips(result) {
  const paragraph = el("p", "answer");
  for (const part of result.text.split(/(\[\d+\])/)) {
    const number = Number(part.match(/^\[(\d+)\]$/)?.[1]);
    const citation = result.citations.find((c) => c.n === number);
    if (!citation) {
      paragraph.append(part);
      continue;
    }
    const chip = el("button", "chip", `PDF p. ${citation.pdf_page}`);
    chip.title = `${pageLabel(citation)}: ${citation.section}`;
    chip.onclick = () => {
      document.querySelectorAll(".chip.selected").forEach((c) => c.classList.remove("selected"));
      chip.classList.add("selected");
      showEvidence(result, number);
    };
    paragraph.append(chip);
  }
  return paragraph;
}

function addResult(turn, result) {
  turn.append(answerWithChips(result));
  if (result.status === "unverified") {
    turn.append(el("p", "note", "Unverified: no passage clearly supports this answer. Check the document before using it."));
  }
  if (result.unsupported_numbers.length) {
    turn.append(el("p", "note", `Check these numbers, they are not in the passages: ${result.unsupported_numbers.join(", ")}`));
  }
  const meta = el("p", "meta", `Action: ${result.action ?? "none"}. ${result.why}. ${result.seconds} s. `);
  if (result.refused_by === "score") meta.append("No passage was close enough, so the model was not used. ");
  if (result.refused_by === "model") meta.append("The model read the closest passages and found no answer. ");
  if (result.hits.length) {
    const button = el("button", "", result.status === "answered" ? "View passages" : "View closest passages");
    button.onclick = () => showEvidence(result, result.citations[0]?.n ?? 1);
    meta.append(button);
  }
  turn.append(meta);
}

// The server sends one JSON object per line. A network chunk may end mid-line.
async function readLines(response, onEvent) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    const lines = buffer.split("\n");
    buffer = lines.pop();
    for (const line of lines) onEvent(JSON.parse(line));
  }
}

async function ask(question) {
  question = question.trim();
  if (busy || !question) return;
  busy = true;
  $("send").disabled = true;
  $("question").value = "";
  const turn = addTurn(question);
  const draft = el("p", "answer draft", "Searching the document and reading the closest passages. This takes about 10 seconds.");
  turn.append(draft);
  turn.scrollIntoView({ block: "start" });

  let text = "";
  let finished = false;
  try {
    const response = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, conversation_id: conversationId }),
    });
    if (!response.ok) throw new Error(`Request failed (${response.status})`);
    await readLines(response, (event) => {
      if (event.type === "start") {
        addSearchedFor(turn, question, event.searched_for);
        turn.append(draft);                    // keep the draft below "Searched for"
      } else if (event.type === "text") {
        text += event.text;
        draft.textContent = text;
      } else if (event.type === "error") {
        throw new Error(event.message);
      } else if (event.type === "done") {
        finished = true;
        conversationId = event.conversation_id;
        draft.remove();
        addResult(turn, event.result);
        if (event.result.citations.length) showEvidence(event.result, event.result.citations[0].n);
        else showEvidenceHint("Nothing was cited for this question.");
      }
    });
    if (!finished) throw new Error("The connection closed before the answer was finished.");
    loadRecent();
  } catch (error) {
    draft.remove();
    turn.append(el("p", "note", error instanceof TypeError
      ? "ETHOS is not running. Start it again with app.py, then retry." : error.message));
    const retry = el("button", "secondary", "Try again");
    retry.onclick = () => { turn.remove(); ask(question); };
    turn.append(retry);
    loadStatus();
  } finally {
    busy = false;
    $("send").disabled = false;
    $("question").focus();
  }
}

async function loadRecent() {
  const items = await getJson("/api/conversations");
  $("recent").replaceChildren(...items.map((c) => {
    const button = el("button", "", c.title);
    button.title = c.title;
    button.onclick = () => openConversation(c.id);
    const item = el("li");
    item.append(button);
    return item;
  }));
  if (!items.length) $("recent").append(el("p", "", "No conversations yet"));
}

async function openConversation(id) {
  if (busy) return;
  const messages = await getJson(`/api/conversations/${id}`);
  showView("ask");
  conversationId = id;
  $("thread").replaceChildren();
  for (const m of messages) {
    const turn = addTurn(m.question);
    addSearchedFor(turn, m.question, m.searched_for);
    addResult(turn, m.result);
  }
  showEvidenceHint("Select a citation to see the passage and its page.");
}

function newConversation() {
  if (busy) return;
  conversationId = null;
  showView("ask");
  showEmptyThread();
  $("question").focus();
}

/* ---------- Activity log ---------- */

async function loadActivity() {
  const rows = await getJson("/api/activity");
  if (!rows.length) {
    $("activity").replaceChildren(el("p", "source", "Nothing logged yet. Ask a question first."));
    return;
  }
  const table = el("table");
  const head = el("tr");
  for (const title of ["Time", "Action", "Question", "PDF pages searched", "Scores", "Refused", "Seconds"]) head.append(el("th", "", title));
  table.append(head);
  for (const r of rows) {
    const row = el("tr");
    row.append(el("td", "nowrap", r.time), el("td", "", r.action), el("td", "question", r.question),
      el("td", "", r.pages), el("td", "", r.scores), el("td", "", r.refused), el("td", "", String(r.seconds)));
    table.append(row);
  }
  $("activity").replaceChildren(table);
}

/* ---------- Page setup ---------- */

function showView(name) {
  for (const view of ["ask", "activity"]) $(`view-${view}`).hidden = view !== name;
  for (const button of document.querySelectorAll("[data-view]")) {
    if (button.dataset.view === name) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  document.body.classList.toggle("no-evidence", name !== "ask");
  $("view-title").textContent = name === "ask" ? "Ask the document" : "Activity log";
  if (name === "activity") loadActivity();
}

async function loadStatus() {
  try {
    const s = await getJson("/api/status");
    $("status").textContent = `On-device, ${s.host}`;
    $("status").title = `${s.model}, ${s.chunks} passages, ${s.mode} search`;
    $("status").classList.remove("offline");
  } catch {
    $("status").textContent = "Not running";
    $("status").classList.add("offline");
  }
}

document.querySelectorAll("[data-view]").forEach((b) => { b.onclick = () => showView(b.dataset.view); });
$("new-chat").onclick = newConversation;
$("ask-form").onsubmit = (event) => { event.preventDefault(); ask($("question").value); };
$("question").onkeydown = (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    ask($("question").value);
  }
};
$("clear").onclick = () => { if (!busy) $("clear-dialog").showModal(); };
$("clear-dialog").onclose = async () => {
  if ($("clear-dialog").returnValue !== "clear") return;
  $("clear-dialog").returnValue = "";
  await getJson("/api/memory", { method: "DELETE" });
  newConversation();
  loadRecent();
};

showEmptyThread();
loadStatus();
loadRecent();
