from dataclasses import dataclass, field


@dataclass
class Ports:
    GRBL_PORT: str = "COM5"      # CNC GRBL (CH340)
    SENSOR_PORT: str = "COM4"    # Arduino (sensor) or camera
    BAUD: int = 115200


@dataclass
class ScanArea:
    x0: float = 0.0
    y0: float = 0.0
    width: float = 100.0     # mm
    height: float = 80.0     # mm
    step: float = 5.0        # mm


@dataclass
class Motion:
    z_safe: float = 10.0
    z_scan: float = 20.0
    feed_xy: int = 1200      # mm/min
    feed_z: int = 300        # mm/min
    dwell_s: float = 0.20    # sec (LDR stabilization)
    freeze_z: bool = True    # if True, do not move Z during scan


@dataclass
class Offsets:
    sensor_dx: float = 0.0   # sensor vs toolcenter offset X (mm)
    sensor_dy: float = 0.0   # sensor vs toolcenter offset Y (mm)


@dataclass
class CameraCfg:
    index: int = 0
    width: int = 1280
    height: int = 800
    roi: tuple[int, int, int, int] | None = (560, 340, 160, 120)  # (x,y,w,h)


@dataclass
class Grid:
    nx: int = 10     # grid X divisions
    ny: int = 10     # grid Y divisions


@dataclass
class PlaneComp:
    enabled: bool = False
    z_offset: float = 0.0


@dataclass
class Photometry:
    model: str = "inverse_square"  # "identity" | "linear" | "inverse_square"
    src_height_mm: float = 200.0
    scan_height_mm: float = 20.0
    # lux calibration (lux = a*value + b)
    cal_a: float = 1.0
    cal_b: float = 0.0


@dataclass
class AppConfig:
    ports: Ports = field(default_factory=Ports)
    area: ScanArea = field(default_factory=ScanArea)
    motion: Motion = field(default_factory=Motion)
    offsets: Offsets = field(default_factory=Offsets)
    camera: CameraCfg = field(default_factory=CameraCfg)
    grid: Grid = field(default_factory=Grid)
    plane: PlaneComp = field(default_factory=PlaneComp)
    photometry: Photometry = field(default_factory=Photometry)

    sensor_backend: str = "arduino"   # "arduino" | "camera"
    cad_path: str | None = None
    calib_file: str = "calib.json"
    plane_file: str = "plane.json"
    out_csv: str = "scan_result.csv"

    use_grbl_led: bool = False        # use GRBL M8/M9 for LED
