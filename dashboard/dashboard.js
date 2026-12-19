"use strict";
const byId = id => document.getElementById(id);
function node(tag, text, cls) {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = String(text ?? "");
  if (cls) e.className = cls;
  return e;
}
async function api(path, payload) {
  const response = await fetch(path, payload === undefined ? {} : {
    method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(payload)
  });
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || response.statusText);
  return value;
}
function button(text, action, css = "") {
  const e = node("button", text, css); e.type = "button";
  e.addEventListener("click", () => Promise.resolve().then(action).catch(showError));
  return e;
}
function showError(error) { byId("project-notice").textContent = error.message || String(error); }
let ideaProject = null, ideaOperation = null, projectSubmitting = false;
function newOperationId() {
  if (typeof globalThis.crypto?.randomUUID === "function") return globalThis.crypto.randomUUID();
  // Embedded HTTP previews may omit randomUUID. This is a deduplication ID,
  // not a credential; opening a form must not depend on secure-context APIs.
  const values = new Uint32Array(4);
  if (typeof globalThis.crypto?.getRandomValues === "function") globalThis.crypto.getRandomValues(values);
  else for (let i = 0; i < values.length; i++) values[i] = Math.floor(Math.random() * 0x100000000);
  return "op-" + Date.now().toString(36) + "-" + Array.from(values, v => v.toString(16).padStart(8, "0")).join("");
}
function openProjectIdea(project = null) {
  ideaProject = project;
  ideaOperation = newOperationId();
  byId("project-form").reset();
  byId("project-dialog-title").textContent = project ? "Explain idea to Manager" : "New project";
  byId("project-name").value = project?.name || "";
  byId("project-name").readOnly = Boolean(project);
  byId("project-client").value = project?.client || "Founder";
  byId("project-client").readOnly = Boolean(project);
  byId("project-idea").value = project?.requirements || "";
  byId("project-save").hidden = Boolean(project);
  byId("project-send").textContent = project ? "Send to Manager" : "Create & send to Manager";
  byId("project-form-error").textContent = "";
  byId("project-dialog").showModal();
  byId(project ? "project-idea" : "project-name").focus();
}
byId("new-project").addEventListener("click", () => openProjectIdea());
byId("project-cancel").addEventListener("click", () => byId("project-dialog").close());
byId("project-dialog").addEventListener("cancel", e => { if (projectSubmitting) e.preventDefault(); });
byId("project-form").addEventListener("submit", async e => {
  e.preventDefault();
  if (projectSubmitting) return;
  const send = e.submitter?.value === "send";
  const idea = byId("project-idea").value.trim();
  if (!idea) { byId("project-form-error").textContent = "Describe your project idea first."; return; }
  projectSubmitting = true;
  const controls = [...byId("project-form").querySelectorAll("input, textarea, select, button")];
  controls.forEach(c => { c.disabled = true; });
  byId("project-form-error").textContent = "";
  try {
    if (!ideaProject) {
      ideaProject = await api("/api/projects", {name:byId("project-name").value.trim(),
        client:byId("project-client").value.trim() || "Founder", requirements:idea});
      // Retain the saved identity if handoff fails, so retry cannot recreate it.
      byId("project-name").readOnly = true;
      byId("project-client").readOnly = true;
      byId("project-save").hidden = true;
      byId("project-send").textContent = "Send to Manager";
    }
    if (send) {
      await api("/api/jobs", {project:ideaProject.id, brief:idea, operation_id:ideaOperation, mode:byId("project-mode").value});
      byId("project-notice").textContent = '“' + ideaProject.name + '” queued for the Manager. Follow progress in Runs.';
      showTab("runs");
    } else {
      byId("project-notice").textContent = '“' + ideaProject.name + '” created. Use “Explain idea to Manager” when ready.';
      showTab("projects");
    }
    byId("project-dialog").close();
    await refresh();
  } catch (error) {
    byId("project-form-error").textContent = (ideaProject ? "Project saved; Manager handoff failed. Retry sending. " : "") + error.message;
  } finally {
    projectSubmitting = false;
    controls.forEach(c => { c.disabled = false; });
  }
});
async function moveTask(taskId, column) {
  await api("/api/kanban/move", {task_id:taskId, column});
  await refresh();
}
const phases = ["created","briefed","development","verification","qa","operations","review","done"];
const names = new Map();
const tabButtons = document.querySelectorAll("[data-tab]");
const dateFormat = new Intl.DateTimeFormat("en-IN", {day:"numeric",month:"short",hour:"numeric",minute:"2-digit"});
const when = t => t && !Number.isNaN(Date.parse(t)) ? dateFormat.format(new Date(t)) : "";
const money = cost => "$" + cost.toFixed(4);
function showTab(tab) {
  for (const btn of tabButtons) {
    const active = btn.dataset.tab === tab;
    byId("tab-" + btn.dataset.tab).hidden = !active;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-current",active?"page":"false");
  }
}
tabButtons.forEach(btn => btn.addEventListener("click", () => showTab(btn.dataset.tab)));
byId("view-messages").onclick = () => showTab("activity");
byId("work-date").textContent = new Date().toLocaleDateString("en-IN",{weekday:"long", day:"numeric", month:"long", year:"numeric"});
function row(...children) {
  const e = node("div",undefined,"row between");
  e.append(...children);
  return e;
}
function badge(text) {
  const color = ["done","running","accepted"].includes(text) ? "green" : ["blocked","failed","review"].includes(text) ? "amber" : "";
  return node("span",text,"badge " + color);
}
function link(label, url, css="download") {
  const a = node("a",label,css);
  a.href = url;
  return a;
}
function detail(title,...children) {
  byId("detail-title").textContent = title;
  byId("detail-body").replaceChildren(...children);
  byId("detail").showModal();
}
byId("close-detail").onclick = () => byId("detail").close();
byId("open-chat").onclick = () => byId("assistant").showModal();
byId("close-chat").onclick = () => byId("assistant").close();
byId("ask").onsubmit = async e => {
  e.preventDefault();
  const input=byId("chat-message"), message=input.value.trim();
  if (!message || input.disabled) return;
  const log=byId("exchange");
  log.append(node("p",message,"founder"));
  input.disabled=true;
  try {
    const result = await api("/api/chat",{agent:"chief-of-staff",message});
    log.append(node("p",result.message || JSON.stringify(result,null,2)));
    input.value="";
    await refresh();
  } catch(err) { log.append(node("p",err.message,"warn")); }
  finally { input.disabled=false; input.focus(); log.scrollTop=log.scrollHeight; }
};
byId("add-task").onclick = async () => {
  const title=prompt("Task title");
  if (title?.trim()) {
    try {await api("/api/kanban/add",{title:title.trim()});await refresh();}
    catch(err) {showError(err);}
  }
};
function renderBoard(data) {
  const columns = Object.entries(data.columns).map(([name,tasks]) => {
    const col = node("div",undefined,"kanban-col");
    col.append(row(node("h3",name.replaceAll("-"," ")),node("span",tasks.length,"count")));
    col.addEventListener("dragover", e => e.preventDefault());
    col.addEventListener("drop", e => {
      e.preventDefault();
      const id=e.dataTransfer.getData("text/plain");
      if (id) moveTask(id,name).catch(showError);
    });
    for (const t of tasks) {
      const card=node("div",undefined,"task-card");
      card.append(node("strong",t.title,"title"),node("small",[t.project,t.priority,t.assigned_to].filter(Boolean).join(" · ")));
      if (t.job_id) {
        card.append(button("View run · " + t.run_state,() => viewRun(t.job_id),"link"));
      } else {
        card.draggable=true;
        card.ondragstart=e=>e.dataTransfer.setData("text/plain",t.id);
        const select=node("select");
        select.setAttribute("aria-label","Move " + t.title);
        for (const key in data.columns) select.add(new Option(key,key,false,key===name));
        select.onchange=()=>moveTask(t.id,select.value).catch(err=>{select.value=name;showError(err);});
        card.append(select);
      }
      col.append(card);
    }
    return col;
  });
  byId("kanban-board").replaceChildren(...columns);
}
function viewRun(id) {
  showTab("runs");
  document.getElementById("job-"+id)?.scrollIntoView({block:"center"});
}
function renderProjects(projects) {
  byId("project-count").textContent = projects.length;
  const active = projects.filter(p=>p.status!=="done").length;
  byId("project-summary").textContent = active + " active · " + (projects.length-active) + " complete";
  const cards = projects.slice().reverse().map(p => {
    const card=node("article",undefined,"panel padded");
    const title=node("div",undefined,"row");
    const copy=node("div");
    copy.append(button(p.name, async () => {
      const record=await api("/api/projects/"+p.id);
      const notes=[...record.decisions,...record.lessons_learned].map(n=>node("p",
        [n.agent, n.decision || n.lesson || JSON.stringify(n), n.reasoning].filter(Boolean).join(" · ")));
      detail(p.name,node("p",p.client+" · "+p.status),node("p",p.requirements || "No requirements recorded."),
             node("h3","Decisions and lessons"),...(notes.length?notes:[node("p","No notes recorded yet.","sub")]));
    },"link project-title"),node("small",p.client+(p.deadline?" · Due "+p.deadline:"")));
    title.append(node("div",p.name[0].toUpperCase(),"project-icon"),copy);
    card.append(row(title,badge(p.status)), node("p",p.requirements||"Ready for a project brief.","brief excerpt"));
    const progress=node("div",undefined,"progress");
    const phase=phases.indexOf(p.phase);
    phases.forEach((s,i)=>{const mark=node("span",undefined,i<=phase?"filled":"");mark.title=s;progress.append(mark);});
    card.append(progress,row(node("small","Phase " + (phase+1) + " of 8 · " + p.phase),node("small",p.current_job_id?"Updated "+when(p.updated_at):"Created "+when(p.created_at))));
    const actions=node("div",undefined,"actions");
    if (p.name==="demo") actions.append(link("Open receptionist demo ↗","/receptionist","primary"));
    actions.append(button("Explain idea to Manager",()=>openProjectIdea(p),p.name==="demo"?"":"primary"));
    if (p.current_job_id) actions.append(button("View run",()=>viewRun(p.current_job_id)));
    card.append(actions);
    return card;
  });
  if (!cards.length) {
    const empty=node("div",undefined,"panel empty");
    empty.append(node("h3","Create your first project"),node("p","Save a brief, then choose when to send it to the Manager.","sub"),
                 button("+ New project",()=>openProjectIdea(),"link"));
    cards.push(empty);
  }
  byId("home-projects-grid").replaceChildren(...cards);
}
function panel(title, items, empty) {
  const card=node("section",undefined,"panel");
  const head=row(node("h2",title),node("span",items.length,"count"));
  head.className="panel-head";
  card.append(head,...(items.length?items:[node("p",empty,"empty")]));
  return card;
}
async function readMessage(id) {
  const m=await api("/api/messages/"+encodeURIComponent(id));
  detail(m.from + " → " + m.to,node("small",when(m.timestamp)+" · "+m.type),node("pre",JSON.stringify(m.content,null,2)));
  await api("/api/messages/"+encodeURIComponent(id)+"/mark-read",{});
  await refresh();
}
function renderDaily(summary,messages) {
  const activity = new Map(messages.map(m=>[m.id,m]));
  const today=summary.today.map(t=>{
    const item=node("div",undefined,"daily-item");
    item.append(button(t.title,()=>t.job_id?viewRun(t.job_id):showTab("kanban"),"link"),
                node("small",[t.project,t.priority,t.run_state||t.column].filter(Boolean).join(" · ")));
    return item;
  });
  const blockers=summary.blockers.map(b=>{
    const item=node("div",undefined,"daily-item");
    const original=activity.get(b.message_id);
    const legacy=original?.legacy_delivery==="not-replayed";
    const text=original?.content;
    const preview=legacy && (text?.message || text?.from_founder || text?.requirements);
    if (legacy) item.append(node("small","Imported for review · " + original.from));
    item.append(node("p",preview ? String(preview).slice(0,150) : b.message),
                node("small",[names.get(b.project_id),when(original?.timestamp || b.created_at)].filter(Boolean).join(" · ")));
    const actions=node("div",undefined,"row");
    if (b.message_id) actions.append(button("Read message",()=>readMessage(b.message_id),"link"));
    if (b.job_id) actions.append(button("View run",()=>viewRun(b.job_id),"link"));
    actions.append(button("Resolve",async()=>{
      const note=prompt("Resolution note");
      if (note?.trim()) {await api("/api/blockers/"+encodeURIComponent(b.id)+"/resolve",{note});await refresh();}
    },"link"));
    item.append(actions);
    return item;
  });
  const approvals=summary.approvals.map(a=>{
    const item=node("div",undefined,"daily-item");
    if (a.job_id) item.append(button("Review "+names.get(a.project_id)+" →",()=>viewRun(a.job_id),"link"));
    else {
      item.append(node("p",JSON.stringify(a.content)));
      for (const decision of ["accepted","rejected"]) item.append(button(decision,async()=>{
        const note=prompt("Decision note");
        if (note) {await api("/api/approvals/"+encodeURIComponent(a.id)+"/resolve",{decision,note});await refresh();}
      }));
    }
    return item;
  });
  const cards=[panel("Today",today,"No outstanding tasks."),panel("Open blockers",blockers,"No open blockers.")];
  if (approvals.length) cards.unshift(panel("Needs your review",approvals,""));
  const usage=summary.usage;
  const spend=node("section",undefined,"panel padded");
  spend.append(row(node("h3","Monthly budget"),node("strong",money(usage.committed_cost)+" / $"+usage.budget)),node("small","Includes pending charges · $2 per task"));
  byId("daily-grid").replaceChildren(...cards,spend);
}
function renderMessages(messages) {
  function entry(m) {
    const copy=node("div");
    copy.append(node("strong",m.from+" → "+m.to),node("small",[names.get(m.project_id),m.type,m.phase,when(m.timestamp)].filter(Boolean).join(" · ")));
    const item=row(copy,button(m.founder_read?"View":"Read",()=>readMessage(m.id),"link"));
    item.className+=" message"+(!m.founder_read && !m.processed?" unread":"");
    return item;
  }
  const latest=messages.slice().reverse();
  for (const [id,limit] of [["latest",4],["activity-log",200]]) {
    byId(id).replaceChildren(...(latest.length?latest.slice(0,limit).map(entry):[node("p","No agent activity yet.","empty")]));
  }
  byId("unread").textContent=messages.filter(m=>!m.founder_read&&!m.processed).length+" unread in recent activity";
}
function renderJobs(jobs) {
  const list=byId("run-list");
  const open=new Set([...list.querySelectorAll("details[open]")].map(d=>d.parentNode.id));
  byId("run-count").textContent=jobs.length;
  const cards=jobs.map(job=>{
    const card=node("article",undefined,"panel padded run");
    card.id="job-"+job.id;
    const base="/api/jobs/"+job.id;
    const action=async (name,data={})=>{await api(base+"/"+name,data);await refresh();};
    card.append(row(node("strong",names.get(job.project_id)||job.project_id),badge(job.state)),
                node("small",when(job.created)+" · "+(job.payload.mode==="council"?"Full Council":"Standard")+" · "+job.id.slice(0,8)),
                node("h3",job.payload.brief),
                node("small",money(job.committed_cost)+" / $"+job.budget+" · "+job.metrics.calls+" model calls · "+job.attempts+" attempts"));
    if (job.result?.error) card.append(node("p",job.result.error,"warn"));
    if (job.result?.reports) {
      for (const [role,report] of Object.entries(job.result.reports)) {
        card.append(node("p",role.replace("_"," ")+" · "+(report.passed?"Passed":"Failed")+" · "+
          (report.rationale || (role==="tests" ? (report.successes ?? "")+" tests passed" : report.findings?.join(" ") || "No findings")),"sub"));
      }
    }
    const evidence=node("details");
    evidence.open=open.has(card.id);
    const showEvidence=()=>{if (evidence.open && !evidence.querySelector("pre")) evidence.append(node("pre",JSON.stringify(job,null,2)));};
    evidence.append(node("summary","Evidence and cost ledger"));
    evidence.ontoggle=showEvidence;
    showEvidence();
    card.append(evidence);
    const actions=node("div",undefined,"actions");
    if (["review","done"].includes(job.state)) actions.append(link("Download files",base+"/download"));
    if (job.state==="done" && job.result?.patch_sha256 && names.has(job.project_id)) {
      actions.append(button("Continue from these files",()=>{
        byId("run-project").value=job.project_id;
        renderSources(job.id);
        runOperation=null;
        byId("run-brief").focus();
      }));
    }
    if (job.state==="review") {
      actions.append(button("Accept deliverable",()=>{if(confirm("Record acceptance? Files stay separate and nothing is deployed."))return action("accept");},"primary"),
        button("Request revision",()=>{const brief=prompt("Revision brief · same $2 task budget");if (brief)return action("revise",{brief});}));
    }
    if (["queued","running","review","blocked"].includes(job.state)) actions.append(button("Cancel",()=>{if(confirm("Cancel this run?"))return action("cancel");}));
    if (job.metrics.can_resume) actions.append(button("Resume with remaining budget",()=>action("resume")));
    card.append(actions);
    return card;
  });
  list.replaceChildren(...(cards.length?cards:[node("p","No project runs yet. Submit a task to track tests, reviews and costs here.","panel empty")]));
}
let runOperation=null, acceptedRuns=[];
function renderSources(selected="") {
  const project=byId("run-project").value;
  const choices=acceptedRuns.filter(j=>j.project_id===project).map(j=>
    new Option("Accepted · "+j.id.slice(0,8)+" · "+j.payload.brief.slice(0,50),j.id));
  const select=byId("run-source");
  select.replaceChildren(new Option("Original project workspace",""),...choices,
                         new Option("Isolated copy of Council","council"));
  if ([...select.options].some(o=>o.value===selected)) select.value=selected;
}
byId("run-project").onchange=()=>renderSources();
byId("run-form").addEventListener("input",()=>{runOperation=null;});
byId("run-form").onsubmit=async event=>{
  event.preventDefault();
  if (byId("run-submit").disabled) return;
  const source=byId("run-source").value;
  const data={project:byId("run-project").value,brief:byId("run-brief").value.trim(),
    mode:byId("run-mode").value,operation_id:runOperation ||= newOperationId()};
  if (source==="council") data.source=source;
  else if (source) data.base_job_id=source;
  byId("run-submit").disabled=true;
  try {
    await api("/api/jobs",data);
    byId("run-brief").value="";
    byId("run-source").value="";
    runOperation=null;
    byId("project-notice").textContent="";
    await refresh();
  } catch(error){showError(error);}
  finally {byId("run-submit").disabled=false;}
};
let refreshing=false, refreshAgain=false;
async function refresh() {
  if(refreshing){refreshAgain=true;return;}
  refreshing=true;
  try {
    const [board,projects,summary,messages,allJobs] = await Promise.all([
      api("/api/kanban"),api("/api/projects"),api("/api/daily-summary"),api("/api/messages"),api("/api/jobs")
    ]);
    names.clear();
    projects.forEach(p=>names.set(p.id,p.name));
    const jobs=allJobs.filter(j=>j.project_id!=="conversation");
    renderProjects(projects);renderBoard(board);renderDaily(summary,messages);renderMessages(messages);renderJobs(jobs);
    byId("header-status").textContent="Worker "+summary.worker.state;
    byId("header-status").classList.toggle("live",summary.worker.state==="running");
    const stats={"Projects":projects.length,"Tasks":board.metadata.total_tasks,"Completed":board.metadata.completed_tasks,"Open blockers":summary.blockers.length};
    byId("stats").replaceChildren(...Object.entries(stats).map(([label,value])=>{
      const stat=node("div",undefined,"panel padded");
      stat.append(node("small",label),node("strong",value));
      return stat;
    }));
    byId("overview-projects").replaceChildren(node("h3","Manager worker · "+summary.worker.state),
      node("p",summary.worker.last_error||"Last update "+(when(summary.worker.last_poll_at)||"unavailable"),"sub"),
      node("p","Local spending this month, including reservations · "+money(summary.usage.committed_cost)+" / $"+summary.usage.budget,"sub"));
    const select=byId("run-project"), selected=select.value;
    select.replaceChildren(...projects.map(p=>new Option(p.name,p.id,false,p.id===selected)));
    if(!projects.length)select.add(new Option("Create a project first",""));
    acceptedRuns=jobs.filter(job=>job.state==="done" && job.result?.patch_sha256);
    renderSources(byId("run-source").value);
  } catch(error) {byId("header-status").textContent="Refresh failed";showError(error);}
  finally {refreshing=false;if(refreshAgain){refreshAgain=false;refresh();}}
}
const updates=new EventSource("/api/updates");
updates.addEventListener("update",refresh);
updates.onerror=()=>{byId("header-status").textContent="Reconnecting…";byId("header-status").classList.remove("live");};
refresh();
setInterval(refresh,30000);
