# FORM Studio · 0.4.6 alpha

**[Windows 10·11 x64용 FORM-Setup.exe 다운로드](https://github.com/yeyiwon/FORM/releases/latest/download/FORM-Setup.exe)**　·　[Apple Silicon Mac 시험판 안내](#mac-start)　·　[릴리스와 SHA-256](https://github.com/yeyiwon/FORM/releases/latest)

자기 SketchUp 파일을 열고 3D 공간에서 구도를 정한 뒤 내 컴퓨터에서 AI로 렌더합니다. API 키가 필요 없습니다.

**[Apple Silicon Mac용 앱 한 파일 받기](https://github.com/yeyiwon/FORM/releases/latest/download/FORM-Setup-macOS-arm64.zip)**

Windows에서는 EXE를, Mac에서는 ZIP을 풀고 FORM.app을 더블클릭하세요. 첫 실행에는 인터넷과 여유 공간 25 GiB 이상을 권장합니다. 약 7.3 GB의 모델과 실행 환경을 자동으로 받습니다. 아래의 모델 사용 조건과 서명 안내를 먼저 확인하세요.

### 메모리가 16GB라면

설정할 필요 없이 4K 로컬 AI로 시작합니다. 메모리에 맞춰 한 번에 처리할 영역을 최대 832 × 832픽셀로 나눕니다. 4K 출력 크기와 샘플 수는 유지합니다. Windows에서는 사용 가능한 CUDA가 있으면 NVIDIA GPU를 사용하고, 그 외에는 AI를 CPU에서 실행합니다. 8 GiB 미만의 NVIDIA GPU에서는 모델을 부분별로 옮깁니다. CPU만 쓰면 시간이 많이 걸릴 수 있습니다. 다른 대형 프로그램을 닫고 4K부터 사용하세요. 16GB에서 대형 SKP와 8K의 실행은 보장하지 않습니다.

### 0.4.6에서 바뀐 동작

- 실내 사진의 창밖이 흰 단색 대신 옅은 하늘색으로 보입니다. 맑은 하늘의 밝기 분포를 쓰고, 유리로 직접 보이는 하늘만 어둡게 조정합니다. 창으로 들어오는 빛의 양은 유지합니다. 원본에 없는 풍경은 만들지 않습니다.
- 실내의 이름에 ‘타일’ 또는 ‘tile’이 들어간 무늬 없는 재질을 광택 타일로 표현합니다. SKP에는 광택 정보가 없어 가정한 값입니다. 줄눈은 제외합니다. 무광 타일이면 studio.py의 `POLISHED_TILE`을 `(0.28, 0.48)`로 바꾸세요.
- 천장·타일·목재에 표면 질감을 더할 때 SKP에 저장된 색보다 어두워지던 문제와, 흰색 재질이 밝은 회색보다 어둡게 나오던 문제를 고쳤습니다.
- 실내 직사각형 발광 패널은 비스듬히 볼수록 어두워집니다. 실제 등기구의 배광을 측정한 값은 아닙니다.
- 사진 모드의 AI는 배치와 재질별 밝기 차이만 반영합니다. 글자, 표지, 유리, 윤곽은 바꿀 수 없게 잠그고 저장 전에 검사합니다.
- SKP를 읽는 시간이 줄었습니다. Apple M5 Pro에서 217만 삼각형 모델 하나를 두 번씩 재서 약 20초에서 10초로 줄었습니다.

### 0.4.5에서 바뀐 동작

- 뷰어는 꺼 둔 태그와 직접 숨긴 객체·면을 제외합니다. 실내 사진에서는 예외적으로 꺼 둔 천장 태그(예: ‘11 천장 및 조명’, ‘Ceiling’)에 속한 그룹·컴포넌트의 수평면 바로 아래에 카메라가 있을 때 해당 천장 조립체를 사용합니다. 별도의 천장을 만들지 않습니다. 직접 숨긴 객체, 다른 꺼진 태그, 꺼진 태그에 개별 지정된 면은 복원하지 않습니다. 표시한 천장과 단차는 유지합니다. 저장된 장면마다 다른 표시 설정이나 단면 절단은 재현하지 않습니다.
- 브라우저 하단에서 현재 단계, 예상 진행률, 경과 시간과 남은 시간을 확인합니다. 첫 예상은 장치와 모델에 따라 다를 수 있습니다. 물리 렌더의 샘플과 AI 단계가 진행되면 측정값을 반영합니다. 예상 범위를 벗어나면 다시 계산합니다.
- 앱을 켜 둔 동안 동일한 SKP를 다시 열면 변환 결과를 재사용합니다. 마지막 4K·8K 구도에서 프롬프트만 바꾸면 물리 렌더와 보호 마스크를 재사용하고 AI만 실행합니다. 같은 사진에서 조명만 바꾸면 인쇄물·재질·깊이 마스크를 재사용합니다. 직전 요청과 모든 설정이 같으면 저장된 PNG를 반환합니다. 다른 SKP로 교체하거나 앱을 정상 종료하면 이 캐시는 사라집니다.
- 16GB 또는 대용량 메모리 Mac에서는 사진 모드의 SDXL과 ControlNet을 모델에 저장된 FP16 정밀도로 실행합니다. 오류가 나면 기존 FP32 방식으로 한 번 재시도합니다. 처음부터 FP32를 쓰려면 환경 변수 `FORM_MPS_FP32=1`을 지정하세요.
- 같은 사용자의 수정본에서 다른 렌더가 진행 중이면 새 요청을 시작하지 않습니다. 구버전과 함께 실행할 때는 이 잠금이 적용되지 않습니다.

<a id="mac-start"></a>

## [Mac용 FORM.app 다운로드 · Apple Silicon](https://github.com/yeyiwon/FORM/releases/latest/download/FORM-Setup-macOS-arm64.zip)

**macOS 14 이상 · M 시리즈 전용 · 배포 서명 전 시험판**

Apple Developer ID 서명과 공증이 완료되지 않아 Gatekeeper 배포 평가를 통과하지 못했습니다. 인터넷에서 받은 앱의 실행이 차단될 수 있습니다. 차단되면 보안 설정을 낮추지 마세요. [Apple의 실행 정책](https://support.apple.com/ko-kr/102445)

1. ZIP 한 개를 받으세요. 자동으로 풀리지 않으면 ZIP을 먼저 여세요.
2. **FORM.app**을 더블클릭하면 Blender 5.2와 전용 Python, 로컬 AI를 준비합니다. 터미널이나 관리자 설치 명령은 필요하지 않습니다.
3. 설치가 끝나면 기본 브라우저에서 **내 모델 선택 → SKP 열기 → 시점 고정 → 4K 또는 8K 로컬 AI → 렌더 PNG + 프롬프트** 순서로 사용하세요. 작업 중 FORM 창은 열어 두세요.
4. 다음에도 같은 FORM.app을 여세요. 검증된 모델은 다시 받지 않습니다. 설치 중 오류가 나면 **다시 시도**, AI 설치에 실패했으면 **AI 없이 열기**를 선택할 수 있습니다.

첫 실행 전 [SDXL](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0)과 [ControlNet](https://huggingface.co/diffusers/controlnet-canny-sdxl-1.0-small)의 사용 조건을 확인하고 동의하는 경우에만 실행하세요. 처음에는 인터넷으로 모델 약 7.3 GB와 별도 실행 환경을 받습니다. AI 설치는 메모리 16 GB 이상이 필요하며 여유 공간 25 GB 이상을 권장합니다. 큰 모델이나 8K는 더 많은 메모리가 필요할 수 있습니다. 유료 API를 사용하지 않습니다.

설치 위치는 사용자 홈의 `Library/Application Support/FORM`과 `.form-local/sdxl-v1`입니다. 기존 Blender는 개발사 서명이 유효하고 호환되는 경우에만 사용합니다. 앱과 함께 제공되는 SketchUp 확장은 없으며, 확장이 필요할 때만 아래 RBZ를 별도로 받으세요.

## Windows에서 시작하기

1. 위의 **FORM-Setup.exe** 한 파일을 내려받아 더블클릭하세요. ZIP을 풀거나 PowerShell에 명령을 입력할 필요가 없습니다.
2. 처음에는 Blender, 전용 Python과 로컬 AI를 자동 설치합니다. 완료되면 기본 브라우저에 FORM이 열립니다. 브라우저가 열리지 않으면 FORM 창의 **브라우저 열기**를 누르세요.
3. **내 모델 선택**으로 SKP를 열고 바닥을 더블클릭해 들어가세요. WASD로 이동하고 드래그로 둘러본 뒤 **시점 고정**을 누르세요.
4. 기본값은 **4K 로컬 AI**입니다. 상단에서 8K도 선택할 수 있습니다. **렌더 PNG + 프롬프트**를 누르면 이미지, 카메라, 프롬프트가 담긴 ZIP을 저장합니다.

작업 중에는 FORM 실행 창을 열어 두세요. 종료 후에는 같은 EXE를 다시 더블클릭하세요. 기존 설치 파일과 모델을 검사해 재사용합니다. 다른 폴더에서 열어도 됩니다. 같은 프로그램이 이미 실행 중이면 작업 표시줄의 FORM을 사용하세요.

**실행 전 확인**　첫 실행 시 [SDXL](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0)과 [ControlNet](https://huggingface.co/diffusers/controlnet-canny-sdxl-1.0-small) 약 7.3 GB 및 실행 환경을 인터넷에서 받습니다. 모델 사용 조건을 확인한 뒤 동의하는 경우에만 실행하세요. 로컬 AI는 RAM 12 GiB 이상이 필요하며 드라이브 여유 공간 25 GiB 이상을 권장합니다. 대형 SKP와 8K에는 더 많은 메모리가 필요합니다. CPU에서는 오래 걸릴 수 있습니다.

- **설치 실패**　인터넷 연결과 여유 공간을 확인한 뒤 **다시 시도**를 누르세요. AI 설치 단계에서 실패하면 **AI 없이 열기**로 기본 렌더를 사용할 수 있습니다.
- **설치 위치**　현재 사용자의 %LOCALAPPDATA% 아래 FORM 폴더를 사용합니다. AI 모델은 사용자 홈의 .form-local 폴더 안에 있습니다. 모델 파일을 공개 서버로 업로드하지 않습니다.
- **보안**　아직 디지털 서명이 없는 실험판입니다. Windows 또는 회사 보안 정책이 실행을 차단하면 보호 기능을 우회하지 마세요.
- **4K와 8K**　긴 변 3840 또는 7680 기준입니다. Cycles 원본 위에 로컬 AI가 생성한 재질 및 조명 변화를 합성합니다. AI 처리 방식과 보존 한계는 [상세 안내](CLI.md)에 있습니다.

### ZIP과 명령줄을 직접 사용하는 경우

[Windows x64 ZIP](https://github.com/yeyiwon/FORM/releases/latest/download/FORM-Windows-x64.zip) · [Mac CLI ZIP](https://github.com/yeyiwon/FORM/releases/latest/download/FORM-macOS-arm64.zip) · [CLI 명령과 카메라 고정](CLI.md)

이전 ZIP도 계속 사용할 수 있습니다. ZIP은 모두 풀고 FORM 폴더 안에서 실행하세요. GitHub의 Code → Download ZIP은 개발용 소스입니다.

### Windows에서 SketchUp으로 한 번에 렌더하기

1. 먼저 FORM-Setup.exe로 로컬 AI 설치를 마치고 [Windows용 SketchUp 확장](https://github.com/yeyiwon/FORM/releases/latest/download/FORM-Windows-x64.rbz)을 내려받으세요. SketchUp 확장 설치는 선택 사항입니다.
2. 처음 한 번만 SketchUp 데스크톱의 확장 관리자 → 확장 설치에서 **FORM-Windows-x64.rbz**를 선택하세요. 기존 버전을 업데이트했다면 SketchUp을 다시 시작하세요.
3. 일반 원근 투시로 구도를 잡고 **FORM Studio 도구 모음의 카메라 버튼**을 한 번 누르세요. 메뉴의 **확장 프로그램 → FORM · 현재 구도 AI 실사화**도 같습니다. 임시 SKP 복사본으로 렌더하고 AI 처리 후 전후 비교를 엽니다. PNG 저장을 누르세요.

조명·재질을 직접 지정하려면 **확장 프로그램 → FORM Studio**에서 설정하세요. 설치가 끝난 컴퓨터에서는 로컬 AI가 자동 선택됩니다. AI 추론에는 시간이 걸리며 CPU만 있으면 특히 느릴 수 있습니다. [설치 및 문제 해결](CLI.md)

### SketchUp 없이 사용하기

Windows는 **FORM-Setup.exe**, Apple Silicon Mac은 **FORM.app**을 엽니다. SKP 선택 → 바닥 더블클릭 → WASD 이동 → 시점 고정 → Studio → 로컬 AI 선택 → 렌더 PNG + 프롬프트. AI 없이 Cycles만 사용해도 됩니다. Windows EXE는 FORM 종료 버튼, ZIP 명령 창은 Q와 Enter로 종료하세요.

CLI ZIP에 운영체제별 확장이 들어 있습니다. 이미 엔진이 준비돼 있다면 [Windows RBZ](https://github.com/yeyiwon/FORM/releases/latest/download/FORM-Windows-x64.rbz) 또는 [Mac RBZ](https://github.com/yeyiwon/FORM/releases/latest/download/FORM-macOS-arm64.rbz)만 받으세요. 서명 전 실험판입니다. 보안 정책이 차단하면 보호 기능을 우회하지 마세요.

**한계** 실제 SketchUp 안의 동작과 Windows GPU별 성능은 검증 전입니다. 재질명으로 인식한 표지 영역은 로컬 AI 적용 후 복원합니다. 임의의 SKP에서 모든 글자, 가시성, 텍스처 및 조명 재현은 보장하지 않습니다. 보존이 중요하면 원본과 꼭 비교하세요. 신뢰할 수 있는 SKP만 여세요.

## 개발 및 패키징

Apple Silicon용 앱은 Xcode가 설치된 Mac에서 같은 버전 Mac CLI ZIP의 체크섬을 대조한 뒤 조립합니다. 저장소 루트에서 `bash macos/build.sh /path/to/FORM-macOS-arm64.zip /path/to/new-output`을 실행합니다. 출력 디렉터리는 새 경로를 지정하세요. 이 과정의 로컬 서명은 Apple Developer ID 배포 서명과 공증을 대체하지 않습니다.

[SketchUp 확장 및 Studio CLI 사용법](CLI.md) · Windows x64 및 Apple Silicon용 RBZ와 ZIP은 Blender 5.2에 포함된 Python 3.13과 NumPy를 사용합니다. Blender는 별도 설치합니다. 기본 ZIP에 유료 API나 모델을 넣지 않습니다.

Studio 패키지를 만들려면 아래 소스 빌드 환경에서 npm ci 후 npm run build로 View.html을 생성합니다. 플랫폼에 맞는 CPython 3.13에서 다음 명령으로 의존성을 별도 폴더에 준비합니다. Blender의 Python 설치를 수정하지 마세요.

```sh
python -m pip install --target vendor-build --only-binary=:all: --no-deps openskp==1.10.0 shapely==2.1.2 mapbox-earcut==2.1.0 defusedxml==0.7.1 Pillow==12.3.0 trimesh==4.8.3
python package_cli.py windows-x64 vendor-build FORM-Windows.zip
```

Mac에서는 마지막 줄의 windows-x64를 macos-arm64로 바꾸고 macOS arm64 환경에서 실행합니다. 다른 OS용 바이너리를 섞지 마세요. 아래의 독립 실행형 CPU 빌드와 Studio ZIP은 따로 배포합니다. Studio를 사용할 때는 이 문서의 하단 CPU 전용 제한 대신 CLI.md를 참고하세요.

## FORM · CPU 독립 실행 빌드

자신의 SketchUp 파일을 열고 3D 공간을 탐색한 뒤 선택한 구도로 CPU 광선 추적 이미지와 편집용 지시문을 저장하는 로컬 도구입니다. 기존 FORM에서 일반 모델 처리 코드를 분리한 배포 준비판입니다.

## 사용

1. 운영체제에 맞는 ZIP을 **폴더 전체**로 풉니다. macOS Apple Silicon은 FORM 폴더 안의 FORM, Windows x64는 FORM.exe를 실행합니다. Windows 패키지는 검증 전입니다. 운영체제 보안 경고를 우회하지 마세요.
2. 실행 창을 유지하고 WebGL2 브라우저에서 신뢰하는 SKP를 선택합니다. 서버는 임의의 로컬 포트에만 열립니다. 실행 창의 주소는 공유하지 마세요. R과 Enter로 다시 열고 Q와 Enter로 종료합니다.
3. 드래그로 둘러보고 WASD로 이동합니다. Q/E로 높이를 조절합니다. 바닥을 더블클릭하면 1.5m 위로 이동합니다. 지붕에서 Shift + 더블클릭하면 아래 2~6m 안의 첫 표면을 찾습니다. 가구나 중간 천장이 선택될 수 있습니다.
4. 시작 위치는 주요 형상에 맞춥니다. 전체 보기로 떨어진 객체까지 확인할 수 있습니다. 시점 기억은 현재 모델을 닫을 때까지 유지됩니다.
5. 시점 고정 후 렌더 품질을 골라 **렌더 PNG + 프롬프트**를 누릅니다. 다운로드되는 FORM.zip에는 render.png와 prompt.txt가 들어 있습니다. 뷰어 PNG는 별도 화면 캡처입니다.

## 범위

- SKP는 512 MiB 이하, 렌더는 최대 1,200만 삼각형입니다. 복잡한 모델은 메모리나 시간 제한에 걸릴 수 있습니다. GLB는 자체 포함된 파일의 뷰어만 지원합니다.
- 기본 CPU 렌더러는 광원과 투명도를 근사합니다. 텍스처는 최대 2048px로 축소될 수 있습니다. 모든 SKP 버전, 외부 참조, 특수 재질의 동일 표현을 보장하지 않습니다.
- 유료 API, 원격 업로드, 생성형 AI 런타임, 특정 모델의 텍스트 복원 마스크는 포함하지 않습니다. 편집용 지시문은 현재 카메라와 조명 설정으로 생성됩니다. 다른 서비스로 전송할지는 사용자가 선택합니다.

## 소스 빌드

Python 3.12, Node.js 22와 C++17 컴파일러가 필요합니다. macOS에서는 Xcode Command Line Tools, Windows에서는 Visual Studio 2022 x64 Native Tools 명령 프롬프트를 사용합니다. 저장소 루트에서 실행합니다.

macOS

```sh
python3.12 -m venv .venv
source .venv/bin/activate
```

Windows cmd

```bat
py -3.12 -m venv .venv
call .venv\Scripts\activate.bat
```

공통

```sh
python -m pip install --only-binary=:all: -r build-requirements.txt
npm ci --ignore-scripts --no-fund --no-audit
python build.py
```

빌드 시 dist/FORM이 다시 생성됩니다. 여기에 사용자 파일을 저장하지 마세요. 개발 중에는 python build.py --source 후 python start.py로 실행할 수 있습니다.

테스트는 자체 생성한 SKP를 사용합니다. Mac에서는 `python tests/smoke.py dist/FORM/FORM`, Windows에서는 `python tests/smoke.py dist/FORM/FORM.exe`를 실행합니다.

## 공개 전 점검

GitHub Actions는 workflow_dispatch 수동 실행 전용입니다. 사용 가능 요금과 한도를 확인한 뒤 실행합니다. 빌드 및 테스트를 통과한 ZIP만 임시 아티팩트로 보관합니다. 자동 릴리스나 업로드 권한은 설정하지 않았습니다.

공개 전 Windows 실기기, 깨끗한 Mac에서 재검증하고 배포 서명, 공증, 제3자 고지와 프로젝트 라이선스를 확인해야 합니다. Three.js 및 fflate 고지는 루트에, Python 의존성 관련 고지는 패키지 notices 폴더에 있습니다. 원본 SKP, 결과 이미지, 모델 가중치, 인증정보, 테스트 로그는 저장소에 포함하지 않습니다.
