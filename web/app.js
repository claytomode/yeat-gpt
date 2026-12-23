const log = document.querySelector("#log");
const form = document.querySelector("#composer");
const input = document.querySelector("#message");
const status = document.querySelector("#status");
const session = localStorage.getItem("yeat-session") || crypto.randomUUID();
localStorage.setItem("yeat-session", session);

async function showHealth() {
  try {
    const response = await fetch("/api/health");
    const payload = await response.json();
    status.textContent = payload.model
      ? ""
      : "Lyric search is on. Load a model with serve --adapter to chat.";
  } catch (error) {
    status.textContent = "chat server unavailable";
  }
}

showHealth();

function addBubble(role, text, source) {
  const bubble = document.createElement("article");
  bubble.className = `bubble ${role}${source === "lyrics" ? " lyrics" : ""}`;
  const meta = document.createElement("span");
  meta.className = "meta";
  meta.textContent = role === "user" ? "you" : source === "lyrics" ? "catalog" : "yeat";
  const body = document.createElement("div");
  body.textContent = text;
  bubble.append(meta, body);
  log.append(bubble);
  log.scrollTop = log.scrollHeight;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const message = input.value.trim();
  if (!message) return;
  addBubble("user", message);
  input.value = "";
  status.textContent = "…";
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session, message }),
    });
    const payload = await response.json();
    if (!response.ok) {
      status.textContent = payload.error || "chat failed";
      return;
    }
    addBubble("bot", payload.reply, payload.source);
    status.textContent = "";
  } catch (error) {
    status.textContent = "chat failed";
  }
});

document.querySelector("#reset").addEventListener("click", async () => {
  await fetch("/api/reset", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session }),
  });
  log.replaceChildren();
  await showHealth();
});
