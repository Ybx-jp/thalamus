// The dispatch card (S3) and the job-branch card (L1–L5), shared by the board and the jobs pages.
//
// A dispatch is an item the console sent to a scope's Claude session: a qe finding (S3) or a
// job branch in conflict with main (L5). Its card changes in place through the
// console's dispatch states, and this file draws that part once, for both kinds, so the board's
// findings widget, the board's job-branch widget and a run page's job-branch card are one
// anatomy. A job branch's own facts (where its commits stand, read by the jobs source from the
// refs: `landing`, `landing/<id>`) are drawn here too, in the words the designer's handoff (N11)
// fixes; the source sends facts and flags for those, not sentences.
//
// Loaded after sheet.js (sheetSwipe) and surface.js (h, api, apiPost, apiBody, surfaceFetch,
// toast), before board.js or jobs.js.
//
// Decisions N11 leaves to the page, taken here:
// - A branch whose job the handoff does not name is headed "<job>'s commits", and a branch no
//   job declares "<name>'s commits" from its `jobs/<name>`: never the branch itself.
// - `jobs/tune` and `jobs/ab-review` name the jobs their commits change (`tuned`): one is
//   "<job> tuning", several are joined ("a and b tuning"), none is "Tuning".
// - A landing id is opaque: a card whose branch the listing no longer holds asks
//   `landing/<id>` for it rather than reading the id.
// - The listing's `reason` for a branch with no files ("no job has merged it yet") is not a git
//   refusal, so it is printed as its own sentence; "git refused the merge in <checkout>:" heads
//   only the reason a Try merging now brought back.
// - Run page and change page draw the card in full (two mono lines, the second sentence, See both
//   changes, who owns it); the board draws N11's one sentence and one mono line.
"use strict";

// ---------------------------------------------------------------- the console's own API

async function consoleApi(path) { return apiBody(await surfaceFetch("api/" + path)); }
async function consolePost(path, body) {
  return apiBody(await surfaceFetch("api/" + path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}),
  }));
}

/**
 * Did a person just act on this page or a frame inside it? A click or a key in a frame marks
 * every frame above it as activated (HTML's activation notification), and the mark lasts a few
 * seconds; a message a frame's script sends on its own carries none. So a question is sent,
 * and a session started, only when he has just tapped (contract 4.2).
 */
function userJustActed(nav) {
  return !!(nav && nav.userActivation && nav.userActivation.isActive);
}

/** The console's deep link to a session: the roster opens that window (app.js deepLinkTarget). */
function consoleLink(sessionId) { return "./?session=" + encodeURIComponent(sessionId); }

/** An https URL, or null: the only kind of link an app may ask the host to open, or a card links. */
function httpsUrl(v) {
  if (typeof v !== "string" || v.length > 2048) return null;
  let u;
  try { u = new URL(v); } catch (_) { return null; }
  return u.protocol === "https:" ? u.href : null;
}

// ---------------------------------------------------------------- a dispatch (S3, L5)

const DISPATCH_POLL_MS = 5000;

/** A dispatch record as the console composes it (contract 5.1), as the card reads it, or null. */
function dispatchModel(d) {
  if (!d || typeof d !== "object" || typeof d.state !== "string") return null;
  const str = (v) => (v == null ? "" : String(v));
  const arr = (v) => (Array.isArray(v) ? v : []);
  // A needs-you answer (`say:<n>`) is side-effecting whether or not the console marks it (5.1).
  const act = (a) => (a && typeof a.id === "string" && a.label
    ? { id: a.id, label: str(a.label), side_effect: a.side_effect === true || /^say:/.test(a.id) } : null);
  // At most two answers as buttons; Reply is never one of them and is always offered while the
  // session waits on him, as a link beside them (designer ruling, 2026-12-02; L5 moment 4).
  const needs = d.needs && typeof d.needs === "object"
    ? { text: str(d.needs.text), reply: true,
        actions: arr(d.needs.actions).map(act).filter((a) => a && a.id !== "reply").slice(0, 2) } : null;
  const merged = d.merged && typeof d.merged === "object" ? { sha: str(d.merged.sha), commits: Math.max(0, Math.floor(Number(d.merged.commits)) || 0) } : null;
  return {
    state: /^[a-z_]{1,20}$/.test(d.state) ? d.state : "unknown",
    scope: str(d.scope), elapsed: str(d.elapsed), heading: str(d.heading), now: str(d.now),
    evidence: arr(d.evidence).map(str).filter(Boolean),
    needs, actions: arr(d.actions).map(act).filter(Boolean),
    session: d.session && typeof d.session.id === "string" && d.session.id ? d.session.id : null,
    // The fix's pull request once there is one: done links it ("Merged · not deployed").
    pr: d.pr && httpsUrl(d.pr.url) ? httpsUrl(d.pr.url) : null,
    // Where the card stands (see foundOrder): 0 needs you, 1 another dispatch state, 2 a merged
    // job branch for a day, null otherwise.
    rank: Number.isInteger(d.rank) && d.rank >= 0 ? d.rank : null,
    // A job branch's: the console's `muted` (resolved, waiting on his edits), the merge it made,
    // the Undo of it, and the repository it is in.
    tone: d.tone === "muted" ? "muted" : null, merged, reverted: d.reverted && typeof d.reverted === "object"
      ? { sha: str(d.reverted.sha) } : null,
    repo: d.subject && typeof d.subject === "object" ? str(d.subject.repo) : "",
  };
}

