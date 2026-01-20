# sensor_camera.py
import cv2
import numpy as np

class SensorCamera:
    """USB 카메라를 조도 센서처럼 사용 (ROI 평균 밝기)"""
    def __init__(self, index=0, width=1280, height=800, roi=None):
        self.index = index          # 기본: 0번 카메라
        self.width = width
        self.height = height
        self.roi = roi
        self.cap = None             # 처음엔 None
        self._open_camera()         # 한 번 시도

    def _open_camera(self):
        """카메라 열기 (안 열리면 cap=None으로 둔다)"""
        idx = self.index

        # 1) 윈도우면 DSHOW 먼저
        cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
        if not cap.isOpened():
            # 2) 기본 백엔드 다시 시도
            cap = cv2.VideoCapture(idx)

        if not cap.isOpened():
            # 여기로 오면 실제로는 카메라가 없는 거
            self.cap = None
            return False

        # 열렸으면 설정
        cap.set(cv2.CAP_PROP_FRAME_WIDTH,  self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)

        # 이 부분은 장치 따라 무시될 수 있음
        try:
            # 1: 수동, 3: 자동 이런 식으로 장치마다 다를 수 있음
            cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 1)
            cap.set(cv2.CAP_PROP_EXPOSURE, -6)
            cap.set(cv2.CAP_PROP_GAIN, 0)
            cap.set(cv2.CAP_PROP_AUTO_WB, 0)
        except Exception:
            pass

        self.cap = cap
        return True

    def close(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def read_once(self, flush=3) -> float:
        """한 번 밝기 읽기. 실패하면 NaN 리턴."""
        # 아직 안 열렸으면 다시 시도
        if self.cap is None or not self.cap.isOpened():
            opened = self._open_camera()
            if not opened:
                # 여기서 NaN 주면 위쪽(Flask)에서 "카메라 없음"으로 처리하게 하면 됨
                return float("nan")

        # 버퍼 비우기
        for _ in range(flush):
            self.cap.read()

        ok, frame = self.cap.read()
        if not ok or frame is None:
            return float("nan")

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        # ROI 있으면 자르기
        if self.roi:
            x, y, w, h = self.roi
            gray = gray[y:y+h, x:x+w]

        return float(gray.mean())
