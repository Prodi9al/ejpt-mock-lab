import os
from flask import Flask, Response, jsonify, request

app = Flask(__name__)


@app.get("/health")
def health():
    return "OK\n", 200


@app.get("/")
def index():
    return jsonify({
        "service": "Internal HR & Asset API",
        "version": "1.2.4",
    })


@app.get("/api/v1/")
def api_root():
    return jsonify({
        "resources": ["assets", "export"],
    })


@app.get("/api/v1/assets")
def assets():
    return jsonify({
        "assets": [
            {"host": "dmz-web", "ip": "10.10.20.10", "role": "DMZ Pivot"},
            {"host": "int-linux", "ip": "10.10.20.20", "role": "FTP & Asset Staging"},
            {"host": "int-win", "ip": "10.10.20.30", "role": "Windows File & Backup Server"},
        ]
    })


@app.get("/api/v1/export")
def export_file():
    name = request.args.get("file", "assets.json")
    path = os.path.join("/opt/asset-api/exports", name)
    try:
        with open(path, "r") as f:
            return Response(f.read(), mimetype="text/plain")
    except OSError:
        return jsonify({"error": "File not found"}), 404
