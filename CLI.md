## 0.4.6 개발본 · 원본 보존 검사

아래 GitHub 다운로드 링크는 0.4.5용입니다. 이 절은 0.4.6 개발본에 적용됩니다. 기존 모델과 같은 시점에서 비교하려면 이전 결과의 camera.json을 지정하세요. 자동 구도는 사용자 시점을 복원하지 못합니다.

- Photo AI는 출력 해상도로 Cycles를 렌더하고 카메라와 실제 투영을 대조합니다. **observed**는 원본 장면과 렌더에서 읽거나 계산한 값입니다. 소실점은 가로·세로·깊이 축을 투영한 동차 좌표입니다. 마지막 성분이 0이면 무한원입니다. **inferred**는 모델의 계층과 재질 이름에 근거한 분류 및 조명 가정입니다. 깊이 차와 법선으로 찾은 가림·접촉 후보는 실제 접촉을 증명하지 않습니다.
- CLI에서 surface.png는 16비트 RGB입니다. 빨강은 재질 번호, 초록은 시점 기준 깊이(mm), 파랑은 배치 번호입니다. 번호는 1부터 시작하고 0은 배경입니다. 깊이와 배치가 65535에 도달하면 해당 영역을 잠급니다. normal.png는 기하 법선을 0~65535에 대응시킵니다. instances.json은 계층과 배치를, materials.json은 재질을 기록합니다. 유리 앞면까지 측정하고 별도로 유리 뒤 인쇄 영역도 검사합니다.
- protected.png의 흰색 부분은 AI 합성으로 바꿀 수 없습니다. 인쇄 및 텍스처, 명시된 문자와 로고, 유리, 배경, 재질 불명, 모서리와 깊이 경계 등을 포함합니다. SDXL 출력은 배치·재질별 밝기 차이만 추출합니다. 8비트 채널 변화량은 최대 10이며 이웃한 픽셀 사이 변화량의 차이는 최대 3입니다. 보호 영역과 투영 검사에 실패하면 결과를 저장하지 않습니다. 식별되지 않은 문자, 투명체의 중첩, 실제 조명 배광, 사진다움은 자동 확인할 수 없습니다.
- 브라우저 ZIP의 report.json과 CLI 결과에서 verification을 확인하세요. 보호 검사와 사진 품질 평가는 별개입니다. 모든 타일이 제외되거나 유효한 변화가 없으면 Cycles 결과로 명시합니다. 모델의 구성요소 이름과 이미지는 비공개 자료일 수 있습니다.
- 이전 렌더의 인쇄 영역 색까지 고정하려면 같은 SKP로 생성된 기존 CLI 결과 폴더에서 camera.json, render.png, coverage.raw를 함께 사용하세요. 마스크는 한 픽셀이라도 어긋나면 거부합니다. 입력 파일끼리 같은 출처인지는 사용자가 확인해야 합니다. 기본 경로는 이번 물리 렌더의 색을 보호하므로 이전 조명의 색과 다를 수 있습니다.

Windows의 FORM 폴더에서 실행하는 예입니다. Mac에서는 실행 파일을 `./form.command`로 바꾸세요. 새 폴더에 출력되며 기존 결과는 유지됩니다.

```powershell
.\form.cmd render room.skp --camera previous/camera.json --photo-ai --protect previous/render.png previous/coverage.raw -o next
```

## Mac에서 앱으로 시작

