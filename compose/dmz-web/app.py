import os
import subprocess
from flask import Flask, Response, redirect, render_template_string, request, session, url_for

app = Flask(__name__)
app.secret_key = os.environ.get("WEB_SESSION_SECRET", "nexus-portal-session-v1")

PORTAL_USER = os.environ.get("WEB_PORTAL_USER", "portal_admin")
PORTAL_PASS = os.environ.get("WEB_PORTAL_PASS", "changeme")

LOGIN_HTML = """
<!doctype html><html><head><title>NexusOps Portal</title></head><body>
<h2>NexusOps Internal Portal</h2>
{% if error %}<p style="color:red">{{ error }}</p>{% endif %}
<form method="post">
  <label>Username: <input name="username"></label><br>
  <label>Password: <input type="password" name="password"></label><br>
  <button type="submit">Sign In</button>
</form></body></html>
"""

DIAG_HTML = """
<!doctype html><html><head><title>NexusOps Diagnostics</title></head><body>
<h2>Network Connectivity Check</h2>
<form method="post">
  <label>Target Host: <input name="host" value="{{ host }}"></label>
  <button type="submit">Ping</button>
</form>
{% if output %}<pre>{{ output }}</pre>{% endif %}
</body></html>
"""


@app.get("/health")
def health():
    return "OK\n", 200


@app.get("/")
def index():
    return "<h1>NexusOps Corporate Gateway</h1><p>Authorized personnel only.</p>", 200


@app.get("/robots.txt")
def robots():
    return Response("User-agent: *\nDisallow: /portal\nDisallow: /backup/\n", mimetype="text/plain")


@app.get("/backup/notes.txt")
def backup_notes():
    with open("/var/www/nexus/backup/notes.txt", "r") as f:
        return Response(f.read(), mimetype="text/plain")


@app.route("/portal", methods=["GET", "POST"])
def portal_login():
    error = None
    if request.method == "POST":
        u = request.form.get("username", "")
        p = request.form.get("password", "")
        if u == PORTAL_USER and p == PORTAL_PASS:
            session["authed"] = True
            return redirect(url_for("portal_diag"))
        error = "Invalid credentials."
    return render_template_string(LOGIN_HTML, error=error)


@app.route("/portal/diag", methods=["GET", "POST"])
def portal_diag():
    if not session.get("authed"):
        return redirect(url_for("portal_login"))
    host = "127.0.0.1"
    output = ""
    if request.method == "POST":
        host = request.form.get("host", "127.0.0.1")
        try:
            output = subprocess.check_output(
                f"ping -c 1 {host}", shell=True, stderr=subprocess.STDOUT, text=True, timeout=8
            )
        except subprocess.CalledProcessError as e:
            output = e.output
        except subprocess.TimeoutExpired:
            output = "Timed out."
    return render_template_string(DIAG_HTML, host=host, output=output)
