"""Instagram video indirici: bağlantıyı alır, videoyu hazırlar, dosyayı tarayıcıya verir."""
import hmac
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
from datetime import timedelta
from pathlib import Path

from flask import Flask, abort, jsonify, redirect, render_template, request, send_file, session, url_for
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

PASSWORD = os.environ.get("APP_PASSWORD", "")
if not PASSWORD:
    raise SystemExit("APP_PASSWORD ortam değişkeni gerekli.")

KEEP_SECONDS = 15 * 60
MAX_BYTES = 500 * 1024 * 1024
MAX_VIDEOS = 20
LINK = re.compile(
    r"https?://(?:www\.|m\.)?instagram\.com/(?:[A-Za-z0-9_.]+/)?(p|reel|reels|tv)/([A-Za-z0-9_-]{5,64})(?![A-Za-z0-9_-])"
)

app = Flask(__name__)
app.config.update(
    # Parola değişince açık oturumlar da düşer.
    SECRET_KEY=os.environ.get("SECRET_KEY", secrets.token_hex(32)) + PASSWORD,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")),
    PERMANENT_SESSION_LIFETIME=timedelta(days=90),
    MAX_CONTENT_LENGTH=16 * 1024,
)

ROOT = Path(tempfile.mkdtemp(prefix="indirici-"))
files: dict[str, tuple[Path, float]] = {}
lock = threading.Lock()
slots = threading.BoundedSemaphore(2)


def clean_link(text):
    """Metindeki ilk Instagram gönderisini bulur; başka hiçbir adres kabul edilmez."""
    m = LINK.search(text or "")
    if not m:
        return None
    kind = "reel" if m[1] == "reels" else m[1]
    return f"https://www.instagram.com/{kind}/{m[2]}/"


def cleanup():
    now = time.time()
    with lock:
        for token in [t for t, (_, born) in files.items() if now - born > KEEP_SECONDS]:
            files.pop(token)
        live = {path.parent for path, _ in files.values()}
    for folder in ROOT.iterdir():
        try:
            if folder not in live and now - folder.stat().st_mtime > KEEP_SECONDS:
                shutil.rmtree(folder, ignore_errors=True)
        except FileNotFoundError:
            pass


def fetch(link):
    folder = Path(tempfile.mkdtemp(dir=ROOT))
    options = {
        "format": "bv*+ba/b",
        # H.264 + AAC: iPhone, Mac ve Windows'ta ek program olmadan açılır.
        "format_sort": ["vcodec:h264", "res", "acodec:aac"],
        "merge_output_format": "mp4",
        "outtmpl": str(folder / "instagram-%(id)s.%(ext)s"),
        "max_filesize": MAX_BYTES,
        "playlistend": MAX_VIDEOS,
        "socket_timeout": 20,
        "retries": 2,
        "quiet": True,
        "noprogress": True,
        "cachedir": False,
    }
    try:
        with YoutubeDL(options) as ydl:
            ydl.download([link])
        videos = sorted(folder.glob("*.mp4"))
        if not videos:
            raise DownloadError("no video")
        return videos
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def explain(error):
    text = str(error).lower()
    if "no video" in text:
        return "Bu gönderide indirilebilir bir video bulunamadı."
    if "429" in text or "rate" in text and "limit" in text:
        return "Instagram şu an çok fazla istek aldığını söylüyor. Biraz sonra yeniden deneyin."
    if any(s in text for s in ("empty media", "login", "not granting", "403", "401", "private")):
        return ("Instagram bu videoyu girişsiz vermedi. Hesap gizli olabilir, gönderi kısıtlı olabilir "
                "ya da Instagram bu sunucuyu engelliyor olabilir.")
    return "Video alınamadı. Bağlantıyı kontrol edip yeniden deneyin."


@app.before_request
def guard():
    if request.endpoint in {"login", "health", "static"} or session.get("ok"):
        return None
    if request.path.startswith("/api/"):
        return jsonify(error="Oturum kapanmış. Sayfayı yenileyip parolayı girin."), 401
    return redirect(url_for("login", url=clean_link(request.args.get("url")) or None))


@app.after_request
def headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/saglik")
def health():
    return "ok"


@app.route("/giris", methods=["GET", "POST"])
def login():
    link = clean_link(request.args.get("url"))
    wrong = False
    if request.method == "POST":
        if hmac.compare_digest(request.form.get("parola", "").encode(), PASSWORD.encode()):
            session.permanent = True
            session["ok"] = True
            return redirect(url_for("home", url=link))
        time.sleep(1)
        wrong = True
    return render_template("page.html", login=True, wrong=wrong), 401 if wrong else 200


@app.get("/")
def home():
    return render_template("page.html", login=False, link=clean_link(request.args.get("url")) or "")


@app.post("/api/hazirla")
def prepare():
    body = request.get_json(silent=True)
    link = clean_link(str(body.get("url", ""))) if isinstance(body, dict) else None
    if not link:
        return jsonify(error="Bu bir Instagram video bağlantısı değil."), 400
    cleanup()
    if not slots.acquire(timeout=30):
        return jsonify(error="Sunucu meşgul. Birazdan yeniden deneyin."), 503
    try:
        videos = fetch(link)
    except Exception as error:
        app.logger.warning("indirme hatasi: %s", error)
        return jsonify(error=explain(error)), 502
    finally:
        slots.release()
    result = []
    with lock:
        for path in videos:
            token = secrets.token_urlsafe(24)
            files[token] = (path, time.time())
            result.append({"name": path.name, "size": path.stat().st_size, "href": f"/api/dosya/{token}"})
    return jsonify(files=result)


@app.get("/api/dosya/<token>")
def download(token):
    with lock:
        entry = files.get(token)
    if not entry or not entry[0].is_file():
        abort(404)
    return send_file(entry[0], mimetype="video/mp4", as_attachment=True, download_name=entry[0].name)
