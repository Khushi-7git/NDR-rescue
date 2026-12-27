const form = document.querySelector("#send");
const input = document.querySelector("#text");
const list = document.querySelector("#messages");
const notice = document.querySelector("#notice");
const endpoint = document.querySelector(".chat").dataset.messagesUrl;
let pending = null;

function render(data) {
  list.replaceChildren();
  for (const item of data.messages) {
    const bubble = document.createElement("article");
    bubble.className = "bubble " + item.role;
    const label = document.createElement("small");
    label.textContent = item.role;
    const body = document.createElement("div");
    body.textContent = item.body;
    bubble.append(label, body);
    list.append(bubble);
  }
  list.scrollTop = list.scrollHeight;
  const closed = ["stopped", "resolved", "ended"].includes(data.status);
  input.disabled = closed;
  form.querySelector("button").disabled = closed;
  if (closed) notice.textContent = "This conversation is closed.";
  else if (data.status === "desk") notice.textContent = "Our support team has your message and will reply here.";
}
async function refresh() {
  if (pending) return;
  try {
    const response = await fetch(endpoint);
    if (response.ok) render(await response.json());
  } catch (_) {}
}
form.addEventListener("submit", async event => {
  event.preventDefault();
  if (!input.value.trim() || pending) return;
  pending = {text: input.value, message_id: crypto.randomUUID()};
  await deliver();
});
async function deliver() {
  try {
    const response = await fetch(endpoint, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(pending)});
    if (!response.ok) throw new Error();
    render(await response.json());
    input.value = "";
    notice.textContent = "";
    pending = null;
  } catch (_) {
    notice.textContent = "Message delivery is unconfirmed. Retry with the same message.";
    // Keep the same ID so the server can deduplicate a retry.
    const retry = document.createElement("button");
    retry.textContent = "Retry";
    retry.onclick = () => { retry.remove(); deliver(); };
    notice.append(" ", retry);
  }
}
refresh();
setInterval(refresh, 3000);
