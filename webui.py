# -*- coding: utf-8 -*-
"""
Flask Web UI for CNC Light Scan
Reconstructed to fix syntax errors and restore core routes.
"""

from __future__ import annotations

from flask import Flask, render_template, request, redirect, url_for, send_from_directory, flash, Response, jsonify, session, render_template_string
import os, io, json, math, threading, time, uuid, traceback
import numpy as np
from collections import OrderedDict
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd
try:
    from pyproj import Transformer
except Exception:
    Transformer = None

from src.config import AppConfig
from src.grbl import Grbl
from src.scanner import RasterScanner
from src.sensor_arduino import SensorArduino
from src.sensor_camera import SensorCamera
from src.visualize import cad_extent_xy
from src.calibration import fit_similarity, save_similarity

app = Flask(__name__)
app.secret_key = "cnc-light-scan"
BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = BASE
UP = os.path.join(ROOT, "uploads")
OUT = os.path.join(ROOT, "out")
STATIC = os.path.join(ROOT, "static")
os.makedirs(UP, exist_ok=True)
os.makedirs(OUT, exist_ok=True)
os.makedirs(STATIC, exist_ok=True)
STATE = os.path.join(ROOT, "cal_state.json")


# Accepted CAD extensions (in preference order)
CAD_EXTS = (".glb", ".gltf", ".stl", ".obj")


def _pick_cad_file() -> str | None:
    """Pick a CAD file preferring GLB/GLTF, then STL, then OBJ.
    Within the same extension, choose the most recently modified.
    Returns just the file name (not the full path) or None.
    """
    try:
        pref = {".glb": 0, ".gltf": 1, ".stl": 2, ".obj": 3}
        entries = []
        for name in os.listdir(UP):
            if not isinstance(name, str):
                continue
            low = name.lower()
            if any(low.endswith(ext) for ext in CAD_EXTS):
                p = os.path.join(UP, name)
                try:
                    mtime = os.path.getmtime(p)
                except Exception:
                    mtime = 0.0
                ext = os.path.splitext(low)[1]
                entries.append((pref.get(ext, 99), -mtime, name))
        if not entries:
            return None
        entries.sort()
        return entries[0][2]
    except Exception:
        return None


# --- Jinja filters ---
@app.template_filter('fix_kr')
def jinja_fix_kr(s: str):
    try:
        return s
    except Exception:
        return s


# Persistent GRBL connection (reuse between requests)
GRBL_CONN: Grbl | None = None

def _get_grbl(cfg: AppConfig) -> Grbl:
    global GRBL_CONN
    try:
        if GRBL_CONN and getattr(GRBL_CONN, "ser", None) and GRBL_CONN.ser.is_open:
            return GRBL_CONN
    except Exception:
        GRBL_CONN = None
    GRBL_CONN = Grbl(cfg.ports.GRBL_PORT, cfg.ports.BAUD)
    GRBL_CONN.open()
    return GRBL_CONN


# --- Live scan state (for real-time UI) ---
_SCAN_LOCK = threading.Lock()
_SCAN_STATE = {
    "running": False,
    "x": None,
    "y": None,
    "val": None,
    "count": 0,
    "total": 0,
    "start_ts": None,
    "last_ts": None,
    "msg": None,
}


def _scan_state_reset(total: int):
    with _SCAN_LOCK:
        _SCAN_STATE.update({
            "running": True,
            "x": None,
            "y": None,
            "val": None,
            "count": 0,
            "total": int(total or 0),
            "start_ts": time.time(),
            "last_ts": None,
            "msg": None,
        })


def _scan_state_update(x=None, y=None, val=None, inc: int = 0, msg: str | None = None):
    with _SCAN_LOCK:
        if x is not None: _SCAN_STATE["x"] = float(x)
        if y is not None: _SCAN_STATE["y"] = float(y)
        if val is not None: _SCAN_STATE["val"] = float(val)
        if inc:
            try: _SCAN_STATE["count"] = int(_SCAN_STATE.get("count", 0)) + int(inc)
            except Exception: _SCAN_STATE["count"] = int(inc)
        if msg is not None: _SCAN_STATE["msg"] = str(msg)
        _SCAN_STATE["last_ts"] = time.time()


