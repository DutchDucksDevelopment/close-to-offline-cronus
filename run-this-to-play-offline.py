import http.server, os, re, socket, urllib.parse, urllib.request, urllib.error

print("Your semi-offline cronus is ready! go to http://localhost:8080 in your browser")

# headers we must not forward when relaying HTTP for the game
SKIP_HEADERS = {"host", "origin", "referer", "cookie", "range",
                "accept-encoding", "connection", "x-cronus-session"}

class H(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    # ---- cronus relay stub (mirrors what the Cloudflare worker does) ----
    def relay(self):
        p = self.path
        i = p.find("__cronus/")
        sub = p[i + 9:]
        kind = sub.split("/")[0]
        rest = sub[len(kind) + 1:]
        if kind == "out":
            # empty mailbox: the game polls this for incoming relay messages
            self.send_response(204)
            self.end_headers()
        elif kind == "dns":
            name = urllib.parse.unquote(rest)
            if name.startswith("dns/"):
                name = name[4:]
            try:
                ip = socket.gethostbyname(name)
                code = 200
            except OSError:
                ip, code = "0.0.0.0", 404
            body = ip.encode()
            self.send_response(code)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif kind == "http":
            self.forward_http(urllib.parse.unquote(rest))
        else:
            self.send_response(404)
            self.end_headers()

    def forward_http(self, target):
        if not re.match(r"^https?://", target, re.I):
            m = re.match(r"^(GET|POST|HEAD|PUT|DELETE|PATCH)/(.+)$", target, re.I)
            if m:
                target = m.group(2)
            if not re.match(r"^https?://", target, re.I):
                if re.match(r"^[\w.-]+(\.\w+)+(:\d+)?(/|$)", target):
                    target = "https://" + target
                else:
                    self.send_error(400, "Cannot parse relay target")
                    return
        headers = {k: v for k, v in self.headers.items() if k.lower() not in SKIP_HEADERS}
        method = self.command
        body = None
        if method not in ("GET", "HEAD"):
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n else None
        req = urllib.request.Request(target, data=body, headers=headers, method=method)
        try:
            up = urllib.request.urlopen(req, timeout=30)
        except urllib.error.HTTPError as e:
            up = e
        except Exception as e:
            msg = ("Relay fetch failed: " + str(e)).encode()
            self.send_response(502)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)
            return
        data = up.read()
        self.send_response(getattr(up, "code", 200))
        ct = up.headers.get("Content-Type")
        if ct:
            self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if method != "HEAD":
            self.wfile.write(data)

    def do_GET(self):
        if "__cronus/" in self.path:
            return self.relay()
        return super().do_GET()

    def do_HEAD(self):
        if "__cronus/" in self.path:
            return self.relay()
        return super().do_HEAD()

    def do_POST(self):
        if "__cronus/" in self.path:
            return self.relay()
        self.send_response(501)
        self.end_headers()

    # the game polls /__cronus/out constantly, don't spam the terminal
    def log_message(self, fmt, *args):
        if args and "__cronus/out" in str(args[0]):
            return
        super().log_message(fmt, *args)

    # the game reads the paks with HTTP Range requests and refuses to boot
    # without real 206 responses, so serve files range-capable
    def send_head(self):
        rng = self.headers.get("Range")
        path = self.translate_path(self.path.split("?")[0].split("#")[0])
        if not rng or not os.path.isfile(path):
            return super().send_head()
        m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
        if not m:
            return super().send_head()
        size = os.path.getsize(path)
        if m.group(1) == "" and m.group(2) != "":
            lo, hi = max(size - int(m.group(2)), 0), size - 1
        else:
            lo = int(m.group(1) or 0)
            hi = min(int(m.group(2) or size - 1), size - 1)
        if lo > hi or lo >= size:
            self.send_response(416)
            self.send_header("Content-Range", "bytes */%d" % size)
            self.end_headers()
            return None
        f = open(path, "rb")
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", "bytes %d-%d/%d" % (lo, hi, size))
        self.send_header("Content-Length", str(hi - lo + 1))
        self.end_headers()
        f.seek(lo)
        left = hi - lo + 1
        try:
            while left > 0:
                chunk = f.read(min(65536, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)
        except (ConnectionAbortedError, BrokenPipeError):
            pass
        f.close()
        return None

http.server.test(HandlerClass=H, port=8080)
