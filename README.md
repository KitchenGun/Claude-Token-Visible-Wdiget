# Claude 토큰 사용량 위젯

Windows 바탕화면에 항상 떠있는 Claude API 토큰 사용량 트래커입니다.

## 설치 방법

1. **Python 3.9+** 설치 확인
2. 이 폴더를 원하는 위치에 저장
3. `setup.bat` 더블클릭 → 가상환경 및 패키지 자동 설치
4. `.env` 파일 열어 API 키 입력

```
ANTHROPIC_API_KEY=sk-ant-...
MONTHLY_BUDGET=20
TOKEN_LIMIT_M=10
```

## 실행

`run.bat` 더블클릭 → 위젯이 바탕화면 위에 뜸 (콘솔 창 없음)

## 부팅 시 자동 시작

`Win + R` → `shell:startup` → 해당 폴더에 `run.bat` 바로가기 붙여넣기

## 주요 기능

- 이번 달 입력/출력 토큰, API 호출 횟수, 추정 비용
- 월 예산 및 토큰 한도 게이지 (90% 이상 시 빨간색 경고)
- 모델별 사용량 바 차트
- 최근 15건 호출 로그
- 호출 기록은 `data/usage_log.json` 에 자동 저장

## 구조

```
claude_widget/
├── src/
│   └── widget.py       # 메인 위젯
├── data/
│   └── usage_log.json  # 호출 기록 (자동 생성)
├── venv/               # 가상환경 (자동 생성)
├── .env                # API 키 설정
├── .env.example        # 설정 템플릿
├── requirements.txt
├── setup.bat           # 최초 1회 실행
└── run.bat             # 매번 실행
```
