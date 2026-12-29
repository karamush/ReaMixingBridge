# Калибровки плагинов (REAPER 7.83, 44.1–48 кГц)

Значения получены через `TrackFX_SetParamNormalized` + чтение `TrackFX_GetFormattedParamValue`. Нормализованные значения — 0..1; `fx.set_params` принимает `{"param": index, "normalized": value}`. Перед использованием сверяй имена/индексы через `b.fx_params(track, fx)`: у разных версий плагина они могут поменяться.

## FabFilter Pro-Q 4 (`VST3: Pro-Q 4 (FabFilter)`)

716 параметров. **23 параметра на полосу**, нумерация полос с 1. База полосы `N`: `base = (N-1)*23`.

| Смещение | Параметр | Примечание |
|---:|---|---|
| 0 | Band N Used | toggle: 1 = используется |
| 1 | Band N Enabled | toggle: 1 = включена |
| 2 | Band N Frequency | normalized → `f = 10 * 3000^n` Гц (10…30000) |
| 3 | Band N Gain | `dB = 60*(n-0.5)` (−30…+30) |
| 4 | Band N Q | `Q = 0.025 * 1600^n` (0.025…40; 1.0 = 0.5) |
| 5 | Band N Shape | `0 Bell`; `1/12 Low Shelf`; `2/12 Low Cut`; `4/12 High Shelf`; `5/12 High Cut`; `6/12 Notch`; `8/12 Band Pass`; `9/12 Tilt Shelf`; `11/12 Flat Tilt`; `1 All Pass` |
| 6 | Band N Slope | `0.2 → 12 dB/oct`; `0.4 → 24`; `0.5 → 30`; `0.6 → 36`; `0.8 → 72`; `1 → Brickwall` |
| 7 | Band N Stereo Placement | 0.5 = Stereo |
| 8…22 | Speakers, Dynamics, Sidechain, Spectral, Solo | для статического EQ не трогаем |

Удобная обёртка: `reamix.add_pro_q4(bridge, track, bands)` (`bands` — список словарей `type/freq/gain_db/q/slope`). Она сбрасывает слоты 1..8 (`Used=0`) и программирует нужные.

## FabFilter Pro-R (`VST3: Pro-R (FabFilter)`)

222 параметра; индексы 0..6:

| Индекс | Параметр | Шкала |
|---:|---|---|
| 0 | Space | normalized → мс: 0.2→750, 0.3→1250, 0.4→1850, 0.5→2500, 0.6→3200, 0.7→4000, 0.8→5200, 1.0→10000 |
| 1 | Decay Rate | 0→50%, 0.25→70.7%, 0.5→100%, 0.75→141%, 1→200% |
| 2 | Brightness | 0..100% = normalized |
| 3 | Character | 0..100% = normalized |
| 4 | Distance | 0..100% = normalized |
| 5 | Stereo Width | 0→0%, 0.25→30%, 0.5→60%, 0.75→90%, 1→120% |
| 6 | Mix | 0.1 = 100% wet (по умолчанию 1.0 — только wet; удобно для send-шины) |

## FabFilter Pro-C 2 (`VST3: Pro-C 2 (FabFilter)`)

183 параметра; важнейшие:

| Имя | Шкала |
|---|---|
| Style | `Clean 0`, `Classic 1/7`, `Opto 2/7`, `Vocal 3/7`, `Mastering 4/7`, `Bus 5/7`, `Punch 6/7`, `Pumping 1` |
| Threshold | `dB = 60*n − 60` (−60…0) |
| Ratio | 0→1:1, .25→1.38, .5→2.75, .6→4.0, .75→7.0, 1→100:1 (для ~2:1 ≈ 0.41; для 2.07:1 = 0.41) |
| Knee | `dB = 72*n` (0…72) |
| Attack | .1→0.25 ms, .25→3.91, .5→31.25, .75→105.5, 1→250 |
| Release | .2→56.5 ms, .4→198, .6→456, .8→945, 1→2500 |
| Wet Gain | `dB = (n-0.5)*72` (−36…+36) |
| Auto Release / Auto Gain | toggle (1 = On). Для прозрачной шинной компрессии Auto Gain обычно выключают и добавляют громкость лимитером. |

## FabFilter Pro-L 2 (`VST3: Pro-L 2 (FabFilter)`)

168 параметров; важнейшие:

| Имя | Шкала |
|---|---|
| Gain | `dB = 30*n` (0…+30) |
| Output Level | `dBTP = 30*(n-1)` (−30…0); для −1.5 dBTP → n = 1 − 1.5/30 = 0.95 |
| Style | `Transparent 0`, `Punchy 1/7`, `Dynamic 2/7`, `Allround 3/7`, `Aggressive 4/7`, `Modern 5/7`, `Bus 6/7`, `Safe 1` |
| Oversampling | 0=Off, .25=2x, .5=8x, .75=16x, 1=32x |
| True Peak Limiting | toggle; по умолчанию On |
| Attack / Release | по умолчанию 275 ms / 400 ms — для мастера ок |

Проверено: при Output Level −1.5 dBTP наш 4×-анализатор показывает TP ≈ −1.48 dBTP. При −1.0 dBTP может показать около −0.6…−0.7 dBTP — для запаса ставь −1.5.

## Cockos ReaLimit (`VST: ReaLimit (Cockos)`)

6 параметров:
- Threshold: `dB = -60 + 72*n` (0.8333 → 0 dB)
- Ceiling: `dB = 60*(n-1)` (1.0 → 0 dB; −1.0 dB → n = 0.98333)
- Release: 0→inf, 0.25→18 ms, 0.5→12, 0.75→8.5, 1→6 (меньше n = медленнее)
- Bypass/Wet/Delta — общие.

## FabFilter Pro-DS (`VST3: Pro-DS (FabFilter)`)

157 параметров. Полезные по умолчанию: `Mode 0 = Single Vocal`, `Threshold 0.4 = −36 dB`, `Range 0.25 = 6 dB`, `Band Processing Wide Band`, HP 7 кГц / LP 14 кГц. Использовать при жалобах на сибилянты; точные шкалы Threshold/Range отдельно не калибровались.

## JS-плагины, которые пригодились

- `JS: Soft Clipper/Limiter` — Boost (дБ), Output Brickwall (дБ), Bypass, Wet, Delta. Уже стоит на `Guitar Rhythm` и `Guitar Solo` (по умолчанию Boost 0, Brickwall 0).
- `JS: Reverb (Zita-Rev1 port) by chmaha` — 15 параметров с физическими шкалами (Delay ms, RT Mid s, F Damp Hz, EQ…). Альтернатива Pro-R.
- `JS: Delay (ZamDelay port) by chmaha` — Time ms, LPF Hz, Feedback %, Dry/Wet %, Gain dB.

## Что не читать/не делать

- **Не читать `RENDER_STATS` / `RENDER_STATS_SUMMARY`**: в REAPER 7.83 `GetSetProjectInfo_String` с пустой строкой вызывает модальное окно и обрывает скрипт.
- **Кириллица в `RENDER_PATTERN`** превращается в `?`/`_`; используй ASCII-шаблон, а файл переименовывай после.
- **Существующий целевой файл рендера** может привести к зависанию на модальном вопросе overwrite; удаляй его перед рендером или используй уникальное имя.
- **Тихий offline-рендер**: если рендер внезапно даёт 100% тишину, переключи все master FX `enabled=false→true` и повтори; проверяй `silence_ratio`.
- `soundfile` на Windows может не открыть файл с кириллицей в пути — копируй/переименовывай в ASCII для анализа.
