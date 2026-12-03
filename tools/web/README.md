# tools/web — AFL 경기장 대시보드 페이지 빌드

데이터 JSON을 내장한 정적 스냅샷 페이지를 만든다. 결과물은 `data/web/`에 두며, 이 폴더는 `.gitignore` 대상이다.

## 순서 (레포 루트에서, PowerShell)

```powershell
mkdir data\web -Force

# 1) 경기별 walk-forward 예측 재현 (게이트와 같은 코드, 2026 홀드아웃 잠금)
#    가장 최신 피처 파일을 넣는다. GPU면 마지막 인자를 cuda로.
$feat = (Get-ChildItem storage\raw_snapshots\features\*.parquet | Sort-Object LastWriteTime | Select-Object -Last 1).FullName
python tools\web\reproduce_walkforward.py $feat data\web\wf_predictions.parquet 100 cuda

# 2) 페이지 데이터 JSON 생성 (마지막 인자 = 1단계 Optuna 횟수)
python tools\web\build_data.py afl_predict.db data\web\wf_predictions.parquet docs\gate_results.md data\web\data.json 100

# 3) 템플릿과 합쳐 HTML 생성
python tools\web\build_page.py tools\web\template.html data\web\data.json data\web\afl_ground.html
```

`data\web\afl_ground.html`을 브라우저로 열면 된다. 게시된 페이지를 갱신하려면 이 파일을 Claude에게 주고 같은 artifact에 다시 게시해 달라고 하면 된다.

## 주의

- 1단계는 `evaluation.gate.run_gate`를 그대로 돌리므로 시간이 걸린다. CPU로 돌릴 때는 `$env:OMP_NUM_THREADS=1`을 먼저 설정한다.
- `--final-eval`은 쓰지 않는다. 2026은 실제로 킥오프 전에 저장된 예측(`predictions` 테이블)만 표시한다.
- 북메이커 확률은 AusSportsBetting 종가만 쓴다(Squiggle 합의값 제외).
