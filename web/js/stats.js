import { $, db, el, requireRole, showMessage, watchTickets } from "./common.js";

const TOPIC = { return_refund: "returns and refunds", "not sorted yet": "not sorted yet" };
const DECISIONS = [
  { key: "approved", label: "Sent as is", className: "good" },
  { key: "edited", label: "Edited, then sent", className: "warning" },
  { key: "rejected", label: "Rejected", className: "critical" },
  { key: "pending", label: "Not decided yet", className: "waiting" },
];

const topicName = (topic) => TOPIC[topic] ?? topic;
const percent = (part, whole) => (whole ? `${Math.round((100 * part) / whole)}%` : "–");

function duration(seconds) {
  if (seconds === null || seconds === undefined) return "–";
  if (seconds < 90) return `${Math.round(seconds)} s`;
  if (seconds < 90 * 60) return `${Math.round(seconds / 60)} min`;
  if (seconds < 48 * 3600) return `${Math.round(seconds / 3600)} h`;
  return `${Math.round(seconds / 86400)} days`;
}

function drawDecisions(stats) {
  const total = DECISIONS.reduce((sum, d) => sum + stats[d.key], 0);
  const parts = DECISIONS.filter((d) => stats[d.key] > 0);
  const summary = parts.map((d) => `${d.label}: ${stats[d.key]}`).join(", ");
  $("#decision-bar").setAttribute("aria-label", total ? summary : "No draft yet");
  $("#decision-bar").replaceChildren(...parts.map((d) => {
    const part = el("span", { className: d.className, title: `${d.label}: ${stats[d.key]} (${percent(stats[d.key], total)})` });
    part.style.flexGrow = stats[d.key]; // set through the style object, which the page's security policy allows
    return part;
  }));
  $("#decision-legend").replaceChildren(...DECISIONS.map((d) =>
    el("li", {}, el("span", { className: `key ${d.className}` }),
      `${d.label} `, el("strong", {}, String(stats[d.key])), el("span", { className: "small" }, ` ${percent(stats[d.key], total)}`))));
}

function drawTopics(topics) {
  $("#topics").replaceChildren(...topics.map((t) => {
    const decided = t.approved + t.edited + t.rejected;
    return el("tr", {},
      el("th", { scope: "row" }, topicName(t.topic)),
      ...[t.tickets, t.drafts, t.handed_off, t.approved, t.edited, t.rejected].map((n) => el("td", {}, String(n))),
      el("td", {}, percent(t.approved, decided)));
  }));
  if (!topics.length) $("#topics").append(el("tr", {}, el("td", { colSpan: 8, className: "small" }, "No ticket in this period.")));
}

function draw(stats) {
  const finished = stats.drafts + stats.handed_off;
  const decided = stats.approved + stats.edited + stats.rejected;
  $("#tickets").textContent = stats.tickets;
  $("#tickets-note").textContent = `${stats.answered} answered, ${stats.tickets - stats.answered} waiting`;
  $("#drafted").textContent = percent(stats.drafts, finished);
  $("#drafted-note").textContent = `${stats.drafts} drafts, ${stats.handed_off} sent straight to a person`;
  $("#as-is").textContent = percent(stats.approved, decided);
  $("#as-is-note").textContent = `${stats.approved} of ${decided} decided drafts`;
  $("#to-draft").textContent = duration(stats.median_seconds_to_draft);
  $("#to-reply").textContent = duration(stats.median_seconds_to_reply);
  $("#learned").textContent = stats.learned;
  drawDecisions(stats);
  drawTopics(stats.topics);
  $("#urgency").replaceChildren(...["high", "normal", "low"].map((u) =>
    el("li", {}, `${u[0].toUpperCase()}${u.slice(1)} `, el("strong", {}, String(stats.urgency[u])))));
  $("#content").hidden = false;
}

async function load() {
  const days = $("#period").value;
  const { data, error } = await db.rpc("ai_stats", { p_days: days ? Number(days) : null });
  if (error) return showMessage($("#message"), "The numbers can't be loaded right now. Please reload the page.", true);
  showMessage($("#message"), "");
  draw(data);
}

if (await requireRole("staff")) {
  $("#period").onchange = load;
  watchTickets(load); // loads now, then after each ticket change
}
