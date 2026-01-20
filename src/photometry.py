
import pandas as pd

def apply_calibration(df: pd.DataFrame, a: float, b: float, src_col: str = "value", out_col: str = "lux_cal"):
    out = df.copy()
    out[out_col] = a * out[src_col] + b
    return out

def reproject_inverse_square(df: pd.DataFrame, src_height_mm: float, scan_height_mm: float, src_col: str = "lux_cal", out_col: str = "lux_ground"):
    """
    LED가 지면에서 src_height_mm 만큼 위의 평면 상에 있고,
    센서 스캔은 scan_height_mm 높이의 평행 평면에서 수행했다고 가정.
    같은 (x,y) 지점에서의 조도 비율은 거리 제곱에 반비례하므로
    ground ≈ measured * (src_height / (src_height - scan_height))^2
    (양 평면이 평행하고, 광원-지점 거리의 수직 성분만 변한다고 보는 근사)
    """
    k = (src_height_mm / (src_height_mm - scan_height_mm)) ** 2
    out = df.copy()
    out[out_col] = out[src_col] * k
    return out

def to_ground_lux(df: pd.DataFrame, model: str, a: float, b: float, src_h: float, scan_h: float) -> pd.DataFrame:
    # 1) 센서→lux 1차 보정
    tmp = apply_calibration(df, a=a, b=b, src_col="value", out_col="lux_cal")
    if model == "identity":
        tmp["lux_ground"] = tmp["lux_cal"]
        return tmp
    elif model == "linear":
        # linear는 이미 a,b에 포함되어 있으므로 identity와 동일 처리
        tmp["lux_ground"] = tmp["lux_cal"]
        return tmp
    elif model == "inverse_square":
        return reproject_inverse_square(tmp, src_height_mm=src_h, scan_height_mm=scan_h, src_col="lux_cal", out_col="lux_ground")
    else:
        # 알 수 없는 모델: 안전하게 센서값 그대로
        tmp["lux_ground"] = tmp["lux_cal"]
        return tmp
