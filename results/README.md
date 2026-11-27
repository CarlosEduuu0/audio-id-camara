# Resultados dos experimentos

Gerados em 26/11/2026 a partir de 8 sessões deliberativas do Plenário (base) e 3 sessões fora da base. Fonte: Câmara dos Deputados.

| Arquivo | Conteúdo | Script |
|---|---|---|
| `calibration.csv` | Grade de 448 combinações de limiares sobre as 48 consultas de calibração | `backend/experiments/calibrate.py` |
| `accuracy_predictions.csv` | Veredito, cortes e erro de horário de cada uma das 112 consultas de teste | `backend/experiments/run_accuracy.py` |
| `accuracy_summary.csv` | Acurácia por classe, falso positivo, precisão e revocação de cortes (τ = 0,5, 1,0 e 1,7 s) e erro de procedência, por condição | `backend/experiments/run_accuracy.py` |
| `scaling_raw.csv`, `scaling_summary.csv` | Carga e construção, consulta completa (busca + segmentação + decisão), candidatos, memória, votos por acaso e falso positivo com 1, 2, 4, 6 e 8 sessões, 10 repetições | `backend/experiments/run_scaling.py` |
| `fft_raw.csv`, `fft_summary.csv` | DFT ingênua, FFT radix-2 própria e NumPy, n de 2^4 a 2^14, 10 repetições, com erro máximo | `backend/experiments/run_fft.py` |
| `extraction_raw.csv`, `extraction_summary.csv` | Tempo de extração de fingerprints para 1 a 32 min de áudio, 10 repetições | `backend/experiments/run_fft.py` |
| `fits.csv` | Parâmetros e R² dos ajustes por mínimos quadrados desenhados nas figuras | `backend/experiments/plots.py` |
| `fig_confusion_clean.png`, `fig_confusion_degraded.png` | Matrizes de confusão no teste (limpo e Opus 16 kbit/s) | `plots.py` |
| `fig_build_time.png`, `fig_query_time.png`, `fig_memory.png`, `fig_candidates.png`, `fig_spurious_votes.png` | Curvas em função do número de hashes N (a de votos por acaso usa só consultas de teste fora da base) | `plots.py` |
| `fig_fft.png` | Tempo × n em escala log-log, com curvas de referência n² e n log n para n ≥ 256; `fits.csv` traz os ajustes e a inclinação log-log | `plots.py` |
| `fig_extraction.png` | Tempo de extração × número de janelas | `plots.py` |

Consultas, fingerprints e metadados ficam em `data/` (não versionado) e são recriados pelos comandos do README principal.
