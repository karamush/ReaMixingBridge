# ReaMix — рабочий процесс сведения/мастеринга

Документ описывает повторяемый процесс работы с проектом через `reamix`.

## 0. Подключение

- Установи Lua-мост из ReaScripts (пакет **ReaMix Bridge** через ReaPack), запусти действие `Karamush Mix Bridge.lua`, затем `Show ReaMix IPC Path.lua` — оно печатает путь к `ipc/`.
- Сохрани путь: `reamix config set-ipc "<путь к ipc>"` (или задай `REAMIX_IPC_DIR` / `REAMIX_ROOT`). Проверка: `reamix config show`, `reamix doctor`.

## 1. Подготовка и безопасность

1. Проверить мост:
   ```powershell
   $py = '.\.venv\Scripts\python.exe'   # или свой python с установленным reamix
   & $py -m reamix doctor
   ```
2. Снять живое состояние и сделать **снимок проекта рядом с оригиналом** (чтобы не поломать относительные пути к медиа):
   ```python
   from pathlib import Path
   from reamix import Bridge
   b = Bridge()
   b.save_project_copy(Path("snapshots") / "<имя> - ReaMix before.rpp")  # путь рядом с .rpp проекта
   ```
   `save_project_copy` не меняет активный проект и его `dirty`, но сохраняет текущее (включая несохранённые) состояние.
3. Сохранить в `work/<проект>/`:
   - `state.json` — `tracks()`, `fx_list()`, `params`, `sends`, `envelopes`, `markers`, `render_settings()`; это «паспорт» до изменений;
   - рендер исходного микса и его анализ (`analyze_file(..., make_plots=True)`).

> **Индексы дорожек меняются**, если пользователь удаляет/добавляет треки. Перед каждым заходом заново бери `b.tracks()` и ищи дорожку по имени/`guid`, а не по зашитому номеру. Индексы FX/параметров/айтемов — 0-based, дорожки — 1-based, мастер — `"master"`.

## 2. Диагностика

- Полный микс: `analyze_file` → LUFS-I, LRA, true peak, crest, clipping, DC, stereo corr, side/mid, mono loss, полосы, warnings; PNG: waveform + RMS, spectrogram, spectrum.
- Стемы: временно выбрать все дорожки и отрендерить `RENDER_SETTINGS=128` (selected tracks via master), `RENDER_BOUNDSFLAG=1`, `format='evaw'`, `pattern='$track'`. Для одного-двух стемов это быстрее; помни, что stems через master не обязательно равны сумме master mix (особенно с folder-FX).
- Анализ по секциям: резать рендер по маркерам и считать LUFS/RMS/полосы на каждом участке.
- Проверка плагинов: в отдельной временной вкладке (`action.run(40859)`) на шумовом файле; сравнить рендер с плагином и без; закрыть вкладку `40860` после `save_project_as` во временный `.rpp`. Не трогай рабочий проект для тестов плагинов.

## 3. Внесение изменений

- Фейдеры/панорама/mute: `set_track(track, vol_db=..., pan=..., mute=...)`.
- Эквалайзер: `add_pro_q4(bridge, track, bands)` из `reamix.plugins` (один round trip на весь эквалайзер, до 8 полос). Пример:
  ```python
  from reamix import add_pro_q4
  add_pro_q4(b, 12, [
      {'type': 'low_cut', 'freq': 32, 'slope': 24},
      {'type': 'bell', 'freq': 190, 'gain_db': -4.0, 'q': 1.0},
      {'type': 'bell', 'freq': 750, 'gain_db': 3.0, 'q': 0.9},
  ])
  ```
- Сложные плагины (Pro-R, Pro-C 2, Pro-L 2, ReaLimit) — через `fx.set_params` батчем; см. `docs/PLUGIN_MAPPINGS.md`.
- Пространство: две возвратные шины (`FX Plate Vox`, `FX Room`) с Pro-R + Pro-Q 4 (HPF/LPF), посылы `add_send(src, dest, vol_db=..., mode=0)`.
- Мастер: порядок `MSED → Pro-Q 4 → Pro-C 2 → Pro-L 2`. Pro-C 2 — лёгкая клеевая компрессия; Pro-L 2 — финальный лимитер (`Gain` — драйв, `Output Level` — потолок, ставить −1.5 dBTP, чтобы измеренный true peak был ≤ −1.0).
- Каждое изменение логируй в `changes.json`: track, поле, старое → новое, зачем.

## 4. Рендер и проверка

- `Bridge.render(...)` настраивает рендер и запускает действие REAPER `42230` (auto-close render dialog), затем ждёт файлы из `RENDER_TARGETS`.
- Рендер полного микса ~45–60 с на этом проекте; короткий тест — `bounds='time_selection'` (задать `transport.set(time_sel=[a,b])`), 10–15 с.
- **Всегда проверяй, что рендер не тишина** (`silence_ratio < 1`) и что метрики совпадают с ожидаемыми.
- **Не перезаписывай существующий файл рендера**: используй уникальные ASCII-имена для тестов; перед финальным рендером удали старый целевой файл (иначе REAPER может показать модальный запрос на overwrite, и команда `render.start` зависнет до таймаута). Не передавай кириллицу в `pattern` — REAPER заменит её на `_`/`?`.
- **Известный глюк REAPER 7.83**: после простоя/сохранения offline-рендер может внезапно выдавать 100% тишину, хотя playback работает. Лечится переключением всех master FX `enabled=false → true` (или коротким рендером выбранной дорожки) перед рендером. В `Bridge.render` это не встроено — делай в скрипте-обёртке.
- После рендера снова прогнать `analyze_file` и сравнить с предыдущей версией: LUFS, TP, clipping, LRA, crest, полосы, corr, side/mid, секционные LUFS.

## 5. Версии и выдача

- Промежуточные рендеры: `work/<проект>/renders/v01_*.wav`, `v02_*`...
- Финал: `work/<проект>/deliverables/ReaMix_v*_master.wav` (24-bit/44.1k) + MP3 320k превью.
- Снимок после каждого этапа: `project.save_copy` рядом с оригиналом (не перезаписывать оригинальный `.rpp`).
- Отчёт: что изменено, таблица метрик (до/после), на что обратить внимание, как быстро откатить/подкрутить.
- Откат: открыть нужный снимок `.rpp` в REAPER; либо `b.call('fx.remove'...)`/возврат фейдеров по логу.

## 6. Полезные команды

```powershell
# диагностика моста
& $py -m reamix doctor
& $py -m reamix ping
& $py -m reamix tracks
& $py -m reamix fx 12
& $py -m reamix params 12 0
& $py -m reamix analyze "renders/mix_master.wav" --report-dir "reports"
```

## 7. Чего не делать

- Не запускать одноразовые скрипты из `work/<проект>` повторно без снимка: они не идемпотентны (добавляют FX/шины повторно).
- Не читать `RENDER_STATS` / `RENDER_STATS_SUMMARY` через `GetSetProjectInfo_String` с пустой строкой: в REAPER 7.83 это вызывает модальный запрос и убивает контекст скрипта.
- Не сохранять оригинальный `.rpp` через `project.save_as`/`Main_SaveProject` без явного согласия пользователя: работай через `save_copy` и отдельные снимки.
