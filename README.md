# CNC Light Scanner

CNC-3018 기계와 GRBL 컨트롤러를 사용하여 표면의 조도를 2D 그리드로 스캔하고 히트맵으로 시각화하는 파이썬 프로젝트입니다.

## 주요 특징

- **다중 센서 지원**: Arduino + BH1750 조도 센서 또는 USB 카메라
- **GRBL 통합**: 시리얼 통신을 통한 CNC 모션 제어
- **자동 보정**: 4점 코너 보정 및 평면 보정 지원
- **실시간 웹 UI**: AJAX 기반 끊김 없는 제어 인터페이스
- **MJPEG 카메라 스트리밍**: 실시간 비디오 피드
- **CAD 오버레이**: STL/OBJ/GLB 파일의 경계를 히트맵에 표시

## 시스템 요구사항

### 하드웨어
- CNC-3018 또는 호환 기계
- GRBL 펌웨어가 설치된 CNC 컨트롤러
- 센서 옵션:
  - Arduino + BH1750 조도 센서 (I2C)
  - USB 웹캠
- 선택사항: MOSFET를 통한 LED 조명 제어 (M8/M9)

### 소프트웨어
- Python 3.8 이상
- Windows/Linux/macOS

## 빠른 시작

### 1. 설치

```bash
git clone <repository-url>
cd ieee
pip install -r requirements.txt
```

### 2. 하드웨어 연결

- **GRBL 컨트롤러**: PC USB 포트 → GRBL 보드
- **Arduino 센서** (선택):
  - PC USB 포트 → Arduino
  - BH1750 센서 → Arduino (VCC→5V, GND→GND, SDA→A4, SCL→A5)
- **USB 카메라** (선택): PC USB 포트

### 3. 웹 UI 실행

```bash
python webui.py
```

브라우저에서 `http://localhost:5000` 접속

## 웹 인터페이스 사용법

### 메인 화면 (`/`)
- **CAD 파일 업로드**: STL, OBJ, GLB 형식 지원
- **스캔 설정**: 센서 선택, 그리드 해상도 조정
- **스캔 실행**: 실시간 진행상황 모니터링
- **결과 다운로드**: CSV 데이터 및 히트맵 이미지

### 제어 화면 (`/zero`)

#### 왼쪽 패널 - 조그 제어
- **현재 위치 표시**: 실시간 XYZ 좌표
- **스텝 선택**: 0.1mm ~ 10mm (사용자 정의 가능)
- **XY 십자 패드**: 게임 컨트롤러 스타일 이동
- **Z 축 제어**: 상승/하강 버튼
- **빠른 이동**: 홈, 원점, 안전Z, 스캔Z
- **LED 제어**: ON/OFF, 연결 해제

#### 오른쪽 패널 - 카메라 및 캘리브레이션
- **카메라 프리뷰**:
  - MJPEG 실시간 스트리밍
  - 카메라 선택 드롭다운
  - ON/OFF 토글 (메모리 절약)
- **캘리브레이션**:
  - W/H 설정 (작업물 크기)
  - 4점 코너 캡처 (LB, RB, LT, RT)
  - 코너로 자동 이동
  - LB에서 XY=0 설정
  - Solve & Save / Reset

### 주요 기능

**AJAX 기반 제어**: 모든 조그, LED, 빠른 이동 버튼은 페이지 새로고침 없이 작동하여 카메라 스트림이 끊기지 않습니다.

**캘리브레이션 워크플로**:
1. CAD 파일 업로드 (메인 페이지)
2. `/zero` 페이지로 이동
3. 조그로 LB 코너 찾기 → Capture
4. 나머지 코너들 순서대로 캡처 (RB, LT, RT)
5. "Solve & Save" 클릭 → `calib.json` 생성
6. 스캔 실행 시 자동으로 보정 적용

## CLI 사용법

### 기본 스캔

```bash
# Arduino 센서
python -m src.main --sensor arduino

# 카메라 센서
python -m src.main --sensor camera

# CAD 파일과 함께
python -m src.main --sensor arduino --cad "model.stl"

# 출력 파일 지정
python -m src.main --sensor arduino --out "scan_result.csv"
```

### 캘리브레이션

#### 4점 코너 보정
```bash
python -m src.calibrate_corners --cad "model.glb"
```

순서대로 진행:
1. LB (좌하단) → Enter
2. LT (좌상단) → Enter
3. RT (우상단) → Enter
4. RB (우하단) → Enter

결과: `calib.json` 생성

#### 평면 보정 (선택사항)
```bash
python -m src.calibrate_plane --points 3
```

결과: `plane.json` 생성

[config.py](src/config.py)에서 활성화:
```python
plane.enabled = True
plane.z_offset = 0.0
```

## 설정

[config.py](src/config.py)에서 주요 파라미터 조정:

