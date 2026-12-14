// All messages go to the console; it answers app/call and session/start by id.
var pending = {}, nextId = 1, sessions = {}; // handle -> note id
function send(msg, cb) {
  msg.id = "m" + nextId++;
  pending[msg.id] = cb;
  window.parent.postMessage(msg, "*");
}
function call(method, path, body, cb) {
  send({thalamus: "app/call", method: method, path: path, body: body}, cb);
}
function show(el, text) { el.textContent = text; } // text, never markup
function showError(r) { show(document.getElementById("err"), r.ok ? "" : (r.error || "Failed.")); }

function render(notes) {
  var ul = document.getElementById("list");
  ul.textContent = "";
  notes.forEach(function (n) {
    var li = document.createElement("li");
    li.id = "note-" + n.id;
    var span = document.createElement("span"); span.className = "text"; show(span, n.text);
    var state = document.createElement("small"); state.className = "state";
    var btn = document.createElement("button"); show(btn, "Tidy this");
    btn.onclick = function () { tidy(n.id, state); };
    li.append(span, " ", btn, " ", state);
    ul.appendChild(li);
  });
}
function applyEvent(ev) {
  var li = ev && document.getElementById("note-" + ev.note);
  if (li) show(li.querySelector(".text"), ev.text);
}
function load() {
  call("GET", "notes", null, function (r) {
    showError(r);
    if (!r.ok) return;
    render(r.data.notes);
    // after a reload, find this app's live sessions and watch them again
    send({thalamus: "session/list"}, function (l) {
      if (!l.ok) return showError(l);
      l.data.sessions.forEach(function (s) {
        var li = document.getElementById("note-" + String(s.key).replace("note-", ""));
        if (!li) return;
        sessions[s.handle] = {note: s.key, el: li.querySelector(".state")};
        show(sessions[s.handle].el, s.state);
        window.parent.postMessage({thalamus: "session/watch", handle: s.handle}, "*");
      });
    });
  });
}

function tidy(id, state) {
  send({thalamus: "session/start", request: {note: id}}, function (r) {
    showError(r);
    if (!r.ok) return;
    sessions[r.data.handle] = {note: id, el: state};
    show(state, r.data.state + (r.data.reused ? " (already running)" : ""));
    window.parent.postMessage({thalamus: "session/watch", handle: r.data.handle}, "*");
  });
}

window.addEventListener("message", function (e) {
  var m = e.data;
  if (!m || typeof m !== "object") return;
  if (m.thalamus === "app/answer" && pending[m.id]) { var cb = pending[m.id]; delete pending[m.id]; cb(m); }
  else if (m.thalamus === "session/state" && sessions[m.handle]) show(sessions[m.handle].el, m.state + (m.working ? " (working)" : ""));
  else if (m.thalamus === "session/items" && sessions[m.handle]) {
    // a reset list holds every item so far, past events included
    m.items.forEach(function (it) { if (it.role === "event") applyEvent(it.event); });
  }

});
document.getElementById("add").onsubmit = function (ev) {
  ev.preventDefault();
  var t = document.getElementById("text");
  call("POST", "notes", {text: t.value}, function (r) { showError(r); t.value = ""; load(); });
};
load();