def _scan_state_finish(msg: str | None = None):
    with _SCAN_LOCK:
        _SCAN_STATE["running"] = False
        _SCAN_STATE["msg"] = msg or _SCAN_STATE.get("msg")


# --- Simulation helpers (for dry-run without hardware) ---
class MockGrbl:
    def __init__(self):
        self._pos = [0.0, 0.0, 0.0]
        self.ser = None

    def open(self):
        pass

    def close(self):
        pass

    def send(self, _cmd: str):
        pass

    def wait_ok(self):
        pass

    def move_linear(self, x=None, y=None, z=None, feed=None):
        if x is not None:
            self._pos[0] = float(x)
        if y is not None:
            self._pos[1] = float(y)
        if z is not None:
            self._pos[2] = float(z)

    def set_work_zero_here(self, axes: str = "XY"):
        pass

    def home(self):
        self._pos = [0.0, 0.0, 0.0]

    def coolant_on(self):
        pass

    def coolant_off(self):
        pass

    def get_wpos(self):
        return tuple(self._pos)


class DummySensor:
    def open(self):
        pass

    def close(self):
        pass

    def read_once(self) -> float:
        return 0.0


def _save_heatmap_png(csv_path: str, cad_path: str | None, out_png: str):
    df = pd.read_csv(csv_path)
    pivot = df.pivot_table(index="y", columns="x", values="value")
    Xmin, Xmax = pivot.columns.min(), pivot.columns.max()
    Ymin, Ymax = pivot.index.min(), pivot.index.max()

    plt.figure()
    plt.imshow(pivot.values, origin="lower",
               extent=[Xmin, Xmax, Ymin, Ymax], aspect="auto")
    plt.colorbar(label="Sensor")
    plt.xlabel("X (mm)")
    plt.ylabel("Y (mm)")
    plt.title("Light Map (CNC-3018)")

    try:
        if os.path.exists(STATE):
            with open(STATE, "r", encoding="utf-8") as f:
                st = json.load(f)
            base = st.get("base")
            W = st.get("width")
            H = st.get("height")
            if base and W is not None and H is not None:
                bx, by = float(base[0]), float(base[1])
                xs = [bx, bx+W, bx+W, bx, bx]
                ys = [by, by, by+H, by+H, by]
                plt.plot(xs, ys, linewidth=1.2)
            elif cad_path:
                try:
                    ext = cad_extent_xy(cad_path)
                    if ext:
                        xmin,xmax,ymin,ymax = ext
                        xs = [xmin, xmax, xmax, xmin, xmin]
                        ys = [ymin, ymin, ymax, ymax, ymin]
                        plt.plot(xs, ys, linewidth=1.2)
                except Exception:
                    pass
    except Exception:
        pass

    plt.tight_layout()
    plt.savefig(out_png, dpi=120)
    plt.close()


# --- Calibration session helpers ---
def _cal_default():
    return {
        "width": 100.0,
        "height": 80.0,
        "pts": {"lb": None, "lt": None, "rt": None, "rb": None},
        "mode": None,
        "mpos0": None,
        "base": None,
    }


def _get_cal():
    cal = session.get("cal_tmp")
    if not isinstance(cal, dict) or "pts" not in cal:
        cal = _cal_default()
        session["cal_tmp"] = cal
    return cal


def _set_cal(cal):
    session["cal_tmp"] = cal
    try:
        session.modified = True
    except Exception:
        pass


def _save_cal_state(cal):
    try:
        data = {
            "base": cal.get("base"),
            "mpos0": cal.get("mpos0"),
            "mode": cal.get("mode"),
            "pts": cal.get("pts"),
            "width": cal.get("width"),
            "height": cal.get("height"),
        }
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass


