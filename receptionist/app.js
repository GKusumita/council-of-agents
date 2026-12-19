"use strict";
const $ = id => document.getElementById(id);
const endpoint = "/api/receptionist";
let model, current, sending = false, pendingEvent, reportSequence = 0;

function element(tag, value, css) {
  const item = document.createElement(tag);
  if (value != null) item.textContent = String(value);
  if (css) item.className = css;
  return item;
}
function action(label, fn, css) {
  const btn = element("button", label, css);
  btn.type = "button";
  btn.addEventListener("click", fn);
  return btn;
}
function error(err) { $("error").textContent = err.message; }
function time(at) {
  return new Date(at).toLocaleTimeString("en-IN", {timeZone:"Asia/Kolkata", hour:"2-digit", minute:"2-digit"});
}
async function request(path, body) {
  const response = await fetch(endpoint + path, body ? {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)
  } : {cache:"no-store"});
  const result = await response.json();
  if (!response.ok) throw Error(result.error || result.detail?.[0]?.msg || "Unable to update the simulator.");
  return result;
}
function switchTab(id) {
  for (const btn of document.querySelectorAll("[data-tab]")) {
    const active = btn.dataset.tab === id;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-current", active ? "page" : "false");
    $(btn.dataset.tab).hidden = !active;
  }
  $("error").textContent = "";
  if (id === "desk") $("chat").scrollTop = $("chat").scrollHeight;
  if (id === "reports") showReport().catch(error);
}
document.querySelectorAll("[data-tab]").forEach(btn => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));

