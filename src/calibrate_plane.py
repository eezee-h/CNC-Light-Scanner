
import argparse, json
import numpy as np
from .grbl import Grbl
from .config import AppConfig
from .calibration import fit_plane, Plane

def prompt_and_read_xyz(grbl: Grbl, label: str):
    input(f"조그로 '{label}' 위치에서 Z를 기준면에 맞추고(터치오프) Enter...")
    pos = grbl.get_wpos()
    if not pos:
        raise RuntimeError("GRBL에서 현재 위치를 읽지 못했습니다.")
    x,y,z = pos
    print(f"  → 기록: X={x:.3f}, Y={y:.3f}, Z={z:.3f}")
    return x,y,z

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None, help="평면 보정 저장 경로(json). 기본=config.plane_file")
    parser.add_argument("--points", type=int, default=3, help="측정 포인트 개수(>=3)")
    args = parser.parse_args()

    cfg = AppConfig()
    if args.out is None:
        args.out = cfg.plane_file

    grbl = Grbl(cfg.ports.GRBL_PORT, cfg.ports.BAUD)
    grbl.open()
    try:
        xyz = []
        for i in range(args.points):
            x,y,z = prompt_and_read_xyz(grbl, f"평면 포인트 #{i+1}")
            xyz.append([x,y,z])
        xyz = np.array(xyz, dtype=float)

        plane = fit_plane(xyz)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(plane.to_dict(), f, indent=2)
        print(f"평면 보정 저장 완료: {args.out}")
        print(f"  z = {plane.a:.6f}*x + {plane.b:.6f}*y + {plane.c:.6f}")
    finally:
        grbl.close()

if __name__ == "__main__":
    main()