def _load_cal_state():
    try:
        if os.path.exists(STATE):
            with open(STATE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        return None
    return None


# --- Pages ---
@app.route("/lang/<code>")
def set_lang(code: str):
    """Set UI language in session and return to the previous page.
    Supports 'en' and 'ko' (default fallback to 'ko').
    """
    try:
        code = (code or "").lower()
    except Exception:
        code = ""
    session["lang"] = (
        "en" if code.startswith("en") else (
        "ja" if code.startswith("ja") else "ko")
    )
    ref = request.headers.get("Referer")
    try:
        return redirect(ref or url_for("index"))
    except Exception:
        return redirect(url_for("index"))
@app.route("/", methods=["GET"])
def index():
    cfg = AppConfig()
    try:
        grbl_connected = bool(GRBL_CONN and getattr(GRBL_CONN, "ser", None) and GRBL_CONN.ser.is_open)
    except Exception:
        grbl_connected = False
    try:
        cad_name = _pick_cad_file()
    except Exception:
        cad_name = None
    csv_name = "scan_result.csv" if os.path.exists(os.path.join(OUT, "scan_result.csv")) else None
    status = {
        "grbl_connected": grbl_connected,
        "grbl_port": cfg.ports.GRBL_PORT,
        "last_scan_mock": False,
        "cad": cad_name,
        "csv": csv_name,
    }
    # Use the modern UI as the main index
    lang = session.get("lang", "ko")
    if lang == "en":
        tmpl = "index_en.html"
    elif lang == "ja":
        tmpl = "index_ja.html"
    else:
        tmpl = "index.html"
    return render_template(tmpl, status=status)


@app.route("/ui", methods=["GET"])
@app.route("/ko/main", methods=["GET"])
def index_modern():
    """Modern styled UI that keeps existing functionality.
    Mirrors data from index() and renders templates/index_modern.html
    """
    cfg = AppConfig()
    try:
        grbl_connected = bool(GRBL_CONN and getattr(GRBL_CONN, "ser", None) and GRBL_CONN.ser.is_open)
    except Exception:
        grbl_connected = False
    try:
        cad_name = _pick_cad_file()
    except Exception:
        cad_name = None
    csv_name = "scan_result.csv" if os.path.exists(os.path.join(OUT, "scan_result.csv")) else None
    status = {
        "grbl_connected": grbl_connected,
        "grbl_port": cfg.ports.GRBL_PORT,
        "last_scan_mock": False,
        "cad": cad_name,
        "csv": csv_name,
    }
    lang = session.get("lang", "ko")
    if lang == "en":
        tmpl = "index_en.html"
    elif lang == "ja":
        tmpl = "index_ja.html"
    else:
        tmpl = "index.html"
    return render_template(tmpl, status=status)


@app.route("/upload", methods=["POST"])
def upload():
    f = request.files.get("cad")
    if not f or not f.filename:
        flash("파일이 선택되지 않았습니다.")
        return redirect(url_for("index"))
    name = os.path.basename(f.filename)
    if not name.lower().endswith((".glb", ".stl", ".obj")):
        flash("GLB/STL/OBJ 파일만 가능합니다.")
        return redirect(url_for("index"))
    save_path = os.path.join(UP, name)
    f.save(save_path)
    flash(f"업로드 완료: {name}")
    return redirect(url_for("index"))


@app.route("/upload2", methods=["POST"])
def upload2():
    """Upload CAD and also create an STL fallback for the viewer."""
    f = request.files.get("cad")
    if not f or not f.filename:
        flash("파일이 선택되지 않았습니다.")
        return redirect(url_for("index"))
    name = os.path.basename(f.filename)
    if not name.lower().endswith((".glb", ".stl", ".obj", ".gltf")):
        flash("GLB/STL/OBJ만 지원합니다.")
        return redirect(url_for("index"))
    save_path = os.path.join(UP, name)
    f.save(save_path)
    # Try to create STL sibling
    try:
        base, ext = os.path.splitext(save_path)
        ext = ext.lower()
        if ext in (".glb", ".gltf", ".obj"):
            import trimesh
            mesh = trimesh.load(save_path, force="mesh")
            if not hasattr(mesh, 'vertices') and hasattr(mesh, 'dump'):
                mesh = mesh.dump().sum()
            mesh.export(base + ".stl")
    except Exception:
        pass
    flash(f"업로드 완료: {name}")
    return redirect(url_for("index"))


@app.route("/zero", methods=["GET", "POST"])
def zero():
    cfg = AppConfig()
    pos = None
    last = None
    # Reset calibration on fresh GET
    if request.method == "GET":
        cal = _cal_default()
        _set_cal(cal)
    cal = _get_cal()

    if request.method == "POST":
        action = request.form.get("action", "").strip()
        step = float(request.form.get("step", "1"))
        axis = request.form.get("axis", "")
        try:
            grbl = _get_grbl(cfg)

            if action == "home":
                grbl.home(); last = "Homed"
            elif action == "jog":
                dx = dy = dz = 0.0
                val = step
                if request.form.get("dir") == "-":
                    val = -val
                if axis == "X": dx = val
                if axis == "Y": dy = val
                if axis == "Z": dz = val
                grbl.send("G91"); grbl.wait_ok()
                parts = ["G0"]
                if dx: parts.append(f"X{dx:.3f}")
                if dy: parts.append(f"Y{dy:.3f}")
                if dz: parts.append(f"Z{dz:.3f}")
                grbl.send(" ".join(parts)); grbl.wait_ok()
                grbl.send("G90"); grbl.wait_ok()
                last = f"Jog {axis}{'+' if val>0 else '-'} {abs(step)}mm"
            elif action == "set_zero_xyz":
                grbl.set_work_zero_here("XYZ"); last = "Set WCS XYZ=0"
            elif action == "set_zero_xy":
                grbl.set_work_zero_here("XY"); last = "Set WCS XY=0"
            elif action == "set_zero_z":
                grbl.set_work_zero_here("Z"); last = "Set WCS Z=0"
            elif action == "goto_zero":
                grbl.move_linear(x=0, y=0); last = "Go to X0 Y0"
            elif action == "safe_z":
                grbl.move_linear(z=cfg.motion.z_safe); last = f"Go Z to safe {cfg.motion.z_safe}"
            elif action == "scan_z":
                grbl.move_linear(z=cfg.motion.z_scan, feed=cfg.motion.feed_z); last = f"Go Z to scan {cfg.motion.z_scan}"
            elif action == "led_on":
                grbl.coolant_on(); last = "LED on (M8)"
            elif action == "led_off":
                grbl.coolant_off(); last = "LED off (M9)"
            elif action == "disconnect":
                try:
                    if getattr(grbl, "ser", None) and grbl.ser.is_open:
                        grbl.close()
                finally:
                    global GRBL_CONN
                    GRBL_CONN = None
                last = "Disconnected GRBL"
            elif action == "cal_reset":
                cal = {"width": float(request.form.get("width", cal.get("width") or 0) or 0),
                       "height": float(request.form.get("height", cal.get("height") or 0) or 0),
                       "pts": {"lb": None, "lt": None, "rt": None, "rb": None},
                       "mode": None, "mpos0": None, "base": None}
                _set_cal(cal); last = "Calibration reset"
            elif action == "cal_set_wh":
                cal["width"] = float(request.form.get("width", cal["width"]))
                cal["height"] = float(request.form.get("height", cal["height"]))
                _set_cal(cal); _save_cal_state(cal); last = f"Set WH to {cal['width']} x {cal['height']} mm"
            elif action == "cal_measure_wh":
                pts = cal.get("pts", {}) or {}
                width_vals = []
                height_vals = []
                def dist(a, b):
                    return math.hypot(b[0]-a[0], b[1]-a[1])
                if pts.get("lb") and pts.get("rb"): width_vals.append(dist(pts["lb"], pts["rb"]))
                if pts.get("lt") and pts.get("rt"): width_vals.append(dist(pts["lt"], pts["rt"]))
                if pts.get("lb") and pts.get("lt"): height_vals.append(dist(pts["lb"], pts["lt"]))
                if pts.get("rb") and pts.get("rt"): height_vals.append(dist(pts["rb"], pts["rt"]))
                if width_vals: cal["width"] = float(sum(width_vals)/len(width_vals))
                if height_vals: cal["height"] = float(sum(height_vals)/len(height_vals))
                _set_cal(cal); _save_cal_state(cal)
                last = f"Measured WH: {cal['width']:.3f} x {cal['height']:.3f} mm"
            elif action == "cal_cap":
                corner = request.form.get("corner", "").lower()
                # LB: always set WCS XY=0 and store (0,0)
                if corner == "lb":
                    try:
                        grbl.set_work_zero_here("XY")
                    except Exception:
                        pass
                    p = (0.0, 0.0, 0.0)
                    cal["base"] = [0.0, 0.0]
                    cal["mode"] = "WPOS"
                    # Also record machine position at LB to allow fallback with MPos later
                    try:
                        _w, _m = grbl.get_positions()
                        if _m:
                            cal["mpos0"] = [float(_m[0]), float(_m[1]), float(_m[2])]
                    except Exception:
                        pass
                else:
                    if cal.get("base") is None:
                        last = "Capture LB first to set baseline."
                        _set_cal(cal)
                        raise RuntimeError(last)
                    p = None
                    mpos = None
                    try:
                        # Try to get both WPos and MPos in one status read
                        w, mpos = grbl.get_positions()
                        if w is not None:
                            p = w
                    except Exception:
                        p = None
                    # If WPos unavailable but we have machine pos and LB machine zero, compute relative
                    if p is None and (mpos is not None) and isinstance(cal.get("mpos0"), list) and len(cal.get("mpos0")) >= 2:
                        try:
                            m0 = cal.get("mpos0")
                            px = float(mpos[0]) - float(m0[0])
                            py = float(mpos[1]) - float(m0[1])
                            p = (px, py, 0.0)
                        except Exception:
                            p = None
                    if p is None:
                        raise RuntimeError("WPos unavailable; home or set WCS.")
                (cal.setdefault("pts", {}))[corner] = [float(p[0]), float(p[1])]
                _set_cal(cal); _save_cal_state(cal)
                last = f"Captured {corner.upper()} at WPos: X{p[0]:.3f}, Y{p[1]:.3f}"
            elif action == "cal_goto":
                corner = request.form.get("corner", "").lower()
                pts = cal.get("pts", {}) or {}
                if corner not in ("lb","lt","rt","rb"):
                    raise RuntimeError("Unknown corner")
                p = pts.get(corner)
                if not p:
                    raise RuntimeError(f"Corner {corner.upper()} not captured")
                # Move in XY to the saved WCS coordinates
                grbl.move_linear(x=float(p[0]), y=float(p[1]), feed=int(AppConfig().motion.feed_xy))
                last = f"Moved to {corner.upper()} (X{p[0]:.3f}, Y{p[1]:.3f})"
            elif action == "cal_set_zero_lb":
                # Move to saved LB (if available) and set XY=0; also rebase stored points so LB becomes (0,0)
                pts = cal.get("pts", {}) or {}
                lb = pts.get("lb")
                if lb:
                    try:
                        grbl.move_linear(x=float(lb[0]), y=float(lb[1]), feed=int(AppConfig().motion.feed_xy))
                    except Exception:
                        pass
                try:
                    grbl.set_work_zero_here("XY")
                except Exception:
                    pass
                # Rebase stored points so they remain consistent with new WCS
                try:
                    if lb:
                        ox, oy = float(lb[0]), float(lb[1])
                        for k in ("lb","lt","rt","rb"):
                            p = pts.get(k)
                            if p:
                                pts[k] = [float(p[0]) - ox, float(p[1]) - oy]
                        cal["pts"] = pts
                except Exception:
                    pass
                cal["base"] = [0.0, 0.0]
                _set_cal(cal); _save_cal_state(cal)
                last = "Set XY=0 at LB and rebased points"
        except Exception as e:
            last = last or f"Action error: {e}"
            try:
                _set_cal(cal)
            except Exception:
                pass

    # Position for display
    try:
        grbl = _get_grbl(cfg)
        pos = grbl.get_wpos()
    except Exception:
        pos = None
    lang = session.get("lang", "ko")
    if lang == "en":
        tmpl = "zero_en.html"
    elif lang == "ja":
        tmpl = "zero_ja.html"
    else:
        tmpl = "zero.html"
    return render_template(tmpl, cfg=cfg, cal=cal, pos=pos, last=last)


@app.route("/zero/state")
def zero_state():
    cal = _get_cal()
    try:
        return jsonify(cal)
    except Exception:
        return jsonify({})


@app.route("/scan", methods=["POST"])
def scan():
    sensor_backend = request.form.get("sensor", "arduino")
    simulate = request.form.get("simulate") in ("1", "on", "true", "True")
    if _SCAN_STATE.get("running"):
        flash("Scan already running")
        return redirect(url_for("index"))

    cfg = AppConfig()
    cfg.sensor_backend = sensor_backend

    # Load saved LB base and W/H into cfg
    try:
        state = _load_cal_state()
        if state:
            if state.get("width") is not None:
                cfg.area.width = float(state.get("width"))
            if state.get("height") is not None:
                cfg.area.height = float(state.get("height"))
            base = state.get("base")
            if isinstance(base, (list, tuple)) and len(base) >= 2 and base[0] is not None and base[1] is not None:
                cfg.area.x0 = float(base[0])
                cfg.area.y0 = float(base[1])
    except Exception:
        pass

    # CAD path and meta (write once before scan)
    cad_name = _pick_cad_file()
    cfg.cad_path = os.path.join(UP, cad_name) if cad_name else None
    csv_out = os.path.join(OUT, "scan_result.csv")
    cfg.out_csv = csv_out

    def _prepare_meta_file():
        try:
            cad_ext = cad_extent_xy(cfg.cad_path) if cfg.cad_path else None
            meta = {"cad": None, "physical": None, "uniform_scale": None}
            # CAD bounds (include Z for orientation mapping in viewer)
            bbox = None
            try:
                if cfg.cad_path:
                    import trimesh
                    mesh = trimesh.load(cfg.cad_path, force="mesh")
                    if not hasattr(mesh, "bounds"):
                        mesh = mesh.dump().sum()
                    (xmin,ymin,zmin),(xmax,ymax,zmax) = mesh.bounds
                    bbox = [[float(xmin),float(ymin),float(zmin)],[float(xmax),float(ymax),float(zmax)]]
            except Exception:
                bbox = None
            if cad_ext is not None:
                xmin,xmax,ymin,ymax = cad_ext
                cad_w = float(xmax - xmin)
                cad_h = float(ymax - ymin)
                meta["cad"] = {
                    "path": os.path.basename(cfg.cad_path) if cfg.cad_path else None,
                    "extent": [xmin, xmax, ymin, ymax],
                    "width": cad_w,
                    "height": cad_h,
                }
                if bbox is not None:
                    meta["cad"]["bbox"] = bbox
            bx = float(getattr(cfg.area, 'x0', 0.0)); by = float(getattr(cfg.area, 'y0', 0.0))
            pw = float(getattr(cfg.area, 'width', 0.0)); ph = float(getattr(cfg.area, 'height', 0.0))
            meta["physical"] = {"base": [bx, by], "width": pw, "height": ph}
            if meta.get("cad") and pw > 0 and ph > 0 and meta["cad"]["width"] > 0 and meta["cad"]["height"] > 0:
                sx = pw / meta["cad"]["width"]; sy = ph / meta["cad"]["height"]
                meta["uniform_scale"] = float((sx + sy) / 2.0)
            try:
                from src.calibration import load_similarity
                sim = load_similarity(cfg.calib_file)
                meta["similarity"] = {"s": float(sim.s), "R": getattr(sim,'R').tolist(), "t": getattr(sim,'t').reshape(-1).tolist()}
            except Exception:
                pass
            with open(os.path.join(STATIC, "scan_meta.json"), "w", encoding="utf-8") as f:
                json.dump(meta, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _bg_scan_job():
        # Prepare meta for overlay
        _prepare_meta_file()
        total = int(max(1, int(cfg.grid.nx)) * max(1, int(cfg.grid.ny)))
        _scan_state_reset(total)
        # Use persistent GRBL; simulate only affects the sensor
        try:
            grbl = _get_grbl(cfg)
        except Exception:
            grbl = MockGrbl()

        if simulate:
            sensor = DummySensor()
        else:
            if sensor_backend == "arduino":
                sensor = SensorArduino(cfg.ports.SENSOR_PORT, cfg.ports.BAUD)
            elif sensor_backend == "camera":
                sensor = SensorCamera(index=cfg.camera.index, width=cfg.camera.width, height=cfg.camera.height, roi=cfg.camera.roi)
            else:
                sensor = DummySensor()

        try:
            if hasattr(sensor, "open"):
                try: sensor.open()
                except Exception:
                    sensor = DummySensor()
                    try: sensor.open()
                    except Exception: pass

            def _on_live(x, y, v):
                _scan_state_update(x=x, y=y, val=v, inc=1)

            scanner = RasterScanner(grbl, sensor, cfg)
            result = scanner.scan(live_callback=_on_live)
            result.df.to_csv(csv_out, index=False)
            _save_heatmap_png(csv_out, cfg.cad_path, os.path.join(STATIC, "heatmap.png"))
            _scan_state_finish(msg="complete")
        except Exception as e:
            _scan_state_finish(msg=f"failed: {e}")
        finally:
            try:
                if hasattr(sensor, "close"): sensor.close()
            except Exception:
                pass

    # Launch background scan thread
    th = threading.Thread(target=_bg_scan_job, daemon=True)
    th.start()
    flash("Scan started")
    return redirect(url_for("index"))


@app.route("/download/<path:name>")
def download(name):
    folder = OUT if name.endswith(".csv") else STATIC
    return send_from_directory(folder, name, as_attachment=True)


@app.route("/uploads/<path:name>")
def serve_upload(name):
    return send_from_directory(UP, name, as_attachment=False)


@app.route("/scan/state")
def scan_state():
    with _SCAN_LOCK:
        return jsonify(dict(_SCAN_STATE))


# --- Camera preview endpoints ---
@app.route("/camera/probe")
def camera_probe():
    indices = []
    try:
        import cv2  # local import to avoid hard dependency at startup
        try:
            cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        except Exception:
            pass
        # Try a small range to avoid long delays and warnings
        for i in range(0, 6):
            cap = None
            try:
                # Try default backend first to avoid DSHOW warnings on some systems
                cap = cv2.VideoCapture(i)
                if not cap or not cap.isOpened():
                    if cap: cap.release()
                    # Fallback to DirectShow on Windows
                    cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
                if cap and cap.isOpened():
                    indices.append(i)
            finally:
                try:
                    if cap: cap.release()
                except Exception:
                    pass
        return jsonify({"indices": indices, "ok": True})
    except Exception as e:
        return jsonify({"indices": indices, "ok": False, "msg": str(e)})


def _generate_mjpeg_stream(camera_index):
    """Generator function for MJPEG streaming"""
    try:
        import cv2
        try:
            cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        except Exception:
            pass
    except Exception:
        return

    cap = None
    try:
        # Try default backend first
        cap = cv2.VideoCapture(camera_index)
        if not cap or not cap.isOpened():
            if cap: cap.release()
            cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
        if not cap or not cap.isOpened():
            return

        try:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH,  640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        except Exception:
            pass

        # Warmup
        for _ in range(2):
            cap.read()

        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                break

            ok, buf = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if not ok:
                break

            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + buf.tobytes() + b'\r\n')
    finally:
        try:
            if cap:
                cap.release()
        except Exception:
            pass


@app.route("/camera/stream")
def camera_stream():
    try:
        idx = int(request.args.get("index", "0"))
    except Exception:
        idx = 0

    return Response(_generate_mjpeg_stream(idx),
                    mimetype='multipart/x-mixed-replace; boundary=frame')


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=True)
