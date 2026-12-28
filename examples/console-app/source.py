"""A tiny console app source: one app, `notes`. Standard library only."""
import argparse, json, os, re, threading, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PFX = "/v2/console/"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8"}
NOTES = {1: "buy milk", 2: "call the dentist about thursday", 3: "idea: apps that start agents"}
CFG = {"token": "", "dir": os.getcwd(), "console": ""}
NEXT = [4]

SPEC_TOOL = {"name": "replace_note",
             "description": "Replace the note's text with the rewritten, clearer text.",
             "input_schema": {"type": "object", "required": ["text"],
                              "properties": {"text": {"type": "string"}}}}


KINDS = {"name": "Notes", "kinds": [
    {"id": "note-tidied", "name": "A note was tidied", "line": "A session has rewritten one of your notes.",
     "on": True}]}


def tell(nid):
    """Ask the console to notify that a note was tidied. The text can show on a lock screen, so it
    names the note and not what it says; a tap opens the app."""
    body = {"kind": "note-tidied", "title": f"Note {nid} was tidied", "open": {"app": "notes"}}
    req = urllib.request.Request(CFG["console"] + "/api/notifications", json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + CFG["token"], "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=60).close()
    except OSError as e:
        print("not notified:", e)


class Fail(Exception):
    def __init__(self, status, msg):
        self.status, self.msg = status, msg


def plan(body):
    nid = (body.get("request") or {}).get("note")
    if nid not in NOTES:
        raise Fail(404, "No such note.")
    return {"spec": {
        "scope": "main", "dir": CFG["dir"], "key": f"note-{nid}", "label": f"Tidy note {nid}",
        "context": f"Note {nid}: {NOTES[nid]}",
        "instructions": "Rewrite the note so it is clear and complete. Then call the "
                        "replace_note tool with the new text.",
        "message": "Please tidy this note.", "tools": [SPEC_TOOL]}}


def tool(name, body):
    if name != "replace_note":
        raise Fail(404, "No such tool.")
    m = re.fullmatch(r"note-(\d+)", str(body.get("key")))
    nid = int(m.group(1)) if m else None
    if nid not in NOTES:
        raise Fail(404, "No such note.")
    text = (body.get("args") or {}).get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > 500:
        raise Fail(400, "text must be a non-empty string of at most 500 characters.")
    NOTES[nid] = text.strip()
    if CFG["console"]:
        threading.Thread(target=tell, args=(nid,), daemon=True).start()
    return {"result": f"Note {nid} replaced.", "event": {"note": nid, "text": NOTES[nid]}}


def app_api(method, path, body):
    if path == "notes" and method == "GET":
        return {"notes": [{"id": i, "text": t} for i, t in NOTES.items()]}
    if path == "notes" and method == "POST":
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise Fail(400, "A note needs some text.")
        NOTES[NEXT[0]] = text.strip()[:500]
        NEXT[0] += 1
        return {"id": NEXT[0] - 1}
    raise Fail(404, "No such API path.")


class H(BaseHTTPRequestHandler):
    def reply(self, status, obj=None, raw=None, ctype="application/json"):
        data = raw if raw is not None else json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_any(self, method):
        try:
            if self.headers.get("Authorization") != "Bearer " + CFG["token"]:
                raise Fail(401, "Missing or wrong token.")
            if not self.path.startswith(PFX):
                raise Fail(404, "Not found.")
            path = self.path[len(PFX):].split("?")[0]
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
            if not isinstance(body, dict):
                raise Fail(400, "Body must be a JSON object.")
            if path == "version" and method == "GET":
                return self.reply(200, {"contract": "2.1"})
            if path == "notifications" and method == "GET":
                return self.reply(200, KINDS)
            if path == "apps" and method == "GET":
                return self.reply(200, {"apps": [{"id": "notes", "title": "Notes", "nav": True, "sessions": True}]})
            m = re.fullmatch(r"apps/notes/files/([\w./-]+)", path)
            if m and method == "GET":
                f = os.path.normpath(os.path.join(HERE, "app", m.group(1)))
                if not f.startswith(os.path.join(HERE, "app") + os.sep) or not os.path.isfile(f):
                    raise Fail(404, "No such file.")
                return self.reply(200, raw=open(f, "rb").read(),
                                  ctype=TYPES.get(os.path.splitext(f)[1], "application/octet-stream"))
            m = re.fullmatch(r"apps/notes/api/(.+)", path)
            if m:
                return self.reply(200, app_api(method, m.group(1), body))
            if path == "sessions/plan" and method == "POST":
                return self.reply(200, plan(body))
            m = re.fullmatch(r"sessions/(s-[0-9a-f]{12})/tools/([a-z_]+)", path)
            if m and method == "POST":
                return self.reply(200, tool(m.group(2), body))
            raise Fail(404, "Not found.")
        except Fail as e:
            self.reply(e.status, {"error": e.msg})
        except ValueError:
            self.reply(400, {"error": "Body is not valid JSON."})

    def do_GET(self): self.handle_any("GET")
    def do_POST(self): self.handle_any("POST")
    def log_message(self, *a): pass


def serve(port, token, dir_, console=""):
    CFG.update(token=token, dir=dir_, console=console.rstrip("/"))
    return ThreadingHTTPServer(("127.0.0.1", port), H)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8399)
    ap.add_argument("--token-file", required=True)
    ap.add_argument("--dir", default=os.getcwd())
    ap.add_argument("--console", default="", help="the console's address, to send notifications")
    a = ap.parse_args()
    serve(a.port, open(a.token_file).read().strip(), os.path.abspath(a.dir), a.console).serve_forever()
