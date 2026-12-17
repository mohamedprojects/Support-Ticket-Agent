import { $, db, goHome, myRole, showMessage } from "./common.js";

const role = await myRole();
if (role) goHome(role);

$("form").onsubmit = async (event) => {
  event.preventDefault();
  const button = $("button");
  button.disabled = true;
  showMessage($("#message"), "Logging in…");
  const { error } = await db.auth.signInWithPassword({ email: $("#email").value, password: $("#password").value });
  if (!error) return goHome(await myRole());
  button.disabled = false;
  const wrong = error.code === "invalid_credentials";
  showMessage($("#message"), wrong ? "Wrong email or password." : "Login isn't possible right now. Please try again.", true);
};
