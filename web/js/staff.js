import { $, db, el, requireRole, showMessage, watchTickets, when } from "./common.js";

const URGENCY = ["high", "normal", "low"];
const STATUS = { new: "AI is working", ready: "Draft ready", needs_person: "Needs a person", answered: "Answered" };
const TOPIC = { return_refund: "returns and refunds" };
const GAP = /\[\[[\s\S]*?\]\]/g;

let tickets = [], filter = "open", selected = null; // selected: the ticket shown, as it was loaded

// ---------- List ----------

function rank(ticket) {
  const place = URGENCY.indexOf(ticket.draft?.urgency);
  return place < 0 ? URGENCY.length : place;
}

function visibleTickets() {
  if (filter === "answered") return tickets.filter((t) => t.status === "answered").sort((a, b) => b.id - a.id);
  return tickets.filter((t) => t.status !== "answered").sort((a, b) => rank(a) - rank(b) || a.id - b.id);
}

function urgencyTag(urgency) {
  return urgency ? el("span", { className: `urgency ${urgency}` }, `${urgency[0].toUpperCase()}${urgency.slice(1)}`) : null;
}

function row(ticket) {
  const button = el("button", { type: "button", className: "row", onclick: () => open(ticket.id) },
    el("span", { className: "row-top" }, el("strong", {}, ticket.subject), urgencyTag(ticket.draft?.urgency)),
    el("span", { className: "small" }, `${STATUS[ticket.status]} · ${ticket.id} · `, when(ticket.created_at)));
  if (ticket.id === selected?.id) button.setAttribute("aria-current", "true");
  return el("li", {}, button);
}

function drawList() {
  const open = tickets.filter((t) => t.status !== "answered").length;
  $("#open-count").textContent = open;
  const rows = visibleTickets();
  $("#tickets").replaceChildren(...rows.map(row));
  const empty = filter === "open" ? "Every ticket is answered." : "No ticket has been answered yet.";
  showMessage($("#list-message"), rows.length ? "" : empty);
}

async function load() {
  const { data, error } = await db.from("ticket")
    .select("id, subject, status, created_at, draft(urgency)").order("id", { ascending: false }).limit(500);
  if (error) return showMessage($("#list-message"), "The tickets can't be loaded right now. Please reload the page.", true);
  tickets = data;
  drawList();
  // Redraw the open ticket only if its status changed, so a reply being written is never lost
  const now = selected && tickets.find((t) => t.id === selected.id);
  if (now && now.status !== selected.status) open(now.id);
}

// ---------- One ticket ----------

async function open(id) {
  const { data, error } = await db.from("ticket")
    .select("id, subject, body, status, created_at, draft(*), reply(body, created_at)").eq("id", id).single();
  if (error) return showMessage($("#list-message"), "This ticket can't be opened right now.", true);
  const sameTicket = selected?.id === id, typed = $("#reply").value, oldDraft = selected?.draft?.body ?? "";
  selected = data;
  drawList();
  drawTicket();
  // The page may reload this ticket while staff are writing: keep their text
  if (sameTicket && typed !== oldDraft && data.status !== "answered") $("#reply").value = typed;
  drawGaps();
  document.body.classList.add("detail-open");
  if (!sameTicket) $("#subject").focus();
}

function drawTicket() {
  const { draft, reply, status } = selected;
  const canAnswer = status === "ready" || status === "needs_person";
  $("#nothing").hidden = true;
  $("#ticket").hidden = false;
  $("#subject").textContent = selected.subject;
  $("#facts").replaceChildren(
    `Ticket ${selected.id} · `, when(selected.created_at), ` · ${STATUS[status]}`,
    draft?.topic ? ` · Topic: ${TOPIC[draft.topic] ?? draft.topic} · Urgency: ` : "", urgencyTag(draft?.urgency) ?? "");
  $("#body").textContent = selected.body;

  $("#working").hidden = status !== "new";
  $("#reason").hidden = status !== "needs_person";
  $("#reason").textContent = draft?.decision === "rejected" ? "You rejected the draft. Please write the reply yourself."
    : `Please write this reply yourself. ${draft?.reason ?? ""}`;

  $("#answer").hidden = !canAnswer;
  $("#reply").value = status === "ready" ? draft.body : "";
  $("#example").checked = false;
  $("#reject").hidden = status !== "ready";
  showMessage($("#answer-message"), "");

  $("#sent").hidden = !reply;
  if (reply) {
    $("#sent-when").replaceChildren("Sent ", when(reply.created_at));
    $("#sent-body").textContent = reply.body;
  }
  drawSources(draft);
}

function drawSources(draft) {
  const sources = [...(draft?.sources ?? [])].sort((a, b) => b.used - a.used);
  $("#sources").replaceChildren(...sources.map((s) =>
    el("details", { open: s.used, className: "source" },
      el("summary", {}, el("strong", {}, s.title), " ",
        el("span", { className: "small" }, `${s.kind === "article" ? "Article" : "Solved ticket"}${s.used ? " · used" : ""}`)),
      el("p", { className: "text" }, s.content.replaceAll("**", "")))));
  $("#no-sources").hidden = sources.length > 0 || selected.status === "new";
  $("#steps").hidden = !draft?.trace.length;
  $("#trace").replaceChildren(...(draft?.trace ?? []).map((step) => el("li", {}, step)));
}

/** Show each [[gap]] under the reply. A click selects it, ready to be replaced. */
function drawGaps() {
  const box = $("#reply"), gaps = [...box.value.matchAll(GAP)];
  $("#gaps").hidden = !gaps.length;
  $("#gap-title").textContent = gaps.length === 1 ? "1 gap to fill before sending" : `${gaps.length} gaps to fill before sending`;
  $("#gap-list").replaceChildren(...gaps.map((gap) => el("li", {},
    el("button", { type: "button", className: "gap", onclick() { box.focus(); box.setSelectionRange(gap.index, gap.index + gap[0].length); } },
      gap[0].slice(2, -2)))));
  $("#send").disabled = box.value.includes("[[") || !box.value.trim();
}

async function act(name, values) {
  const buttons = [$("#send"), $("#reject")];
  buttons.forEach((b) => (b.disabled = true));
  const { error } = await db.rpc(name, { p_ticket_id: selected.id, ...values });
  buttons.forEach((b) => (b.disabled = false));
  if (error) {
    // P0001: a clear message written in our own database functions
    showMessage($("#answer-message"), error.code === "P0001" ? `${error.message}.` : "That didn't work. Please try again.", true);
    drawGaps();
    return false;
  }
  return true;
}

$("#answer").onsubmit = async (event) => {
  event.preventDefault();
  if (await act("send_reply", { p_body: $("#reply").value, p_use_as_example: $("#example").checked })) {
    await open(selected.id);
    load();
  }
};

$("#reject").onclick = async () => {
  if (await act("reject_draft", {})) {
    $("#reply").value = selected.draft.body; // the rejected text must not stay
    await open(selected.id);
    $("#reply").focus();
    load();
  }
};

$("#reply").oninput = drawGaps;
$("#back").onclick = () => document.body.classList.remove("detail-open");
document.querySelectorAll("[name=filter]").forEach((input) => (input.onchange = () => { filter = input.value; drawList(); }));

if (await requireRole("staff")) {
  await load();
  watchTickets(load);
}
