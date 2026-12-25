const [id, secret] = location.hash.slice(1).split("/");
const path = "/api/chat/" + encodeURIComponent(id);
const events = document.querySelector("#events");
const form = document.querySelector("form");
const info = document.querySelector("#info");
const input = form.querySelector("textarea");
let last = 0;
async function refresh() {
  try {
    const response = await fetch(path, { headers: { "X-Chat": secret } });
    if (!response.ok) throw Error();
    const { messages, closed } = await response.json();
    for (const m of messages) {
      if (m.seq <= last) continue;
      const bubble = document.createElement("div");
      bubble.className = m.kind === "Customer" ? "mine bubble" : "bubble";
      bubble.textContent = m.text;
      const stamp = document.createElement("small");
      stamp.textContent = new Date(m.at * 1000).toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
      });
      bubble.append(stamp);
      events.append(bubble);
      events.scrollTop = events.scrollHeight;
      last = m.seq;
    }
    form.hidden = closed;
    if (closed) info.textContent = "Chat closed";
  } catch {
    info.textContent = "Unable to open chat. Check the link or connection.";
  }
}
form.onsubmit = async (e) => {
  e.preventDefault();
  if (!input.value.trim() || input.disabled) return;
  input.disabled = true;
  info.textContent = "Sending…";
  try {
    const result = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Chat": secret },
      body: JSON.stringify({ text: input.value }),
    });
    if (!result.ok) throw Error();
    input.value = "";
    info.textContent = "";
    await refresh();
  } catch {
    info.textContent = "Check the thread before sending again.";
  }
  input.disabled = false;
  input.focus();
};
input.onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    form.requestSubmit();
  }
};
refresh();
setInterval(refresh, 2000);
