# pse 자체 학습기록

## CO2 포집 공정 CTEA 재현 (Aspen Plus + Python)

Park, Mun, Park, Lee (2024), *J. Clean. Prod.* 434, 139887 (NGCC 연계 습식
아민 CO2 포집 + CTEA 경제성 분석)을 Aspen Plus COM 자동화 + 파이썬으로
재현하는 프로젝트.

- 학습자료(PDF): [`study/ctea_pcc_study.pdf`](study/ctea_pcc_study.pdf)
  (Typst 소스: [`study/ctea_pcc_study.typ`](study/ctea_pcc_study.typ))
- 코드: `config.py`, `simulator_interface.py`, `process_pcc.py`,
  `process_compression.py`, `ctea_cost_model.py`, `bayesian_optimizer.py`,
  `main.py`, `test_validation.py`, `explore.py`
- 논문 절 ↔ 코드 매핑: [`CTEA_Paper_Module_Index.md`](CTEA_Paper_Module_Index.md)
  (일부 파일명은 이전 DWSIM 세션 기록이라 현재 구조와 다를 수 있음 — 자세한
  내용은 위 PDF 참고)
- Aspen Plus headless 수렴 탐색 기록(진행 중, 미완):
  [`SESSION_LOG_2026-08-19_aspen_headless.md`](SESSION_LOG_2026-08-19_aspen_headless.md)
- 실행: `pip install -r requirements.txt` 후 `python main.py --mode cost-only`
  (Aspen Plus 없이도 항상 끝까지 도는 경로)