async function send(payload) {
  if (sending) return;
  sending = true;
  $("error").textContent = "";
  const key = JSON.stringify(payload);
  if (pendingEvent?.key !== key) pendingEvent = {key, id:crypto.randomUUID()};
  document.querySelectorAll("form button").forEach(btn => btn.disabled = true);
  try {
    const result = await request("/events", {...payload, event_id:pendingEvent.id});
    current = result.lead_id;
    await refresh();
    pendingEvent = null;
    $("reply").value = "";
    if (payload.kind !== "resolve") {
      if (window.innerWidth < 920 && payload.kind === "call")
        document.querySelector(".thread").scrollIntoView({block:"start"});
      $("reply").focus({preventScroll:true});
    }
  } catch (err) { error(err); }
  finally {
    sending = false;
    document.querySelectorAll("form button").forEach(btn => btn.disabled = false);
    $("send").disabled = !current;
  }
}
$("call-form").addEventListener("submit", event => {
  event.preventDefault();
  send({kind:"call", phone:$("phone").value, outcome:"missed", direction:"incoming"});
});
$("message-form").addEventListener("submit", event => {
  event.preventDefault();
  if (current) send({kind:"message", lead_id:current, text:$("reply").value.trim()});
});
function openChat(id) {
  current = id;
  $("reply").value = "";
  switchTab("desk");
  showDesk();
  if (window.innerWidth < 920) document.querySelector(".thread").scrollIntoView({block:"start"});
}
function showDesk() {
  const leads = model.conversations;
  const lead = leads.find(item => item.id === current);
  $("total").textContent = leads.length;
  $("contacts").replaceChildren(...leads.map(item => {
    const b = action("", () => openChat(item.id), "person" + (item === lead ? " selected" : ""));
    b.append(element("strong", item.name || item.phone), element("small", item.time + " · " + item.status));
    return b;
  }));
  if (!leads.length) $("contacts").append(element("p", "Missed calls will appear here.", "empty"));
  $("chat").replaceChildren();
  $("info").replaceChildren();
  $("suggestions").replaceChildren();
  $("handoff").replaceChildren();
  $("send").disabled = $("reply").disabled = !lead;
  const name = lead?.name || lead?.phone;
  $("initials").textContent = name ? (lead.name ? name[0].toUpperCase() : name.slice(-2)) : "M";
  $("contact").textContent = name || "Customer preview";
  $("chat-state").textContent = lead ? lead.phone + " · " + lead.status : "WhatsApp simulation";
  if (!lead) {
    const empty = element("div", null, "welcome");
    empty.append(element("div", "01", "step"), element("h2","Start with a missed call"),
      element("p","Simulate a missed call, then reply as the customer. Try asking about prices or requesting a callback."));
    $("chat").append(empty);
  } else {
    $("chat").append(element("small","Missed voice call · " + lead.time + " IST","call-stamp"));
    for (const m of lead.messages) {
      const bubble = element("div", null, "bubble " + m.sender);
      bubble.append(element("span", m.text), element("small",
        (m.topic ? "Playbook · " + m.topic : {customer:"Customer", owner:"Owner", receptionist:"Receptionist"}[m.sender]) +
        " · " + time(m.at)));
      $("chat").append(bubble);
    }
    const quick = {"Awaiting name":["Nisha","Kiran","What are your hours?"],
      "Awaiting request":model.playbook.service_suggestions,
      "Owner needed":["Tomorrow after 3 pm","Please call me"]};
    for (const text of quick[lead.status] || model.playbook.question_suggestions) {
      $("suggestions").append(action(text, () => send({kind:"message", lead_id:lead.id, text}), "chip"));
    }
    $("chat").scrollTop = $("chat").scrollHeight;
  }
  for (const [k,v] of Object.entries({"Customer":lead?.name,"Phone":lead?.phone,"Service":lead?.need,
                                       "Status":lead?.status,"Call date":lead?.day})) {
    $("info").append(element("dt", k), element("dd", v || "—"));
  }
  $("handoff").append(element("p",lead?.question || "Questions outside the playbook go to the owner inbox.","sub"));
  if (lead?.resolution) $("handoff").append(element("p",lead.resolution,"resolution"));
  if (lead?.alerts.length) $("handoff").append(action("Open owner inbox →", () => switchTab("owner"), "link"));
}
function showOwner() {
  const alerts = model.conversations.flatMap(lead => lead.alerts.map(alert => ({lead, alert})));
  alerts.sort((a,b) => Number(!!a.alert.resolution) - Number(!!b.alert.resolution) || b.alert.at.localeCompare(a.alert.at));
  $("pending").textContent = alerts.filter(a => !a.alert.resolution).length;
  $("alerts").replaceChildren(...alerts.map(({lead, alert}) => {
    const card = element("article", null, "panel padded");
    card.append(element("span", alert.resolution ? "Resolved" : "Needs a reply", "badge " + (alert.resolution ? "green" : "amber")),
      element("h3", (lead.name || "New caller") + " · " + lead.phone),
      element("small", lead.day + " · " + time(alert.at) + " · " + (lead.need || "Service pending")));
    for (const line of [alert.question,...alert.updates]) card.append(element("p",line,"question"));
    if (alert.resolution) card.append(element("p",alert.resolution,"resolution"));
    else {
      const form = element("form", null, "row");
      const input = element("input");
      input.placeholder = "Reply as the owner";
      input.setAttribute("aria-label", "Owner reply for " + lead.phone);
      input.maxLength = 500;
      input.required = true;
      form.append(input, element("button","Reply & resolve","primary"));
      form.addEventListener("submit", e => {
        e.preventDefault();
        send({kind:"resolve", lead_id:lead.id, text:input.value.trim()});
      });
      card.append(form);
    }
    card.append(action("View conversation →", () => openChat(lead.id), "link"));
    return card;
  }));
  if (!alerts.length) $("alerts").append(element("p","No handoffs yet. Ask for a callback in a conversation to try this step.","panel empty"));
}
async function showReport() {
  const day = $("day").value;
  const seq = ++reportSequence;
  $("download").removeAttribute("href");
  if (!day) return;
  const data = await request("/reports/" + day);
  if (seq !== reportSequence) return;
  $("download").href = endpoint + "/reports/" + day + ".pdf";
  $("totals").replaceChildren(...["calls","qualified","escalated","resolved"].map((metric,i) => {
    const item = element("div", null, "panel padded");
    item.append(element("small",["Missed calls","Qualified","Sent to owner","Resolved"][i]),element("strong",data[metric]));
    return item;
  }));
  $("no-calls").hidden = data.rows.length > 0;
  $("day-rows").replaceChildren(...data.rows.map(row => {
    const tr = element("tr");
    for (const value of [row.time, [row.name,row.phone].filter(Boolean).join(" · "), row.need, row.question, row.resolution, row.status])
      tr.append(element("td",value || "—"));
    return tr;
  }));
}
$("day").addEventListener("change", () => showReport().catch(error));
async function refresh() {
  model = await request("");
  current = current || model.conversations[0]?.id;
  $("business").textContent = model.playbook.business;
  if (!$("day").value) $("day").value = model.today;
  $("answers").replaceChildren(...model.playbook.faqs.map(item => {
    const card = element("article", null, "panel padded");
    card.append(element("h3",item.topic),element("p",item.answer));
    return card;
  }));
  showDesk();
  showOwner();
}
refresh().catch(error);