/** Does the console's watcher move this card on by itself? Then the page asks again soon. */
function dispatchMoving(d) { return !!d && (d.state === "working" || d.state === "merging"); }

/** A card's acts, needs-you answers first, then Reply, then the console's own, in its order. */
function dispatchActs(d) {
  return (d.needs ? d.needs.actions.concat(d.needs.reply ? [{ id: "reply", label: "Reply", side_effect: false, link: true }] : []) : [])
    .concat(d.actions);
}

/** The ruled part of a dispatched card: the console's heading, Now line, evidence and question. */
function dispatchState(d) {
  const head = [d.heading, d.elapsed && d.state === "working" ? " · " + d.elapsed : ""].join("");
  const ruled = [h("p.fc-head", head)];
  if (d.now) ruled.push(h("p.fc-now", "Now: " + d.now));
  if (d.evidence.length) ruled.push(h("ul.fc-ev", d.evidence.map((x) => h("li", h("span.fc-tick", { "aria-hidden": "true" }, "✓"), x))));
  if (d.needs && d.needs.text) ruled.push(h("p.fc-needs", d.needs.text));
  if (d.pr && !dispatchActs(d).some((a) => a.id === "see")) {
    ruled.push(h("p.fc-link", h("a.s-link", { href: d.pr, target: "_blank", rel: "noopener noreferrer" }, "The pull request ›")));
  }
  return h("div.fc-state", ruled);
}

/**
 * The card's buttons. The first is primary when it changes something, unless it takes something
 * back: Undo is always the outline style. Reply is a text link ("Reply ›").
 */
function dispatchButtons(d, busy, onAct) {
  const all = dispatchActs(d);
  if (!all.length) return null;
  return h("div.fc-acts", all.map((a, i) => (a.link
    ? h("button.s-link.fc-reply-link", { type: "button", disabled: busy, onclick: () => onAct(a) }, a.label + " ›")
    : h("button.s-btn.fc-act" + (i === 0 && a.side_effect && a.id !== "undo" ? ".primary" : ""),
      { type: "button", disabled: busy, onclick: () => onAct(a) }, a.label))));
}

function dispatchSheet(label, body, foot) {
  const before = document.activeElement;
  const onKey = (e) => { if (e.key === "Escape") close(); };
  const close = () => {
    root.remove();
    document.body.classList.remove("f-sheet-open");
    document.removeEventListener("keydown", onKey);
    if (before && before.isConnected && before.focus) before.focus({ preventScroll: true });
  };
  const closeBtn = h("button.f-close", { type: "button", onclick: () => close() }, "Close");
  const grab = h("div.f-grab", { "aria-hidden": "true" });
  const sheetEl = h("section.f-sheet.fc-sheet", { role: "dialog", "aria-modal": "true", "aria-label": label },
    grab, h("div.fc-sheet-top", h("span.f-meta", label), closeBtn), body, foot || null);
  const root = h("div.f-sheet-root", h("div.f-scrim", { onclick: close }), sheetEl);
  sheetSwipe(sheetEl, { grab: () => grab, onClose: close });
  document.body.appendChild(root);
  document.body.classList.add("f-sheet-open");
  document.addEventListener("keydown", onKey);
  closeBtn.focus({ preventScroll: true });
  return close;
}

