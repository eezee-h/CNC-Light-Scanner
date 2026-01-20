import argparse
import pandas as pd

from .config import AppConfig
from .grbl import Grbl
from .scanner import RasterScanner
from .visualize import heatmap_from_df, cad_extent_xy

# backends
from .sensor_arduino import SensorArduino
from .sensor_camera import SensorCamera

def ask_to_set_zero(grbl: Grbl):
    print("\n==== 원점(G54) 세팅 ====")
    print("1) 툴/센서를 공작물 좌하단 기준점에 위치시키세요.")
    print("2) 이 프로그램 실행 중에는 다른 G-code 송신기를 사용하지 마세요.")
    input("위치가 맞으면 Enter 키를 눌러 현재 위치를 G54 원점으로 기록합니다...")
    grbl.set_work_zero_here(axes="XYZ")
    print("→ G54 원점 설정 완료.\n")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sensor", choices=["arduino","camera"], default=None,
                        help="센서 백엔드 선택(기본: config.sensor_backend)")
    parser.add_argument("--cad", type=str, default=None, help="STL/OBJ/GLB 경로(선택)")
    parser.add_argument("--no-zero", action="store_true", help="원점 세팅 건너뛰기")
    parser.add_argument("--out", type=str, default=None, help="CSV 저장 경로")
    args = parser.parse_args()

    cfg = AppConfig()
    if args.sensor: cfg.sensor_backend = args.sensor
    if args.cad: cfg.cad_path = args.cad
    if args.out: cfg.out_csv = args.out

    grbl = Grbl(cfg.ports.GRBL_PORT, cfg.ports.BAUD)

    # 센서 인스턴스 선택
    if cfg.sensor_backend == "arduino":
        sensor = SensorArduino(cfg.ports.SENSOR_PORT, cfg.ports.BAUD)
    elif cfg.sensor_backend == "camera":
        sensor = SensorCamera(index=cfg.camera.index,
                              width=cfg.camera.width,
                              height=cfg.camera.height,
                              roi=cfg.camera.roi)
    else:
        raise ValueError("알 수 없는 sensor_backend")

    try:
        grbl.open()
        if hasattr(sensor, "open"):
            sensor.open()

        # (옵션) 그라블 홈
        # grbl.home()

        if not args.no_zero:
            ask_to_set_zero(grbl)

        scanner = RasterScanner(grbl, sensor, cfg)
        result = scanner.scan()
        result.df.to_csv(cfg.out_csv, index=False)
        print(f"저장 완료: {cfg.out_csv}")

        cad_extent = None
        if cfg.cad_path:
            cad_extent = cad_extent_xy(cfg.cad_path)

        heatmap_from_df(result.df, title="Light Map (CNC-3018)", cad_xy_extent=cad_extent)

    finally:
        if hasattr(sensor, "close"):
            sensor.close()
        grbl.close()

if __name__ == "__main__":
    main()
