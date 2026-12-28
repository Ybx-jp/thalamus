import json, os, tempfile, threading, unittest, urllib.request, urllib.error
import source

TOKEN = "t0ken"


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = source.serve(0, TOKEN, "/work")
        cls.base = f"http://127.0.0.1:{cls.srv.server_port}/v2/console/"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def req(self, path, body=None, token=TOKEN):
        r = urllib.request.Request(self.base + path, method="POST" if body is not None else "GET",
                                   data=json.dumps(body).encode() if body is not None else None)
        if token:
            r.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def j(self, *a, **k):
        s, _, b = self.req(*a, **k)
        return s, json.loads(b)

    def test_flow(self):
        self.assertEqual(self.j("version"), (200, {"contract": "2.1"}))
        self.assertEqual([k["id"] for k in self.j("notifications")[1]["kinds"]], ["note-tidied"])
        s, d = self.j("apps")
        self.assertEqual(d["apps"][0]["id"], "notes")
        self.assertTrue(d["apps"][0]["sessions"])
        for f, ct in (("index.html", "text/html"), ("app.js", "text/javascript")):
            s, h, b = self.req("apps/notes/files/" + f)
            self.assertEqual(s, 200); self.assertTrue(h["Content-Type"].startswith(ct)); self.assertTrue(b)
        self.assertEqual(self.req("apps/notes/files/../source.py")[0], 404)
        s, d = self.j("apps/notes/api/notes")
        self.assertEqual(len(d["notes"]), 3)
        s, d = self.j("apps/notes/api/notes", {"text": "fourth"})
        self.assertEqual(len(self.j("apps/notes/api/notes")[1]["notes"]), 4)
        # plan: spec first
        s, d = self.j("sessions/plan", {"app": "notes", "request": {"note": 1}})
        spec = d["spec"]
        self.assertEqual((spec["scope"], spec["dir"], spec["tools"][0]["name"]), ("main", "/work", "replace_note"))
        self.assertIn("buy milk", spec["context"])
        self.assertEqual(self.j("sessions/plan", {"app": "notes", "request": {"note": 99}})[0], 404)
        h = "s-0123456789ab"
        self.assertEqual(spec["key"], "note-1")
        call = lambda args, key="note-1": self.j(f"sessions/{h}/tools/replace_note",
                                                 {"app": "notes", "key": key, "args": args})
        s, d = call({"text": 5})
        self.assertEqual(s, 400); self.assertIsInstance(d["error"], str)
        self.assertEqual(call({"text": "x"}, key="other")[0], 404)
        s, d = call({"text": "Buy one litre of milk."})
        self.assertEqual(s, 200)
        self.assertEqual(d["event"], {"note": 1, "text": "Buy one litre of milk."})
        self.assertIn("1", d["result"])
        notes = self.j("apps/notes/api/notes")[1]["notes"]
        self.assertEqual(notes[0]["text"], "Buy one litre of milk.")

    def test_token(self):
        self.assertEqual(self.req("version", token=None)[0], 401)
        self.assertEqual(self.req("apps", token="wrong")[0], 401)


if __name__ == "__main__":
    unittest.main()