/** A one-line composer in a sheet; `onSend(text)` runs from the Send tap. */
function replySheet(heading, onSend) {
  const ta = h("textarea.fc-reply", { rows: "3", maxlength: "2000", "aria-label": "Your reply" });
  const send = h("button.s-btn.primary", { type: "button" }, "Send");
  const close = dispatchSheet(heading || "Reply", h("div.fc-reply-wrap", ta), h("div.fc-reply-foot", send));
  send.addEventListener("click", () => {
    const text = ta.value.trim();
    if (!text) return ta.focus();
    close();
    onSend(text);
  });
  ta.focus();
}

// ---------------------------------------------------------------- a diff (J4), shared

// The indentation every non-blank line of a hunk shares, so a prompt nested in a list
// does not start each diff line halfway across a phone.
function commonIndent(lines) {
  let min = Infinity;
  for (const l of lines) {
    if (!l.text || !l.text.trim()) continue;
    min = Math.min(min, l.text.length - l.text.trimStart().length);
  }
  return Number.isFinite(min) ? min : 0;
}

function diffCard(f) {
  const lines = f.lines || [];
  const cut = commonIndent(lines);
  // The +/- sits in its own gutter column; a wrapped line hangs under its text, so
  // the sign stays readable on every visual line of it.
  return h("section.s-card.j-diff",
    h("div.j-diff-head.mono", h("span.grow", f.path), h("span.muted", `+${f.added} −${f.removed}`)),
    h("div.j-diff-body.mono", lines.map((l) =>
      h("div.j-diff-line." + (l.op === "+" ? "add" : l.op === "-" ? "del" : "ctx"),
        h("span.j-diff-op", { "aria-hidden": l.op === " " ? "true" : null }, l.op === " " ? "" : l.op),
        h("span.j-diff-text", l.text.slice(Math.min(cut, l.text.length - l.text.trimStart().length)))))));
}

// ---------------------------------------------------------------- a job branch: the words (N11)

const LANDING_KIND = "job-branch";
const LANDING_ID = /^[A-Za-z0-9_-]{1,64}$/;
const FEATURE_MAX = 80;
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const FILES_SHOWN = 3;

/**
 * {name, plural}: what a heading calls a branch's commits (N11 §2: a feature name, never the
 * branch). The name is the source's (`feature`, from the job's landing block); `of`, when the
 * source gives one, takes the jobs a change was made to (`tuned`). With none, the job's name.
 */
