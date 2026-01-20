
import time
import numpy as np
import pandas as pd
from dataclasses import dataclass

from .grbl import Grbl
from .config import AppConfig
from .visualize import cad_extent_xy
from .calibration import load_similarity, Plane

@dataclass
class ScanResult:
    df: pd.DataFrame

class RasterScanner:
    def __init__(self, grbl: Grbl, sensor, cfg: AppConfig):
        self.grbl = grbl
        self.sensor = sensor
        self.cfg = cfg

    def _goto_xy(self, x, y):
        self.grbl.move_linear(x=x, y=y, feed=self.cfg.motion.feed_xy)

    def _set_z(self, z):
        self.grbl.move_linear(z=z, feed=self.cfg.motion.feed_z)

    def _desired_z(self, x, y):
        if self.cfg.plane.enabled:
            # load plane from file
            try:
                import json
                with open(self.cfg.plane_file, "r", encoding="utf-8") as f:
                    d = json.load(f)
                plane = Plane.from_dict(d)
                return plane.z(x, y) + self.cfg.plane.z_offset
            except Exception:
                pass
        return self.cfg.motion.z_scan

    def scan(self, live_callback=None) -> ScanResult:
        a = self.cfg.area; m = self.cfg.motion; off = self.cfg.offsets
        use_sim = False
        sim = None

        # Calibration transform (CAD -> machine) if available
        try:
            sim = load_similarity(self.cfg.calib_file)
            use_sim = True
        except Exception:
            use_sim = False

        # Build grid axes; scan by vertical columns so we start LB and end RB
        if use_sim:
            W = float(self.cfg.area.width)
            H = float(self.cfg.area.height)
            xs = np.linspace(0.0, W, self.cfg.grid.nx)
            ys = np.linspace(0.0, H, self.cfg.grid.ny)

            def map_xy(x, y):
                p = np.array([[x, y]], dtype=float)
                q = sim.apply(p)[0]
                return float(q[0]), float(q[1])
        else:
            xs = np.linspace(a.x0, a.x0 + a.width, self.cfg.grid.nx)
            ys = np.linspace(a.y0, a.y0 + a.height, self.cfg.grid.ny)

            def map_xy(x, y):
                return float(x), float(y)

        rows = []

        if self.cfg.use_grbl_led:
            try: self.grbl.coolant_on()
            except: pass

        # Decide initial direction so we end at RB.
        start_up = (self.cfg.grid.nx % 2 == 0)

        # Move to LB; keep Z if freeze_z is enabled
        x0m, y0m = map_xy(xs[0], ys[0])
        if not getattr(m, 'freeze_z', False):
            self._set_z(m.z_safe)
        self._goto_xy(x0m, y0m)

        for ix in range(self.cfg.grid.nx):
            go_up = (ix % 2 == 0) if start_up else (ix % 2 == 1)
            y_order = ys if go_up else ys[::-1]

            # go to start of column; do not change Z if frozen
            sxm, sym = map_xy(xs[ix], y_order[0])
            self._goto_xy(sxm, sym)
            if not getattr(m, 'freeze_z', False):
                # set Z to desired plane at column start
                z_des = self._desired_z(sxm, sym)
                self._set_z(z_des)

            for y in y_order:
                xm, ym = map_xy(xs[ix], y)
                # XY move with sensor offset compensation
                self._goto_xy(xm - off.sensor_dx, ym - off.sensor_dy)
                # optionally adjust Z per point unless frozen
                if not getattr(m, 'freeze_z', False):
                    z_des = self._desired_z(xm, ym)
                    self._set_z(z_des)

                time.sleep(m.dwell_s)
                try:
                    reader = getattr(self.sensor, "read_mean", None)
                    if callable(reader):
                        val = float(reader())
                    else:
                        val = float(self.sensor.read_once())
                except Exception:
                    val = float('nan')
                rows.append({"x": float(xm), "y": float(ym), "value": val})
                if live_callback:
                    try: live_callback(float(xm), float(ym), float(val))
                    except: pass

        # return to safe unless Z is frozen
        if not getattr(m, 'freeze_z', False):
            self._set_z(m.z_safe)

        if self.cfg.use_grbl_led:
            try: self.grbl.coolant_off()
            except: pass

        df = pd.DataFrame(rows, columns=["x","y","value"])
        return ScanResult(df=df)

