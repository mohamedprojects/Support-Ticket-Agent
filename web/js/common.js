import { SUPABASE_KEY, SUPABASE_URL } from "./config.js";

export const db = window.supabase.createClient(SUPABASE_URL, SUPABASE_KEY);
const HOME = { customer: "customer.html", staff: "staff.html" };

export const $ = (selector) => document.querySelector(selector);

/** Create an element. Text is always added as text, never as HTML, so a ticket can't run code here. */
export function el(tag, properties = {}, ...children) {
  const { dataset, ...rest } = properties;
  const node = Object.assign(document.createElement(tag), rest);
  Object.assign(node.dataset, dataset);
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
}

export async function myRole() {
  const { data } = await db.auth.getSession();
  if (!data.session) return null;
  const { data: profile } = await db.from("profile").select("role").eq("id", data.session.user.id).single();
  return profile?.role ?? null;
}

export const goHome = (role) => location.replace(HOME[role] ?? "index.html");

/** Only for comfort: the real protection is in the database. */
export async function requireRole(role) {
  const mine = await myRole();
  if (mine !== role) {
    goHome(mine);
    return false;
  }
  $("#logout").onclick = () => db.auth.signOut();
  db.auth.onAuthStateChange((event) => event === "SIGNED_OUT" && goHome(null));
  document.body.hidden = false;
  return true;
}

/** Calls reload after each ticket change, and after each (re)connection, so nothing is missed. */
export function watchTickets(reload) {
  let timer;
  const soon = () => {
    clearTimeout(timer);
    timer = setTimeout(reload, 150); // several changes at once need only one reload
  };
  db.channel("tickets")
    .on("postgres_changes", { event: "*", schema: "public", table: "ticket" }, soon)
    .subscribe((status) => {
      $("#offline").hidden = status === "SUBSCRIBED";
      if (status === "SUBSCRIBED") soon();
    });
}

export function showMessage(node, text, isError = false) {
  node.textContent = text;
  node.classList.toggle("error", isError);
}

const time = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
export const when = (date) => el("time", { dateTime: date }, time.format(new Date(date)));
