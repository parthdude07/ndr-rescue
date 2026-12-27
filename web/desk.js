const $ = (id) => document.getElementById(id);
let cases = [],
  selected = "",
  timeline = false,
  stamp = "",
  busy = false;
const names = {
  open: "Waiting",
  pending: "Writing",
  resolved: "Verified",
  uncertain: "Uncertain",
  review: "Review",
  failed: "Failed",
  closed: "Closed",
  stopped: "Opted out",
};
const reasons = {
  ADDRESS_ISSUE: "Address issue",
  CUSTOMER_NOT_REACHABLE: "Unreachable",
  CUSTOMER_REFUSED: "Refused",
  COD_NOT_READY: "Cash unavailable",
  FUTURE_DELIVERY_REQUESTED: "Future delivery",
};
const languages = {
  en: "English",
  hi: "हिन्दी",
  hinglish: "Hinglish",
  ta: "தமிழ்",
};
const actions = {
  address: "address",
  reattempt: "rebooked",
  rto: "return",
  "payment-mode": "payment requested",
  "opt-out": "opt-out",
};
function node(tag, text, cls = "") {
  const el = document.createElement(tag);
  el.textContent = text;
  el.className = cls;
  return el;
}
async function api(path = "", body) {
  const options = body
    ? {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }
    : {};
  const r = await fetch("/api/ops" + path, options);
  if (!r.ok)
    throw Error(
      r.status === 409
        ? "Check ownership and current consent."
        : "Request failed. Check input or connection.",
    );
  return r.json();
}
const costFields = [$("channelCost"), $("modelCost"), $("cost")];

function spending(contacted, bookings) {
  const cents = costFields.reduce(
    (sum, field) => sum + Math.round(100 * (field.valueAsNumber || 0)),
    0,
  );
  $("cohort").textContent =
    contacted + " contacted · " + bookings + " verified re-attempts across the full queue";
  $("estimate").textContent = "—";
  if (costFields.some((field) => !field.validity.valid) || !Number.isSafeInteger(cents)) {
    $("budget").textContent = "Enter non-negative costs with up to two decimal places.";
    return;
  }
  if (costFields.every((field) => !field.value)) {
    $("budget").textContent = "Enter pilot spend to compare with the ₹10 target.";
    return;
  }
  const total = "₹" + (cents / 100).toFixed(2) + " total";
  if (!bookings) {
    $("budget").textContent = total + " · Waiting for a verified booking";
    return;
  }
  $("estimate").textContent = "₹" + (cents / 100 / bookings).toFixed(2) + " / verified booking";
  const difference = cents - bookings * 1000;
  const comparison = difference === 0
    ? "At the ₹10 threshold"
    : "₹" + (Math.abs(difference) / 100).toFixed(2) +
      (difference > 0 ? " above" : " below") + " the total budget at ₹10 per booking";
  $("budget").textContent = total + " · " + comparison;
}