function featureOf(branch, job, tuned, feature) {
  const ok = (v) => typeof v === "string" && v.trim() && v.length <= FEATURE_MAX;
  const f = feature && typeof feature === "object" && ok(feature.name)
    ? { name: feature.name.trim(), plural: feature.plural === true, of: ok(feature.of) ? feature.of.trim() : null } : null;
  const jobs = Array.isArray(tuned) ? tuned.filter(Boolean) : [];
  if (f && f.of && jobs.length) return { name: listWords(jobs) + " " + f.of, plural: false };
  if (f) return { name: f.name, plural: f.plural };
  return { name: (job || String(branch || "").replace(/^jobs\//, "") || "A job") + "'s commits", plural: true };
}

/** A landing row (`LandingBranch`, or a run's `RunLanding`) as the card reads it, or null. */
function landingModel(x) {
  if (!x || typeof x !== "object" || typeof x.id !== "string" || !LANDING_ID.test(x.id)) return null;
  const str = (v) => (v == null ? "" : String(v));
  const repo = x.repo && typeof x.repo === "object" ? x.repo : {};
  const c = x.commit && typeof x.commit === "object" ? x.commit : null;
  return {
    id: x.id, branch: str(x.branch), job: x.job ? str(x.job) : null, owner: str(x.owner),
    repoName: str(repo.name), repoPath: str(repo.path),
    state: ["merged", "waiting", "conflict"].indexOf(x.state) >= 0 ? x.state : "waiting",
    files: (Array.isArray(x.files) ? x.files : []).map(str).filter(Boolean),
    reason: x.reason ? str(x.reason) : null,
    oldestMs: Number.isFinite(x.oldest_ms) ? x.oldest_ms : null,
    // A branch a run merged names the head main took in (`sha`) and how many commits went in.
    sha: str(x.state === "merged" && x.sha ? x.sha : (x.tip || x.sha)),
    commits: Number.isInteger(x.commits) && x.commits >= 0 ? x.commits : null,
    nextTryMs: Number.isFinite(x.next_try_ms) ? x.next_try_ms : null,
    tuned: (Array.isArray(x.tuned) ? x.tuned : []).map(str).filter(Boolean),
    feature: x.feature && typeof x.feature === "object" ? x.feature : null,
    needsYou: x.needs_you === true, canSend: x.can_send === true, canMerge: x.can_merge === true,
    commit: c ? { sha: str(c.sha), onMain: c.on_main === true, undo: c.undo && typeof c.undo === "object"
      ? { available: c.undo.available === true, reason: c.undo.reason ? str(c.undo.reason) : null } : null } : null,
  };
}

/** "a", "a and b", "a, b and c". */
function listWords(xs) {
  return xs.length < 2 ? (xs[0] || "") : xs.slice(0, -1).join(", ") + " and " + xs[xs.length - 1];
}

/** The files as words: every one up to three, then "and N more" (N11 §1). */
function filesText(files) {
  return files.length > FILES_SHOWN
    ? files.slice(0, FILES_SHOWN).join(", ") + " and " + (files.length - FILES_SHOWN) + " more" : listWords(files);
}

/** A checkout's path as he would type it: the home directory as `~`. */
function homePath(p) { return String(p || "").replace(/^\/(?:home|Users)\/[^/]+(?=\/|$)/, "~"); }

/** A moment in his local time: "20:01" today, else "Sun Nov 30" (with the time when `withTime`). */
function whenWords(ms, nowMs, withTime) {
  if (!Number.isFinite(ms)) return "";
  const d = new Date(ms);
  const hm = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
  if (d.toDateString() === new Date(nowMs).toDateString()) return hm;
  const day = WEEKDAYS[d.getDay()] + " " + MONTHS[d.getMonth()] + " " + d.getDate();
  return withTime ? day + " " + hm : day;
}

/** A check time as the design draws it: "Mon 20:04". */
function dayTime(ms) {
  const d = new Date(ms);
  return WEEKDAYS[d.getDay()] + " " + String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
}

/** How long since `ms`: minutes under an hour, hours under a day, then days. */
function ageWords(ms, nowMs) {
  const s = Math.max(0, (nowMs - ms) / 1000);
  if (s < 3600) return Math.max(1, Math.floor(s / 60)) + " min";
  if (s < 86400) return Math.floor(s / 3600) + " h";
  const n = Math.floor(s / 86400);
  return n + (n === 1 ? " day" : " days");
}

/**
 * Everything a branch's card says, as data (N11 §1). `body` is text parts and one `{files}`
 * part, which the card draws with its "and N more ›"; `more` is the second, muted sentence and
 * `meta` the mono lines; `action` the one push, `see` whether See both changes is offered.
 * `full` is the run page and the change page; the board draws the short form.
 */
function landingWords(m, nowMs, full) {
  const f = featureOf(m.branch, m.job, m.tuned, m.feature);
  const be = f.plural ? "are" : "is";
  const self = f.plural ? "themselves" : "itself";
  const they = f.plural ? "They merge" : "It merges";
  const where = homePath(m.repoPath) || m.repoName;
  const has = m.files.length > 1 ? "have" : "has";
  const at = full ? [m.branch, m.sha].filter(Boolean).join(" · ") : "";
  const out = { heading: "", tone: "muted", body: [], more: null, meta: [], action: null, see: false, owns: null };
  if (m.state === "merged") {
    out.heading = f.name + " " + be + " in main";
    out.tone = "ok";
    const sha = m.commit && m.commit.sha ? m.commit.sha : m.sha;
    out.meta = [m.commits != null && sha ? "merged " + m.commits + (m.commits === 1 ? " commit" : " commits") + " as " + sha
      : [m.branch, sha].filter(Boolean).join(" · ")];
    return out;
  }
  const since = whenWords(m.oldestMs, nowMs, full);
  if (m.state === "conflict") {
    out.heading = f.name + " can't merge by " + self;
    out.tone = "warn";
    out.body = ["It and main changed the same lines of ", { files: m.files }, "."];
    if (m.owner && full) out.more = m.owner + " can combine both sides and merge it. You hear again only if a line needs your call.";
    else if (m.owner) out.body.push(" " + m.owner + " can merge it.");
    out.meta = full ? [since ? "since " + since : "", at] : [[m.repoName, since ? "since " + since : ""].filter(Boolean).join(" · ")];
    if (m.canSend && m.owner) out.action = { id: "send", label: "Send to " + m.owner, primary: true };
    out.see = full;
    if (full && m.owner && m.job) out.owns = m.owner + " owns " + m.job + ".";
  } else {
    out.heading = f.name + (m.needsYou ? " needs you" : " " + be + " waiting");
    out.tone = m.needsYou ? "warn" : "muted";
    if (m.files.length && m.needsYou && m.oldestMs != null) {
      out.body = ["Still waiting: ", { files: m.files }, " " + (m.files.length > 1 ? "have" : "has") + " had edits in progress for "
        + ageWords(m.oldestMs, nowMs) + ". Commit or drop them."];
    } else if (m.files.length) {
      out.body = [{ files: m.files }, " " + has + " edits in progress" + (where ? " in " + where : "") + "."];
    } else if (m.reason) {
      out.body = [m.reason.charAt(0).toUpperCase() + m.reason.slice(1) + (/[.!?]$/.test(m.reason) ? "" : ".")];
    }
    if (full) {
      out.more = they + " by " + self + (m.files.length ? " once those edits are committed or dropped and" : " when")
        + " another job runs in " + (m.repoName || "its repository") + ".";
    }
    const waited = [since ? "waiting since " + since : "", m.nextTryMs != null ? "next try " + whenWords(m.nextTryMs, nowMs, true) : ""];
    out.meta = full ? [waited.filter(Boolean).join(" · "), at]
      : [[m.repoName, ...waited].filter(Boolean).join(" · ")];
    if (m.canMerge && (full || m.needsYou)) out.action = { id: "merge", label: "Try merging now", primary: false };
  }
  out.meta = out.meta.filter(Boolean);
  return out;
}

/** The text of `landingWords`' body, as a reader of the collapsed card sees it. */
function bodyText(parts) {
  return parts.map((p) => (typeof p === "string" ? p : filesText(p.files))).join("");
}

// ---------------------------------------------------------------- a job branch: the card

const BRANCHES = new Map();   // landing id -> {row, dispatch, el, full, lead, busy, error, refused, attempt}
let branchTimer = 0;
// What the page does after a merge changed which branches are unmerged (board: read the
// listing again; jobs page: draw the screen again). Set by the page.
let branchesChanged = null;

/** The entry for a row, its element made once so the card changes in place. */
function branchEntry(m, full) {
  const cur = BRANCHES.get(m.id) || { dispatch: null, busy: false, error: null, refused: null, attempt: null };
  cur.row = m;
  cur.full = !!full;
  if (!cur.el) cur.el = h("article.fc.lb", { "data-branch": m.id });
  BRANCHES.set(m.id, cur);
  paintBranch(m.id);
  return cur;
}

/** The files of a body part: every one up to three, the rest behind "and N more ›". */
function filesEl(files) {
  if (files.length <= FILES_SHOWN) return h("span", listWords(files));
  const span = h("span", files.slice(0, FILES_SHOWN).join(", "));
  const more = h("button.s-link.lb-more", { type: "button" }, " and " + (files.length - FILES_SHOWN) + " more ›");
  more.addEventListener("click", () => { span.textContent = listWords(files); more.remove(); });
  return h("span", span, more);
}

/** Is the card in a dispatch moment (L5), rather than the branch's own state? */
function branchSent(cur) {
  const d = cur.dispatch;
  return !!d && (d.rank != null || !!d.reverted);
}

function paintBranch(id) {
  const cur = BRANCHES.get(id);
  if (!cur) return;
  const m = cur.row, d = cur.dispatch, now = Date.now();
  const kids = [];
  if (branchSent(cur)) {
    // L5: S3's card, with a job branch where the finding was.
    const f = featureOf(m.branch, m.job, m.tuned, m.feature);
    const inMain = d.state === "done" && !d.reverted;
    cur.el.dataset.state = d.state;
    if (d.tone) cur.el.dataset.tone = d.tone; else delete cur.el.dataset.tone;
    kids.push(h("p.fc-line.mono", [m.job || m.branch.replace(/^jobs\//, ""), m.repoName || d.repo].filter(Boolean).join(" · ")),
      h("h3.fc-title", inMain ? f.name + " " + (f.plural ? "are" : "is") + " in main"
        : f.name + " can't merge by " + (f.plural ? "themselves" : "itself")),
      dispatchState(d));
    if (cur.refused) kids.push(refusedBlock("Undo didn't run", cur.refused));
    kids.push(dispatchButtons(d, cur.busy, (a) => branchAct(id, a)));
  } else {
    const w = landingWords(m, now, cur.full);
    cur.el.dataset.state = "landing";
    cur.el.dataset.tone = w.tone;
    if (w.tone === "ok") {
      // N11: merged is a teal ✓ line, no card.
      kids.push(h("p.lb-in", h("span.lb-tick", { "aria-hidden": "true" }, "✓"), w.heading),
        w.meta.length ? h("p.lb-meta.mono.lb-in-m", w.meta[0]) : null);
    } else {
      // The change page (L3) heads the card with what the change is waiting for, and says first
      // what still runs meanwhile (`lead`).
      const heading = cur.lead ? "Not live yet: " + (m.state === "conflict" ? "it can't merge into main by itself"
        : "waiting to merge into main") : w.heading;
      const ruled = [h("h3.lb-h", heading)];
      if (d && d.heading) ruled.push(h("p.lb-was", d.heading));
      const body = (cur.lead ? [cur.lead + " "] : []).concat(w.body);
      if (body.length) ruled.push(h("p.lb-b", body.map((p) => (typeof p === "string" ? p : filesEl(p.files)))));
      if (cur.attempt) ruled.push(attemptEl(cur.attempt, m));
      if (w.more) ruled.push(h("p.lb-more-s", w.more));
      if (!cur.full) ruled.push(...w.meta.map((x) => h("p.lb-meta.mono", x)));
      kids.push(h("div.lb-rule.lb-" + w.tone, ruled));
      if (cur.full) kids.push(...w.meta.map((x) => h("p.lb-meta.mono", x)));
      const acts = [];
      if (w.action) {
        acts.push(h("button.s-btn.fc-act.lb-act" + (w.action.primary ? ".primary" : ""),
          { type: "button", disabled: cur.busy, onclick: () => (w.action.id === "send" ? sendBranch(id) : tryMerging(id)) },
          w.action.label));
      }
      if (w.see) acts.push(h("button.s-link.lb-see", { type: "button", onclick: () => openBothChanges(id) }, "See both changes ›"));
      if (acts.length) kids.push(h("div.fc-acts", acts));
      if (w.owns) kids.push(h("p.fc-why", w.owns + (w.see ? " The merge command to copy, if you'd rather do it yourself, is in See both changes." : "")));
    }
  }
  if (cur.error) kids.push(h("p.fc-err", { role: "status" }, cur.error));
  cur.el.replaceChildren(...kids.filter(Boolean));
}

/**
 * J5's "Not live yet" (L3b): a change that shipped by itself onto a job branch, which main does
 * not hold yet. `m` is that branch where it loaded (null draws the heading and `after` alone);
 * `after` says what still runs meanwhile.
 */
function notLiveBlock(m, after, nowMs) {
  const w = m ? landingWords(m, nowMs, false) : null;
  const body = (w ? w.body : []).concat(after ? [(w && w.body.length ? " " : "") + after] : []);
  return h("div.lb-rule.lb-notlive.lb-" + (w && w.tone === "warn" ? "warn" : "muted"),
    h("h3.lb-h", "Not live yet: " + (m && m.state === "conflict" ? "it can't merge into main by itself" : "waiting to merge into main")),
    body.length ? h("p.lb-b", body.map((p) => (typeof p === "string" ? p : filesEl(p.files)))) : null);
}

/** A refusal that reached the server, in place under the card's buttons, never a dialog (L3b). */
function refusedBlock(head, text) {
  return h("div.lb-refused", { role: "status" }, h("p.lb-refused-h", head), h("p.lb-refused-b", text));
}

/** What Try merging now brought back when it did not merge. */
function attemptEl(a, m) {
  if (a.reason && !a.files.length) {
    const r = h("p.lb-reason.mono", { role: "button", tabindex: "0", "aria-expanded": "false" }, a.reason);
    const toggle = () => r.setAttribute("aria-expanded", String(r.classList.toggle("open")));
    r.addEventListener("click", toggle);
    r.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } });
    return h("div.lb-tried", h("p.lb-tried-h", "git refused the merge in " + (homePath(m.repoPath) || m.repoName) + ":"), r);
  }
  return h("p.lb-tried-h", "Tried just now: it did not merge.");
}

/**
 * See both changes: for each file both sides change, what main changed since they diverged and
 * what the branch changed, in J4's diff block; the merge command to copy at the foot.
 */
async function openBothChanges(id) {
  const cur = BRANCHES.get(id);
  if (!cur) return;
  const m = cur.row;
  let got = null, err = null;
  try { got = await api("landing/" + encodeURIComponent(id) + "/diff"); } catch (e) { err = e; }
  const cmd = "cd " + (homePath(m.repoPath) || m.repoName) + " && git merge " + m.branch;
  dispatchSheet("Both changes", h("div.lb-both", bothSides(got, err, m.branch)),
    h("div.lb-both-foot", h("p.lb-both-p", "To merge it yourself, resolve each file and commit:"), h("pre.lb-cmd.mono", cmd)));
}

/** The two sides of each file, or why there are none. */
function bothSides(got, err, branch) {
  if (err) return [h("p.fc-err", "The two sides did not load: " + (err.message || String(err)))];
  const files = got && Array.isArray(got.files) ? got.files.filter((f) => f && typeof f.path === "string") : [];
  if (!files.length) return [h("p.lb-both-p", "No file clashes with main now.")];
  const side = (label, f) => [h("p.lb-side", label), f && Array.isArray(f.lines) ? diffCard(f) : h("p.lb-side-none", "No change on this side.")];
  return files.map((f) => h("section.lb-file", side("On main", f.main), side("On " + (got.branch || branch), f.branch)));
}

// Send, Stop, Undo, Try merging now and a needs-you answer change things outside this page, so
// each runs from his tap and nothing else (contract 5.1).
async function branchPost(id, call) {
  const cur = BRANCHES.get(id);
  if (!cur || cur.busy || !userJustActed(navigator)) return null;
  cur.busy = true;
  cur.error = null;
  cur.refused = null;
  paintBranch(id);
  let res = null;
  try { res = await call(); } catch (e) { cur.error = e.message || String(e); }
  cur.busy = false;
  paintBranch(id);
  loadBranchDispatch();
  return res;
}

function sendBranch(id) {
  return branchPost(id, () => consolePost("board/dispatch", { kind: LANDING_KIND, id }));
}

async function tryMerging(id) {
  const res = await branchPost(id, () => apiPost("landing/" + encodeURIComponent(id) + "/merge", {}));
  const cur = BRANCHES.get(id);
  if (!res || !cur) return;
  const next = landingModel(res.landing);
  if (next) cur.row = next;
  const mg = res.merge && typeof res.merge === "object" ? res.merge : {};
  cur.attempt = res.ok ? null : { reason: mg.reason ? String(mg.reason) : null,
    files: Array.isArray(mg.files) ? mg.files.map(String) : [] };
  paintBranch(id);
  if (res.ok && typeof branchesChanged === "function") branchesChanged();
}

function branchAct(id, a) {
  const cur = BRANCHES.get(id);
  const d = cur && cur.dispatch;
  const enc = encodeURIComponent(id);
  const at = (act) => "board/dispatch/" + enc + "/" + act;
  if (a.id === "watch") { if (d && d.session) location.href = consoleLink(d.session); return; }
  if (a.id === "reply") {
    return replySheet(d && d.heading, (text) => branchPost(id, () => consolePost(at("say"), { kind: LANDING_KIND, action: "reply", text })));
  }
  if (a.id === "stop") return branchPost(id, () => consolePost(at("stop"), { kind: LANDING_KIND }));
  if (a.id === "merge_now") return tryMerging(id);
  if (a.id === "retry") return sendBranch(id);
  if (/^say:\d{1,2}$/.test(a.id)) return branchPost(id, () => consolePost(at("say"), { kind: LANDING_KIND, action: a.id }));
  if (a.id === "undo") {
    // A refusal is data (`ok` false, status 200): it stays on the card, in place.
    return branchPost(id, () => consolePost(at("undo"), { kind: LANDING_KIND })).then((res) => {
      if (res && res.ok === false && cur) { cur.refused = String(res.refused || "The merge could not be undone."); paintBranch(id); }
    });
  }
}

/** Ask the console where each card on the page stands as a dispatch, and again soon while one moves. */
async function loadBranchDispatch() {
  clearTimeout(branchTimer);
  const ids = [...BRANCHES.keys()].filter((id) => BRANCHES.get(id).el.isConnected).slice(0, 20);
  for (const id of [...BRANCHES.keys()]) if (!BRANCHES.get(id).el.isConnected) BRANCHES.delete(id);
  if (!ids.length) return;
  try {
    const got = await consoleApi("board/dispatch?kind=" + LANDING_KIND + "&ids=" + ids.map(encodeURIComponent).join(","));
    for (const id of ids) {
      const cur = BRANCHES.get(id);
      if (!cur) continue;
      const next = dispatchModel(got && got[id]);
      if (JSON.stringify(next) !== JSON.stringify(cur.dispatch)) {
        const wasDone = cur.dispatch && cur.dispatch.state === "done";
        cur.dispatch = next;
        paintBranch(id);
        if (next && next.state === "done" && !wasDone && typeof branchesChanged === "function") branchesChanged();
      }
    }
  } catch (_) {
    // A console without dispatch records answers 404: every card stays as the branch stands.
  }
  if (ids.some((id) => BRANCHES.has(id) && dispatchMoving(BRANCHES.get(id).dispatch))) {
    branchTimer = setTimeout(loadBranchDispatch, DISPATCH_POLL_MS);
  }
}

/** Ask the source for a branch the listing no longer holds (a merged card), and draw it again. */
async function fillBranch(id) {
  let row = null;
  try { row = landingModel(await api("landing/" + encodeURIComponent(id))); } catch (_) { row = null; }
  const cur = BRANCHES.get(id);
  if (!row || !cur) return;
  cur.row = row;
  paintBranch(id);
}

/**
 * L4: the board's widget. Every branch main does not hold, in the source's order (needs you
 * first, then the oldest), then each job branch the console merged in the last day, which the
 * listing no longer holds but whose card keeps its Undo. With none waiting, a ✓ line and when
 * the source last looked, so an empty widget is evidence rather than silence.
 */
function landingWidget(list, active, err, nowMs) {
  const rows = [];
  for (const r of (list && Array.isArray(list.repos) ? list.repos : [])) {
    for (const b of Array.isArray(r.branches) ? r.branches : []) {
      const m = landingModel(b);
      if (m) rows.push(m);
    }
  }
  const held = new Set(rows.map((m) => m.id));
  const total = (list && Array.isArray(list.repos) ? list.repos : []).reduce((n, r) => n + (Number.isInteger(r.total) ? r.total : 0), 0);
  const kids = [h("div.lb-wid-h", h("span.grow", "Job commits not in main yet"),
    rows.length ? h("span.lb-count", rows.length + (rows.length === 1 ? " branch" : " branches")) : null)];
  if (err) kids.push(h("p.b-wid-err.lb-wid-err", "could not read the job branches · " + (err.message || String(err))));
  else if (!rows.length) {
    kids.push(h("p.lb-clear", h("span.lb-tick", { "aria-hidden": "true" }, "✓"), "Every job's commits are in main"),
      h("p.lb-meta.mono.lb-clear-m", [total ? total + (total === 1 ? " job branch" : " job branches") : "",
        list && Number.isFinite(list.checked_ms) ? "checked " + dayTime(list.checked_ms) : ""].filter(Boolean).join(" · ")));
  }
  // The console's ranked dispatches, so a sent card is drawn in its moment from the first paint.
  const sent = new Map(Object.entries(active && typeof active === "object" ? active : {})
    .map(([id, raw]) => [id, dispatchModel(raw)]).filter(([id, d]) => d && d.rank != null && LANDING_ID.test(id)));
  const entries = rows.map((m) => {
    const cur = branchEntry(m, false);
    cur.dispatch = sent.get(m.id) || null;
    paintBranch(m.id);
    return cur;
  });
  for (const [id, d] of sent) {
    if (held.has(id)) continue;
    // Its branch is asked for by id; until then the card is headed by the dispatch alone.
    const m = landingModel({ id, branch: "", state: "merged", repo: { name: d.repo } });
    const cur = branchEntry(m, false);
    cur.dispatch = d;
    paintBranch(id);
    entries.push(cur);
    fillBranch(id);
  }
  if (entries.length) kids.push(h("div.lb-list", entries.map((c) => c.el)));
  return h("div.lb-wid", kids);
}

/** A run page's "Other job branches in <repo>": one line each, the rule and the heading, no push. */
function otherBranchRow(m, nowMs) {
  const w = landingWords(m, nowMs, false);
  if (m.state === "merged") {
    return h("div.lb-other", h("p.lb-in", h("span.lb-tick", { "aria-hidden": "true" }, "✓"), w.heading),
      h("p.lb-other-l.lb-in-m", w.meta[0] || ""));
  }
  const line = m.state === "conflict" ? "same lines changed on both sides" : bodyText(w.body).replace(/\.$/, "");
  const since = whenWords(m.oldestMs, nowMs, false);
  return h("div.lb-other", h("div.lb-rule.lb-" + w.tone, h("p.lb-h", w.heading),
    h("p.lb-other-l", [line, since ? (m.state === "conflict" ? "since " : "waiting since ") + since : ""].filter(Boolean).join(" · "))));
}
