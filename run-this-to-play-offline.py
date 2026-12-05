import http.server, os, re

print("Your semi-offline cronus is ready! go to http://localhost:8080 in your browser")
class H(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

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