function metrics() {
  const contacted = cases.filter((c) => c.contacted).length;
  $("contact").textContent = contacted;
  const resolved = cases.filter((x) => x.resolved);
  $("resolved").textContent = resolved.length;
  const count = (action) => cases.filter((x) => x.done.includes(action)).length;
  $("breakdown").textContent = Object.keys(actions)
    .filter((k) => k !== "opt-out")
    .map((k) => count(k) + " " + actions[k])
    .join(" · ");
  $("proxy").textContent = contacted
    ? ((100 * count("reattempt")) / contacted).toFixed(1) + "%"
    : "—";
  spending(contacted, count("reattempt"));
  const times = resolved
    .map((x) => x.resolved - x.created)
    .sort((a, b) => a - b);
  const n = times.length;
  const median =
    (times[Math.floor(n / 2)] + times[Math.floor((n - 1) / 2)]) / 2;
  $("median").textContent = n
    ? median < 60
      ? Math.round(median) + " sec"
      : Math.round(median / 60) + " min"
    : "—";
}
function list() {
  const filtered = cases.filter(
    (c) =>
      ["reason", "lang", "state"].every(
        (k) => !$(k).value || c[k] === $(k).value,
      ) &&
      (!$("review").checked || c.review) &&
      (c.awb + " " + c.brand)
        .toLowerCase()
        .includes($("query").value.trim().toLowerCase()),
  );
  $("total").textContent = filtered.length;
  const rows = $("rows");
  rows.replaceChildren();
  if (!filtered.length)
    rows.append(
      node(
        "p",
        cases.length ? "No matching shipments" : "Waiting for cases",
        "empty",
      ),
    );
  if (!filtered.some((c) => c.id === selected)) selected = filtered[0]?.id;
  $("detail").hidden = !selected;
  for (const c of filtered) {
    const row = node(
      "button",
      "",
      "row" + (selected === c.id ? " active" : ""),
    );
    const title = node("b", c.awb);
    title.append(node("small", c.brand + " · " + languages[c.lang]));
    const status = node("span", "");
    status.append(node("span", names[c.state], c.state + " pill"));
    if (c.owner || c.review || c.confirming)
      status.append(
        node(
          "small",
          c.owner ? "Desk owned" : c.review ? "Review required" : "Confirming",
        ),
      );
    row.append(title, node("span", reasons[c.reason] || c.reason), status);
    row.onclick = () => {
      selected = c.id;
      timeline = false;
      list();
      detail();
      if (innerWidth < 900) $("detail").scrollIntoView();
    };
    rows.append(row);
  }
}
async function detail() {
  if (!selected) return;
  const id = selected;
  const { case: c, events } = await api("/" + id);
  if (id !== selected) return;
  if ($("detail").dataset.id !== id) {
    $("detail").dataset.id = id;
    $("operator").querySelector("textarea").value = "";
    $("feedback").textContent = "";
  }
  $("title").textContent = c.awb;
  $("chat").href = "/chat#" + id + "/" + c.chat;
  $("summary").textContent = [
    c.brand,
    c.city,
    languages[c.lang],
    reasons[c.reason] || c.reason,
  ].join(" · ");
  const permitted = {
    reattempt: "new slot",
    address: "address update",
    "payment-mode": "prepaid request",
    rto: "return",
  };
  $("policy").textContent = [
    "Opening tone: " + c.tone,
    "Languages: " + c.languages.map((code) => languages[code]).join(", "),
    "Allowed changes: " + (c.allowed.map((key) => permitted[key]).join(", ") || "none"),
    "STOP always applies.",
  ].join(" · ");
  $("take").hidden =
    c.owner || c.stopped || ["closed", "pending"].includes(c.state);
  $("operator").hidden = !c.owner || c.stopped || c.state === "closed";
  $("apply").hidden = !c.approved?.length;
  $("write").textContent = [
    c.owner ? "Desk owned" : "",
    names[c.state],
    ...c.done.map((x) => "✓ " + actions[x]),
  ]
    .filter(Boolean)
    .join(" · ");
  for (const t of ["timeline", "messages"])
    $(t).classList.toggle("selected", timeline === (t === "timeline"));
  const version = [id, timeline, events.at(-1).seq].join();
  if (version === stamp) return;
  stamp = version;
  const area = $("events");
  area.replaceChildren();
  for (const e of events) {
    const time = new Date(e.at * 1000).toLocaleString("en-IN", {
      timeZone: "Asia/Kolkata",
      day: "numeric",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
    if (
      !timeline &&
      ![
        "Opening",
        "Customer",
        "Reminder",
        "Agent",
        "Operator",
        "Operator proposal",
        "Operator outcome",
      ].includes(e.kind)
    )
      continue;
    const line = node(
      "div",
      "",
      timeline ? "event" : e.kind === "Customer" ? "mine bubble" : "bubble",
    );
    line.append(
      node("small", e.kind + " · " + time),
      document.createTextNode(timeline && e.text ? "Message in chat" : e.text),
    );
    area.append(line);
  }
  area.scrollTop = area.scrollHeight;
}
async function refresh() {
  try {
    const data = await api();
    cases = data.cases;
    $("alerts").hidden = !data.alerts.length;
    $("alerts").querySelector("ul").replaceChildren(
      ...data.alerts.map((a) =>
        node("li", a.state + " · TMS operation " + a.reference + "-" + a.step),
      ),
    );
    $("source").hidden = data.demo;
    $("seed").hidden = !data.demo;
    $("sync").textContent = "● Live · " + new Date().toLocaleTimeString();
    for (const k of ["reason", "state", "lang"]) {
      const choices = { reason: reasons, state: names, lang: languages }[k];
      for (const value of new Set(cases.map((x) => x[k]))) {
        if (!Array.from($(k).options).some((o) => o.value === value))
          $(k).add(new Option(choices[value] || value, value));
      }
    }
    metrics();
    list();
    await detail();
  } catch {
    $("sync").textContent = "Offline · retrying";
  }
}
async function act(action, text = "-") {
  if (busy || (action !== "seed" && selected !== $("detail").dataset.id)) return;
  busy = true;
  try {
    await api(action === "seed" ? "/seed" : "/" + selected + "/" + action, {
      text,
    });
    $("feedback").textContent = "";
    $("operator").querySelector("textarea").value = "";
    await refresh();
  } catch (e) {
    $("feedback").textContent = e.message;
  } finally {
    busy = false;
  }
}
for (const field of costFields) field.oninput = metrics;
$("seed").onclick = () => act("seed");
$("take").onclick = () => act("take");
$("operator").onsubmit = (e) => {
  e.preventDefault();
  const action = e.submitter.value;
  const text = e.target.querySelector("textarea").value.trim();
  if (text || action === "apply") act(action, text || "-");
};
$("messages").onclick = () => {
  timeline = false;
  detail();
};
$("timeline").onclick = () => {
  timeline = true;
  detail();
};
for (const filter of document.querySelectorAll(".filters input,select,#review"))
  filter.oninput = () => {
    list();
    detail();
  };
refresh();
setInterval(refresh, 4000);
