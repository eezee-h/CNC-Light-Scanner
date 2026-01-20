
import argparse, json
import numpy as np
from .grbl import Grbl
from .config import AppConfig
from .visualize import cad_extent_xy
from .calibration import fit_similarity, save_similarity

def prompt_and_read_xy(grbl: Grbl, label: str):
    input(f"조그로 '{label}' 위치에 툴/센서를 맞추고 Enter를 누르세요...")
    pos = grbl.get_wpos()
    if not pos:
        raise RuntimeError("GRBL에서 현재 위치를 읽지 못했습니다. ('?' 상태 응답 확인)")
    x,y,_ = pos
    print(f"  → 기록: X={x:.3f}, Y={y:.3f}")
    return x,y

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cad", required=True, help="GLB/OBJ/STL 경로 (CAD Extent 계산)")
    parser.add_argument("--out", default=None, help="보정 결과 저장 경로(json). 기본=config.calib_file")
    args = parser.parse_args()

    cfg = AppConfig()
    if args.out is None:
        args.out = cfg.calib_file

    # CAD extents
    ext = cad_extent_xy(args.cad)
    if not ext:
        raise SystemExit("CAD extents를 읽지 못했습니다.")
    xmin,xmax,ymin,ymax = ext
    cad_pts = np.array([[xmin,ymin],[xmax,ymin],[xmax,ymax],[xmin,ymax]], dtype=float)
    labels = ["CAD (xmin,ymin)", "CAD (xmax,ymin)", "CAD (xmax,ymax)", "CAD (xmin,ymax)"]

    # GRBL 연결
    grbl = Grbl(cfg.ports.GRBL_PORT, cfg.ports.BAUD)
    grbl.open()
    try:
        # 사용자에게 동일한 순서로 실제 모서리 4점 찍게 함
        real_xy = []
        for i, lab in enumerate(["좌하", "우하", "우상", "좌상"]):
            x,y = prompt_and_read_xy(grbl, f"{lab} 모서리")
            real_xy.append([x,y])
        real_xy = np.array(real_xy, dtype=float)

        sim = fit_similarity(cad_pts, real_xy)
        save_similarity(args.out, sim)
        print(f"보정 저장 완료: {args.out}")
        print(f"  scale={sim.s:.6f}\n  R=\n{sim.R}\n  t=\n{sim.t.reshape(-1)}")
    finally:
        grbl.close()

if __name__ == "__main__":
    main()
