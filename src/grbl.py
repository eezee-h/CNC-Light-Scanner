import time
import serial
import re


class Grbl:
    def __init__(self, port: str, baud: int = 115200, timeout: float = 1.0):
        self.port = port
        self.baud = baud
        self.timeout = timeout
        self.ser: serial.Serial | None = None

    def open(self):
        self.ser = serial.Serial(self.port, self.baud, timeout=self.timeout)
        time.sleep(2.0)
        self.ser.write(b"\r\n\r\n")
        time.sleep(2.0)
        self.ser.reset_input_buffer()
        self.send("$X")                     # alarm unlock
        self.wait_ok()
        # Ask controller to include both MPos and WPos in status (if supported)
        # Request rich status report: include WPos, MPos, and WCO if supported
        # Try a broad mask first; fall back to a minimal one on failure.
        try:
            self.send("$10=511")
            self.wait_ok()
        except Exception:
            try:
                self.send("$10=3")
                self.wait_ok()
            except Exception:
                pass
        self.send("G90 G21 G94 G54")        # abs, mm, units/min, G54
        self.wait_ok()

    def close(self):
        if self.ser and self.ser.is_open:
            self.ser.close()

    def send(self, cmd: str):
        assert self.ser is not None
        self.ser.write((cmd.strip() + "\n").encode())

    def wait_ok(self, timeout: float = 60.0):
        assert self.ser is not None
        start = time.time()
        while True:
            if timeout is not None and (time.time() - start) > timeout:
                raise TimeoutError("GRBL wait_ok timeout")
            line = self.ser.readline().decode(errors="ignore").strip()
            if not line:
                continue
            if line == "ok":
                return
            # Raise on explicit errors or alarms
            if ("error" in line) or ("ALARM" in line):
                raise RuntimeError(f"GRBL error: {line}")
            # else: ignore status lines and keep waiting until timeout

    def home(self):
        self.send("$H"); self.wait_ok()

    def set_feed(self, feed: int):
        self.send(f"F{feed}"); self.wait_ok()

    def move_linear(self, x=None, y=None, z=None, feed: int | None = None):
        if feed: self.set_feed(feed)
        parts = ["G1"]
        if x is not None: parts.append(f"X{x:.3f}")
        if y is not None: parts.append(f"Y{y:.3f}")
        if z is not None: parts.append(f"Z{z:.3f}")
        self.send(" ".join(parts)); self.wait_ok()

    def move_machine(self, x=None, y=None, z=None, rapid: bool = True):
        """Absolute machine-coordinate move using G53.
        Uses G0 rapid by default; set rapid=False to use G1 (requires feed)."""
        parts = ["G53", "G0" if rapid else "G1"]
        if x is not None: parts.append(f"X{x:.3f}")
        if y is not None: parts.append(f"Y{y:.3f}")
        if z is not None: parts.append(f"Z{z:.3f}")
        self.send(" ".join(parts)); self.wait_ok()

    def dwell(self, seconds: float):
        self.send(f"G4 P{seconds:.3f}"); self.wait_ok()

    def set_work_zero_here(self, axes="XYZ"):
        # Ensure we are in absolute, mm, and G54 before setting offset
        try:
            self.send("G90 G21 G54"); self.wait_ok()
        except Exception:
            pass
        x = "X0" if "X" in axes else ""
        y = "Y0" if "Y" in axes else ""
        z = "Z0" if "Z" in axes else ""
        cmd = " ".join([p for p in ["G10 L20 P1", x, y, z] if p])
        self.send(cmd); self.wait_ok()

    # Optional LED control with coolant
    def coolant_on(self):
        self.send("M8"); self.wait_ok()
    def coolant_off(self):
        self.send("M9"); self.wait_ok()

    # Status helpers
    def query_status(self) -> str:
        """Return one '<...>' status line"""
        assert self.ser is not None
        self.ser.write(b"?")
        self.ser.flush()
        line = self.ser.readline().decode(errors="ignore").strip()
        return line

    def get_wpos(self):
        """Return work position (WPos). If controller does not report WPos,
        compute it from MPos - WCO."""
        # Try a few times to get a stable line containing WPos or MPos+WCO
        line = None
        for _ in range(3):
            line = self.query_status()
            if ("WPos:" in line) or ("MPos:" in line and "WCO:" in line):
                break
        # Direct WPos if present
        mw = re.search(r"WPos:([\-\d\.]+),([\-\d\.]+),([\-\d\.]+)", line)
        if mw:
            return float(mw.group(1)), float(mw.group(2)), float(mw.group(3))
        # Fallback: MPos - WCO
        mm = re.search(r"MPos:([\-\d\.]+),([\-\d\.]+),([\-\d\.]+)", line)
        wco = re.search(r"WCO:([\-\d\.]+),([\-\d\.]+),([\-\d\.]+)", line)
        if mm and wco:
            mx,my,mz = float(mm.group(1)), float(mm.group(2)), float(mm.group(3))
            ox,oy,oz = float(wco.group(1)), float(wco.group(2)), float(wco.group(3))
            return mx-ox, my-oy, mz-oz
        # Last resort: return MPos (not ideal but avoids crash)
        if mm:
            return float(mm.group(1)), float(mm.group(2)), float(mm.group(3))
        return None

    def get_positions(self):
        """Return tuple (wpos, mpos), each as (x,y,z) or None.
        wpos is computed from MPos-WCO if not reported explicitly."""
        line = None
        for _ in range(3):
            line = self.query_status()
            if ("WPos:" in line) or ("MPos:" in line):
                break
        w = None; mpos = None
        mw = re.search(r"WPos:([\-\d\.]+),([\-\d\.]+),([\-\d\.]+)", line)
        if mw:
            w = (float(mw.group(1)), float(mw.group(2)), float(mw.group(3)))
        mm = re.search(r"MPos:([\-\d\.]+),([\-\d\.]+),([\-\d\.]+)", line)
        if mm:
            mpos = (float(mm.group(1)), float(mm.group(2)), float(mm.group(3)))
        if w is None:
            wco = re.search(r"WCO:([\-\d\.]+),([\-\d\.]+),([\-\d\.]+)", line)
            if mpos and wco:
                ox,oy,oz = float(wco.group(1)), float(wco.group(2)), float(wco.group(3))
                w = (mpos[0]-ox, mpos[1]-oy, mpos[2]-oz)
        return w, mpos

    def get_wpos_strict(self, tries: int = 5, delay_s: float = 0.05):
        """Return WPos only; retry briefly; raise if still unavailable."""
        for _ in range(max(1, int(tries))):
            w, _ = self.get_positions()
            if w is not None:
                return w
            time.sleep(delay_s)
        raise RuntimeError("WPos not available; run $H and ensure G54 active")