터미널 없이 시작하려면 [Apple Silicon용 FORM.app 안내](https://github.com/yeyiwon/FORM#mac-start)를 확인하세요. 자동 설치용 ZIP과 개발용 CLI ZIP은 별개입니다. Mac 앱은 Apple 배포 서명과 공증 전 시험판으로 다운로드 후 실행이 차단될 수 있습니다. 아래의 Blender와 Python 수동 설치 안내는 CLI ZIP 사용자용입니다.

## Windows에서 바로 시작

[FORM-Setup.exe](https://github.com/yeyiwon/FORM/releases/download/v0.4.5/FORM-Setup.exe)를 실행하면 현재 사용자에게 Blender와 로컬 AI가 설치되고 기본 브라우저에서 FORM이 열립니다. 실행은 모델 다운로드를 포함하므로 먼저 [SDXL](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0)과 [ControlNet](https://huggingface.co/diffusers/controlnet-canny-sdxl-1.0-small)의 사용 조건을 확인하세요. 최초 약 7.3 GB의 모델과 별도 실행 환경을 받습니다. 설치 창을 열어 둔 상태에서 내 모델 선택 → 시점 고정 → 4K 또는 8K 로컬 AI → 렌더 PNG + 프롬프트를 선택하세요. 다음에도 같은 EXE를 엽니다.

아래는 터미널을 직접 사용하고 싶은 경우에만 필요합니다.

## 고해상도 로컬 생성형 AI · CLI

Windows x64는 [전체 ZIP](https://github.com/yeyiwon/FORM/releases/download/v0.4.5/FORM-Windows-x64.zip)을 모두 풀고 FORM 폴더에서 PowerShell을 열어 실행합니다. Python 설치나 SketchUp 확장은 필요하지 않습니다.

```powershell
.\Install-AI.cmd
.\form.cmd doctor
.\form.cmd render "C:\Models\library.skp" --photo-ai --size 4k -o ".\result-4k"
```

설치 프로그램에서 모델 조건과 용량을 확인한 후 동의하면 Blender 5.2, 전용 Python, SDXL과 Canny ControlNet을 다운로드하고 오프라인 추론을 검사합니다. 인터넷은 최초 설치에 필요합니다. 모델 약 7.3 GB와 실행 환경은 ZIP에 포함되지 않습니다. 무료 설치이며 유료 API 키를 사용하지 않습니다. NVIDIA 드라이버와 GPU 메모리, RAM을 확인하세요. CPU 추론은 오래 걸릴 수 있습니다. 설치 확인과 실제 대형 장면 처리에 필요한 메모리는 다릅니다.

카메라를 지정하지 않으면 모델 경계로 자동 구도를 계산합니다. FORM에서 저장한 같은 모델의 카메라를 사용하려면 아래처럼 실행합니다. 출력 폴더는 매번 새로 지정합니다.

```powershell
.\form.cmd render "C:\Models\library.skp" --camera ".\result-4k\camera.json" --photo-ai --size 8k --samples 64 -o ".\result-8k"
```

- 긴 변 3840 또는 7680으로 종횡비를 유지하며 최대 4천만 픽셀까지 지원합니다. 정사각형 8K는 한도 초과입니다. --size를 생략하면 카메라 해상도를 씁니다.
- before.png는 물리 렌더, render.png는 최종 합성, tiles.json과 report.json은 추론 설정 및 검출 영역의 변경 픽셀 수입니다. camera.json에는 재사용할 카메라가 들어 있습니다.
- 바닥이나 타일 이름이 있는 재질은 AI가 새 줄눈을 만드는 것을 줄이기 위해 부드러운 조명 변화만 반영합니다.
- --photo-ai는 4K·8K 로컬 AI와 같은 처리 경로입니다. 0.4.6에서는 --protect와 함께 쓸 수 있습니다. --ai와는 동시에 지정하지 마세요. Mac은 기존 모델 설치 후 ./form.command를 사용합니다. SketchUp 버튼은 기존 방식으로 동작합니다.
- Cycles는 출력 해상도로 계산합니다. SDXL은 긴 변 최대 2160의 작업 영상에서 여러 구역을 겹쳐 생성합니다. 16GB 환경은 한 구역의 긴 변을 최대 832픽셀로 나눠 처리합니다. 최종 출력 해상도는 같습니다. 원본에 생성된 조명과 표면 차이를 적용하며, 영상 재질과 깊이 경계, 강한 윤곽을 보호합니다. 모든 이미지 텍스처를 보수적으로 가리므로 일부 목재·벽면도 그대로 남습니다. 기하 문자, 투명 재질과 작은 글자의 완전 보존은 보장되지 않습니다. 저장된 전후 이미지를 꼭 확인하세요.
- 임의의 SKP에 적용하는 범용 설정입니다. 검증 도서관만의 개별 판재·잎 좌표와 사유 배경은 포함하지 않습니다. 목재 지도는 [Poly Haven Wood Table 001](https://polyhaven.com/a/wood_table_001)의 [CC0](https://polyhaven.com/license) 자료입니다.

# FORM Studio CLI

**기본 Cycles 설치** Windows x64는 form.cmd를 열고 Y를 누르면 공식 Blender 5.2.6 ZIP(약 406 MB)을 내려받아 SHA-256을 확인하고 사용자 폴더에 풉니다. 시스템 설치나 관리자 권한은 필요 없습니다. Mac은 무료 Blender 5.2를 먼저 설치하세요. [Blender 다운로드](https://www.blender.org/download/). Windows x64 또는 Apple Silicon에 맞는 ZIP 전체를 풀고 vendor 폴더를 유지하세요. Python, Node, API 키를 따로 설치할 필요가 없습니다. 별도로 설치한 Blender를 사용한다면 FORM_BLENDER 환경 변수를 해당 실행 파일의 절대 경로로 지정하세요. Windows는 기본 설치 폴더, Mac은 응용 프로그램의 Blender.app을 찾습니다. macOS에서 보안 경고가 나오면 우회하지 마세요.

**마우스로 사용** Windows의 form.cmd 또는 Mac의 form.command를 열고 실행 창을 유지합니다. 브라우저에서 SKP를 선택합니다. 모델은 컴퓨터 안에서만 처리됩니다. 지붕 위 Shift + 더블클릭으로 아래쪽 표면으로 이동하거나 바닥을 더블클릭하세요. WASD로 이동하고 Q/E로 높이를 조절합니다. 시점 고정 후 Studio를 고르고 렌더 버튼을 눌러 ZIP을 받습니다. ZIP 속 camera.json은 CLI에서 같은 시점으로 재사용할 수 있습니다. Q와 Enter로 서버를 종료합니다.

**Windows PowerShell** · 압축을 푼 FORM 폴더에서 실행합니다.

```powershell
.\form.cmd doctor
.\form.cmd render "C:\Models\room.skp" -o "output"
.\form.cmd render "C:\Models\room.skp" --camera "output\camera.json" --samples 64 -o "final"
```

**Mac 터미널** · 압축을 푼 FORM 폴더에서 실행합니다.

```sh
./form.command doctor
./form.command render "$HOME/Downloads/room.skp" -o output
./form.command render "$HOME/Downloads/room.skp" --camera output/camera.json --samples 64 -o final
```

room.skp 부분을 실제 파일 경로로 바꾸세요. 처음 실행하면 주요 형상을 기준으로 전체 구도를 잡습니다. 실내 시점은 뷰어에서 먼저 선택하세요. 출력 폴더는 기존 파일을 보호하기 위해 새 이름이어야 합니다. render.png, prompt.txt, camera.json, report.json이 저장됩니다. 인쇄 재질이 감지되면 ink.png도 저장됩니다. 이 파일은 표지와 글자가 포함되므로 외부 공유에 주의하세요.

**렌더** 기본값은 1536×1024, 32샘플입니다. Cycles의 Metal, OptiX, CUDA, HIP, oneAPI 장치를 순서대로 확인하며 없으면 CPU로 실행합니다. 장치 오류가 발생하면 --cpu로 재시도하세요. --samples는 1~128입니다. 512 MiB 이하, 최대 1,200만 삼각형의 신뢰하는 파일만 사용하세요. 메모리가 부족하면 더 작은 모델로 시도하세요.

**원본 보존** 형상과 인스턴스 위치를 유지하며 정확히 겹친 기본 뒷면보다 칠해진 면을 우선합니다. 재질명에서 cover, print, book, signage, 표지, 문자 등을 인식해 해당 이미지 텍스처를 별도 패스로 다시 투영합니다. 임의 재질명이나 기하 형태로 만든 문자는 자동 식별하지 못할 수 있습니다. 유리는 투명하게 근사합니다. 외부 배경을 임의로 추가하지 않습니다. 카메라를 움직이면 투영과 가림이 달라집니다.

고급 검증 옵션 --protect 기준.png 마스크.raw는 동일 모델의 같은 구도와 크기에서만 --camera와 함께 사용하세요. 마스크는 행 우선 8비트 1채널이며 0보다 큰 곳을 기준 RGB로 복원합니다. 기존 일반 모드는 자동 인식한 영역과의 교집합/합집합이 90% 미만이면 중단합니다. 0.4.6 --photo-ai는 완전 일치를 요구합니다. 유사 구도를 자동으로 완전히 구별할 수 없으므로 기준 파일의 출처를 확인하세요. 기본 모드에서는 별도 기준 이미지가 필요 없습니다.

이 버전은 Cycles 물리 렌더와 OpenImageDenoise를 사용합니다. 생성형 AI는 선택 사항입니다. 유료 API 호출이 없습니다. Windows EXE는 첫 실행 시 로컬 모델을 받습니다. 고급 재질·배광은 원본 SKP에 있는 정보에 따라 달라집니다. 배포용 서명과 Windows 실기기 검증은 아직 진행 전입니다.

## SketchUp 안에서 실행

Windows EXE에서 로컬 AI 준비가 끝났다면 별도 설치는 필요 없습니다. ZIP만 사용할 경우 Install-AI.cmd를 실행해 READY를 확인하세요. 데스크톱 SketchUp에서 운영체제에 맞는 RBZ를 압축 해제 없이 확장 관리자 → 확장 설치로 선택합니다. RBZ는 ZIP 안에도 있습니다. 서명 전 테스트 빌드이므로 보안 정책이 차단할 경우 설정을 낮추지 말고 독립 ZIP을 사용하세요. SketchUp 웹 버전에서는 독립 ZIP을 사용하세요.

1. Blender 5.2가 준비되면 SketchUp에서 모델을 열어 일반 원근 투시로 구도를 잡습니다. 2점 투시와 평행 투영, 화면 비율과 다른 고정 종횡비는 지원하지 않습니다.
2. 도구 모음의 카메라 버튼을 누르면 현재 구도로 AI 렌더가 시작됩니다. 직접 설정하려면 확장 프로그램 → FORM Studio에서 현재 뷰를 확인하고 조명과 품질을 고릅니다. 렌더 시작 시 그 시점의 카메라와 임시 SKP 복사본을 사용합니다. 단면, 태그 가시성, 스타일 등은 변환 결과와 다를 수 있습니다.
3. 결과 슬라이더를 좌우로 움직여 창과 가구, 표지를 확인한 뒤 PNG와 프롬프트를 각각 새 파일명으로 저장합니다.

## 선택 사항 · 오프라인 로컬 AI

기본 Cycles는 재질 설명을 프롬프트에 기록합니다. 로컬 AI를 켜면 영어로 작성한 설명을 이미지 생성에도 사용합니다. CLI는 render 명령에 `--ai --prompt "soft daylight, natural oak grain"`을 추가합니다. AI는 미세한 디테일을 바꿀 수 있으므로 문자와 형태 보존이 중요하면 먼저 기본 렌더와 비교하세요.

Windows x64에서는 ZIP을 모두 풀고 **Install-AI.cmd**를 실행합니다. Y 한 번으로 Blender 5.2, uv를 통한 전용 Python 3.12 환경, PyTorch, [SDXL](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0) 및 [Canny Small](https://huggingface.co/diffusers/controlnet-canny-sdxl-1.0-small)을 준비합니다. 모델 사용 조건을 먼저 확인하세요. 약 7.3 GB의 모델과 추가 실행 파일을 받습니다. 사용자 드라이브에 25 GiB 이상 여유를 권장합니다. 추론 검사는 개인 모델을 쓰지 않습니다. 신규 NVIDIA 환경에서는 CUDA 12.8 호환 드라이버를 권장합니다. CPU 추론은 매우 느릴 수 있습니다. Mac에서는 Blender 5.2와 Python 3.12를 준비하고 ZIP에서 `python3.12 setup_ai.py`를 실행합니다.

**설치가 멈추면** 디스크 여유와 인터넷 연결을 확인하고 설치기를 다시 실행하세요. 다운로드가 끝난 모델 파일은 해시를 확인해 재사용합니다. 기존 사용자 환경이 있으면 덮어쓰지 않습니다. 오류 메시지가 표시되면 내용을 확인하고 문제가 있는 기존 폴더를 직접 백업한 뒤 재시도하세요. READY는 실제 로컬 AI가 테스트 이미지의 디테일을 바꿨음을 의미합니다. CPU와 GPU 속도, 실제 모델의 품질은 다를 수 있습니다.

신뢰하는 기존 환경만 지정하세요. FORM_AI_HOME 또는 홈 폴더의 .form-local/sdxl-v1 아래에 env(Python 가상환경, torch, numpy, opencv-python, pillow, diffusers, accelerate, transformers, safetensors), base(SDXL base), edge(SDXL Canny ControlNet)가 필요합니다. 두 모델은 Diffusers 디렉터리 형식과 fp16 safetensors가 필요합니다. SketchUp 패널은 폴더 선택도 지원합니다. 가중치와 가상환경은 배포하지 않습니다.

`--lock-detail`은 `--protect`로 지정한 기준 이미지에 조명 변화와 미세한 대비만 제한적으로 합성합니다. 독립 렌더와 구분해서 평가하세요.