```python
# 포트 설정
GRBL_PORT = "COM5"
SENSOR_PORT = "COM4"
BAUD = 115200

# 스캔 영역
width = 100.0    # mm
height = 80.0    # mm

# 그리드 해상도
grid.nx = 10     # X축 분할
grid.ny = 10     # Y축 분할

# 모션
z_safe = 10.0    # 안전 높이
z_scan = 20.0    # 스캔 높이
feed_xy = 1200   # XY 속도 (mm/min)
feed_z = 300     # Z 속도 (mm/min)

# 카메라 ROI
camera.roi = (560, 340, 160, 120)  # (x, y, w, h)

# LED 제어
use_grbl_led = True

# 센서 오프셋
offsets.sensor_dx = 0.0  # mm
offsets.sensor_dy = 0.0  # mm
```

## 프로젝트 구조

```
ieee/
├── src/
│   ├── main.py              # CLI 진입점
│   ├── config.py            # 설정 클래스
│   ├── grbl.py              # GRBL 통신
│   ├── scanner.py           # 라스터 스캔 로직
│   ├── sensor_arduino.py    # Arduino 센서
│   ├── sensor_camera.py     # 카메라 센서
│   ├── calibrate_corners.py # 4점 코너 보정
│   ├── calibrate_plane.py   # 평면 보정
│   ├── calibration.py       # 보정 유틸리티
│   ├── visualize.py         # 히트맵 생성
│   └── photometry.py        # 광도 변환
├── templates/
│   ├── index.html           # 메인 페이지
│   └── zero.html            # 제어 페이지
├── static/                  # 생성된 히트맵
├── uploads/                 # 업로드된 CAD 파일
├── out/                     # 스캔 결과 CSV
├── webui.py                 # Flask 웹 서버
├── requirements.txt
└── README.md
```

## 출력 형식

### CSV 파일
```csv
x,y,value
0.0,0.0,245.3
5.0,0.0,238.7
10.0,0.0,251.2
...
```

- `x`, `y`: 스캔 위치 (mm)
- `value`: 센서 측정값 (조도 또는 밝기)

### 히트맵 이미지
- 컬러 그라디언트로 센서 값 시각화
- X, Y 축 레이블 (mm 단위)
- CAD 파일 경계 오버레이 (선택)

## 문제 해결

### GRBL 연결 실패
- 올바른 COM 포트 확인 ([config.py](src/config.py))
- 다른 프로그램이 포트를 사용 중인지 확인
- USB 케이블 재연결

### 센서 값이 0 또는 NaN
- **Arduino**: I2C 연결 확인, BH1750 라이브러리 설치 확인
- **카메라**: 카메라 인덱스 확인, 조명 확인, ROI 설정 확인

### 웹 UI 카메라 안 보임
- 브라우저에서 `http://localhost:5000/zero` 접속
- 카메라 드롭다운에서 올바른 카메라 선택
- "🔄 새로고침" 버튼 클릭
- "📷 ON" 버튼으로 스트림 활성화

### 스캔 영역이 예상과 다름
- `/zero` 페이지에서 원점 설정 확인
- 캘리브레이션이 제대로 되었는지 `calib.json` 확인
- 작업물을 좌하단 원점에 정확히 배치

### 조그 버튼 눌러도 반응 없음
- 브라우저 콘솔(F12)에서 에러 확인
- GRBL 연결 상태 확인
- 페이지 새로고침 후 재시도

## 고급 기능

### 평면 보정 활용
완벽하게 평평하지 않은 표면 스캔 시:

1. `python -m src.calibrate_plane --points 5` 실행
2. [config.py](src/config.py)에서 `plane.enabled = True` 설정
3. 각 스캔 포인트의 Z 높이가 평면 방정식으로 자동 조정됨

### 센서 오프셋 보정
센서가 툴 중심에서 벗어나 있는 경우:

```python
offsets.sensor_dx = 5.0   # X 방향 오프셋
offsets.sensor_dy = -3.0  # Y 방향 오프셋
```

스캔 시 자동으로 보정 적용

### 카메라 ROI 최적화
카메라의 특정 영역만 밝기 측정에 사용:

```python
camera.roi = (560, 340, 160, 120)  # (x, y, width, height)
```

빛이 가장 잘 보이는 영역을 ROI로 설정하면 측정 정확도 향상

## 의존성

- `pyserial`: 시리얼 통신 (GRBL)
- `numpy`: 수치 계산
- `pandas`: 데이터 처리
- `matplotlib`: 히트맵 시각화
- `opencv-python`: 카메라 센서
- `trimesh`: 3D 모델 로딩
- `Flask`: 웹 인터페이스

전체 목록은 [requirements.txt](requirements.txt) 참조

## 기술 스택

- **백엔드**: Flask (Python)
- **프론트엔드**: Bootstrap 5.3.3, Vanilla JavaScript
- **통신**: AJAX (fetch API), MJPEG 스트리밍
- **CNC 제어**: GRBL (시리얼 통신)
- **센서**: Arduino (I2C), USB 카메라 (OpenCV)

## 라이선스

이 프로젝트는 교육 및 연구 목적으로 제공됩니다.

## 기여

버그 리포트 및 개선 제안을 환영합니다.

---

**Developed for IEEE Light Mapping Project**
