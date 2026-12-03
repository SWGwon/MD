#!/usr/bin/env python3
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse
import subprocess
import sys


APP_DIR = Path(__file__).resolve().parent
REPO_DIR = APP_DIR.parents[1]
WRAPPER = APP_DIR / "run_compton_edge_analysis.sh"
DEFAULT_DATA_DIR = REPO_DIR / "data"
DEFAULT_OUT_DIR = REPO_DIR / "results" / "compton_edge"
IMAGE_REGISTRY = {}


def root_files(data_dir):
    try:
        return sorted(p.name for p in Path(data_dir).expanduser().glob("*.root") if p.is_file())
    except OSError:
        return []


def page(data=None, log="", images=None):
    data = data or {}
    images = images or []
    data_dir = data.get("data_dir", str(DEFAULT_DATA_DIR))
    out_dir = data.get("out_dir", str(DEFAULT_OUT_DIR))
    source = data.get("source", "")
    bg = data.get("background", "")
    default_source_label = Path(source).stem if source else ""
    files = root_files(data_dir)

    def val(name, default=""):
        return escape(str(data.get(name, default)), quote=True)

    options = "\n".join(
        f'<option value="{escape(name, quote=True)}" {"selected" if name == source else ""}>{escape(name)}</option>'
        for name in files
    )
    bg_options = "\n".join(
        f'<option value="{escape(name, quote=True)}" {"selected" if name == bg else ""}>{escape(name)}</option>'
        for name in files
    )

    return f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Compton Edge Analysis</title>
  <style>
    body {{ font-family: sans-serif; margin: 24px; max-width: 1120px; }}
    label {{ display: block; font-weight: 600; margin: 12px 0 4px; }}
    input, select {{ width: 100%; padding: 7px; box-sizing: border-box; }}
    .grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }}
    .actions {{ margin-top: 18px; display: flex; gap: 10px; }}
    button {{ padding: 9px 14px; cursor: pointer; }}
    .plots {{ display: grid; grid-template-columns: 1fr; gap: 22px; margin-top: 20px; }}
    .plot img {{ width: min(100%, 1000px); border: 1px solid #bbb; }}
    .plot .caption {{ font-weight: 600; margin-bottom: 6px; }}
    .error {{ background: #ffe8e8; border: 1px solid #cc5555; padding: 12px; margin: 16px 0; }}
    pre {{ background: #111; color: #eee; padding: 14px; overflow: auto; min-height: 180px; }}
    .hint {{ color: #555; font-size: 0.92em; }}
  </style>
</head>
<body>
  <h1>Compton Edge Analysis</h1>
  {error_section(log)}
  <form method="post" action="/run">
    <label>Data directory</label>
    <input name="data_dir" value="{escape(data_dir, quote=True)}">
    <div class="hint">Enter the directory containing source/background ROOT files, then press Refresh file list.</div>

    <div class="actions">
      <button formaction="/" formmethod="post">Refresh file list</button>
    </div>

    <label>Source ROOT</label>
    <select name="source">{options}</select>
    <label>Background ROOT</label>
    <select name="background">{bg_options}</select>

    <label>Output directory</label>
    <input name="out_dir" value="{escape(out_dir, quote=True)}">

    <label>Output prefix</label>
    <input name="prefix" value="{val("prefix", "compton_edge")}">

    <label>Source label</label>
    <input name="source_label" value="{val("source_label", default_source_label)}">

    <div class="grid">
      <div>
        <label>Gain</label>
        <input name="gain" value="{val("gain", "1.0e7")}">
      </div>
      <div>
        <label>X quantile</label>
        <input name="quantile" value="{val("quantile", "1.0")}">
      </div>
      <div>
        <label>Bins</label>
        <input id="bins" name="bins" value="{val("bins", "400")}">
      </div>
      <div>
        <label>X min (NPE)</label>
        <input id="xmin" name="xmin" value="{val("xmin", "0")}">
      </div>
      <div>
        <label>X max (NPE)</label>
        <input id="xmax" name="xmax" value="{val("xmax", "-1")}">
      </div>
      <div>
        <label>TTT clock Hz</label>
        <input name="clock" value="{val("clock", "125.0e6")}">
      </div>
    </div>

    <div class="hint">Run Analysis always creates and displays both a full-range result and the selected-range result.</div>

    <div class="actions">
      <button type="submit">Run Analysis</button>
    </div>
  </form>

  {plot_section(images)}

  <h2>Log</h2>
  <pre>{escape(log)}</pre>
</body>
</html>"""


def plot_section(images):
    if not images:
        return ""
    cards = []
    for title, token, path in images:
        cards.append(
            f"""<div class="plot">
  <div class="caption">{escape(title)}: {escape(Path(path).name)}</div>
  <img src="/image?id={quote(token)}">
</div>"""
        )
    return "<h2>Result Preview</h2><div class=\"plots\">" + "\n".join(cards) + "</div>"


def error_section(log):
    if not log.startswith("Input error:"):
        return ""
    return f'<div class="error">{escape(log)}</div>'


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/image":
            query = parse_qs(parsed.query)
            self.respond_image(query.get("id", [""])[0])
            return
        self.respond(page())

    def do_POST(self):
        length = int(self.headers.get("content-length", "0"))
        fields = parse_qs(self.rfile.read(length).decode("utf-8"))
        data = {key: values[0] for key, values in fields.items() if values}

        if self.path == "/run":
            log, images = self.run_analysis(data)
            self.respond(page(data, log, images))
        else:
            self.respond(page(data))

    def run_analysis(self, data):
        data_dir = Path(data.get("data_dir", ".")).expanduser().resolve()
        out_dir = Path(data.get("out_dir", ".")).expanduser().resolve()
        source = data_dir / data.get("source", "")
        bg = data_dir / data.get("background", "")
        out_dir.mkdir(parents=True, exist_ok=True)
        base_prefix = data.get("prefix", "compton_edge")
        source_label = data.get("source_label", "")
        try:
            options = validated_options(data)
        except ValueError as exc:
            return f"Input error: {exc}", []

        range_prefix = f"{base_prefix}_range_{sanitize_token(options['xmin'])}_{sanitize_token(options['xmax'])}"
        full_prefix = f"{base_prefix}_full"

        full_cmd = [
            str(WRAPPER),
            "-d", str(data_dir),
            "-s", str(source),
            "-b", str(bg),
            "-O", str(out_dir),
            "-o", full_prefix,
            "-L", source_label,
            "-g", options["gain"],
            "-q", options["quantile"],
            "-n", "400",
            "-x", "0",
            "-X", "-1",
            "-c", options["clock"],
        ]
        range_cmd = [
            str(WRAPPER),
            "-d", str(data_dir),
            "-s", str(source),
            "-b", str(bg),
            "-O", str(out_dir),
            "-o", range_prefix,
            "-L", source_label,
            "-g", options["gain"],
            "-q", "1.0",
            "-n", options["bins"],
            "-x", options["xmin"],
            "-X", options["xmax"],
            "-c", options["clock"],
        ]
        image_paths = [
            ("Full range", out_dir / f"{full_prefix}_subtracted_total.png"),
            ("Selected range", out_dir / f"{range_prefix}_subtracted_total.png"),
        ]
        images = register_images(image_paths)

        try:
            log = ""
            for label, cmd in [("full range", full_cmd), ("selected range", range_cmd)]:
                result = subprocess.run(
                    cmd,
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    check=False,
                )
                log += "$ " + " ".join(cmd) + "\n"
                log += f"\n--- {label} ---\n" + result.stdout + "\n"
                if result.returncode != 0:
                    break
            return log, images
        except Exception as exc:
            return f"Error: {exc}\n", images

    def respond(self, body):
        encoded = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def respond_image(self, token):
        path = IMAGE_REGISTRY.get(token)
        if path is None or not path.is_file():
            self.send_response(404)
            self.end_headers()
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        sys.stderr.write(fmt % args + "\n")


def sanitize_token(value):
    return str(value).strip().replace(".", "p").replace("-", "m").replace("/", "_")


def validated_options(data):
    gain = parse_float(data.get("gain", "1.0e7"), "Gain")
    quantile = parse_float(data.get("quantile", "1.0"), "X quantile")
    bins = parse_int(data.get("bins", "400"), "Bins")
    xmin = parse_float(data.get("xmin", "0"), "X min")
    xmax = parse_float(data.get("xmax", "-1"), "X max")
    clock = parse_float(data.get("clock", "125.0e6"), "TTT clock Hz")

    if gain <= 0:
        raise ValueError("Gain must be greater than 0.")
    if not (0 < quantile <= 1):
        raise ValueError("X quantile must be greater than 0 and less than or equal to 1.")
    if bins <= 0:
        raise ValueError("Bins must be a positive integer.")
    if xmax != -1 and xmax <= xmin:
        raise ValueError("X max must be -1 for full range or greater than X min.")
    if clock <= 0:
        raise ValueError("TTT clock Hz must be greater than 0.")

    return {
        "gain": format_number(gain),
        "quantile": format_number(quantile),
        "bins": str(bins),
        "xmin": format_number(xmin),
        "xmax": format_number(xmax),
        "clock": format_number(clock),
    }


def parse_float(value, label):
    try:
        return float(str(value).strip())
    except ValueError as exc:
        raise ValueError(f"{label} must be a number.") from exc


def parse_int(value, label):
    try:
        text = str(value).strip()
        number = int(text)
    except ValueError as exc:
        raise ValueError(f"{label} must be an integer.") from exc
    if str(number) != text:
        raise ValueError(f"{label} must be an integer.")
    return number


def format_number(value):
    return f"{value:.12g}"


def register_images(image_paths):
    IMAGE_REGISTRY.clear()
    registered = []
    for idx, (title, path) in enumerate(image_paths):
        resolved = Path(path).expanduser().resolve()
        if resolved.suffix.lower() != ".png":
            continue
        token = f"plot{idx}"
        IMAGE_REGISTRY[token] = resolved
        registered.append((title, token, resolved))
    return registered


def main():
    host = "127.0.0.1"
    port = 8765
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Open this URL in your browser: http://{host}:{port}", flush=True)
    print("Press Ctrl+C to stop.", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
