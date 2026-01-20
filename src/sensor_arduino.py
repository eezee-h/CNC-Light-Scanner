import time
import serial
import math
from statistics import median

class SensorArduino:
    """
    'R' 한 글자를 보내면 lux/원시값 1줄을 반환하는 간단 프로토콜.
    아두이노 펌웨어는 BH1750 또는 아날로그 센서 중 택1로 작성.
    """
    def __init__(self, port: str, baud: int = 115200, timeout: float = 1.0,
                 samples: int = 5, inter_sample_delay_ms: float = 2.0):
        self.port = port
        self.baud = baud
        self.timeout = timeout
        self.samples = max(1, int(samples))
        self.inter_sample_delay_ms = float(inter_sample_delay_ms)
        self.ser: serial.Serial | None = None

    def open(self):
        self.ser = serial.Serial(self.port, self.baud, timeout=self.timeout)
        time.sleep(1.5)

    def close(self):
        if self.ser and self.ser.is_open:
            self.ser.close()

    def read_once(self) -> float:
        assert self.ser is not None
        self.ser.write(b"R\n")
        line = self.ser.readline().decode(errors="ignore").strip()
        try:
            return float(line)
        except:
            return float("nan")

    def read_mean(self) -> float:
        """
        Take multiple `read_once()` samples and return a robust aggregate
        (median). Intended for LDR use to reduce noise/steps.
        """
        vals = []
        n = self.samples
        for i in range(n):
            v = self.read_once()
            if not math.isnan(v) and math.isfinite(v):
                vals.append(v)
            if i + 1 < n:
                time.sleep(self.inter_sample_delay_ms / 1000.0)
        if not vals:
            return float("nan")
        return float(median(vals))
