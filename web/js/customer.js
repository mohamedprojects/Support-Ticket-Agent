import { $, db, el, requireRole, showMessage, watchTickets, when } from "./common.js";

function card(ticket) {
  const { reply } = ticket;
  return el("article", { className: "card" },
    el("header", {},
      el("h3", {}, ticket.subject),
      el("span", { className: reply ? "tag done" : "tag" }, reply ? "Answered" : "Waiting for a reply")),
    el("p", { className: "small" }, `Ticket ${ticket.id} · `, when(ticket.created_at)),
    el("p", { className: "text" }, ticket.body),
    reply && el("div", { className: "reply" },
      el("p", { className: "small" }, "Our reply · ", when(reply.created_at)),
      el("p", { className: "text" }, reply.body)));
}

async function load() {
  const { data, error } = await db.from("ticket")
    .select("id, subject, body, created_at, reply(body, created_at)")
    .order("id", { ascending: false });
  if (error) return showMessage($("#list-message"), "Your tickets can't be loaded right now. Please reload the page.", true);
  showMessage($("#list-message"), data.length ? "" : "You haven't sent a ticket yet.");
  $("#tickets").replaceChildren(...data.map(card));
}

$("form").onsubmit = async (event) => {
  event.preventDefault();
  const form = event.target, button = form.querySelector("button");
  button.disabled = true;
  const { error } = await db.from("ticket").insert({ subject: $("#subject").value.trim(), body: $("#body").value.trim() });
  button.disabled = false;
  if (error) {
    // 23514: the database refused the length, for example a message made of spaces
    const text = error.code === "23514" ? "Please write a subject and a message of at least 10 characters."
      : "Your ticket wasn't sent. Please try again.";
    return showMessage($("#form-message"), text, true);
  }
  form.reset();
  showMessage($("#form-message"), "Ticket sent. Our reply will appear on this page.");
  load();
};

if (await requireRole("customer")) {
  await load();
  watchTickets(load);
}
