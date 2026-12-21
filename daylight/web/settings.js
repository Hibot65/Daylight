"use strict";
const fields = ["city","timezone","theme","hour_format"];
const form = document.querySelector("#preferences");
const status = document.querySelector("#status");
const button = document.querySelector("#save");
let csrf = "";
async function load() {
  try {
    const response = await fetch("api/settings", {cache:"no-store"});
    if (!response.ok) throw Error("Open settings through Home Assistant.");
    const data = await response.json();
    for (const key of fields) document.getElementById(key).value = data.preferences[key];
    csrf = data.csrf;
    document.documentElement.dataset.theme = data.preferences.theme;
    button.disabled = false;
    status.textContent = "Ready";
  } catch (error) {
    status.textContent = error.message;
  }
}
form.addEventListener("submit", async event => {
  event.preventDefault();
  if (!csrf) return;
  button.disabled = true;
  status.textContent = "Saving…";
  try {
    const values = Object.fromEntries(fields.map(key => [key,document.getElementById(key).value]));
    // Also catch timezone names that the current browser cannot display.
    new Intl.DateTimeFormat("en-US", {timeZone:values.timezone.trim()});
    const response = await fetch("api/settings", {method:"POST",headers:{"Content-Type":"application/json","X-Daylight-CSRF":csrf},body:JSON.stringify(values)});
    const data = await response.json();
    if (!response.ok) throw Error(data.error || "Save failed.");
    for (const key of fields) document.getElementById(key).value = data[key];
    document.documentElement.dataset.theme = data.theme;
    status.textContent = "Saved. Connected displays update within 15 seconds.";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
load();
