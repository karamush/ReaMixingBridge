# ReaMixingBridge (`reamix`)

Python-клиент, хелперы для сведения и объективный аудио-анализ для REAPER через **Karamush Mix Bridge** — Lua-мост из репозитория [karamush/REAPER-ReaScripts](https://github.com/karamush/REAPER-ReaScripts) (пакет **ReaMix Bridge**, категория `Mixing/ReaMix Bridge`).

- **Lua-сторона** работает внутри REAPER через `reaper.defer`-цикл и файловую JSON-очередь (`ipc/queue` → `ipc/responses`): не нужны сокеты, плагины-расширения или Web Remote.
- **Python-сторона** (этот репозиторий) даёт `Bridge` для команд, обёртки для Pro-Q 4, анализ рендеров (LUFS, true peak, LRA, спектр, стерео, клиппинг) и CLI.

> Версия пакета/протокола: **0.1.0**. Lua-мост и Python-клиент развиваются вместе.

---

## Установка и запуск за 5 минут

### 1. Lua-мост в REAPER

Через ReaPack: **Extensions → ReaPack → Import a repository**, URL:

```
https://github.com/karamush/REAPER-ReaScripts/raw/main/index.xml
```

Установить пакет **ReaMix Bridge** (категория `Mixing/ReaMix Bridge`). Появятся действия `Karamush Mix Bridge.lua` и `Show ReaMix IPC Path.lua`.

1. Запусти **`Karamush Mix Bridge.lua`** (Actions → Show action list) — мост создаст рядом папку `ipc/` и будет работать в фоне, пока открыт REAPER.
2. Запусти **`Show ReaMix IPC Path.lua`** — в консоль REAPER напечатается путь к `ipc/`, например `<...>/Scripts/Mixing/ReaMix Bridge/ipc`, и готовый сниппет для Python.

> При ручной установке копируй папку `Mixing/ReaMix Bridge` из ReaScripts целиком (с подпапкой `lua/`).

### 2. Python-пакет

Нужен Python 3.11+.

**Вариант для пользователя (без клонирования):**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install "git+ssh://git@github.com/karamush/ReaMixingBridge.git"
```

**Вариант для разработки:**

```powershell
git clone git@github.com:karamush/ReaMixingBridge.git
cd ReaMixingBridge
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

`ffmpeg` в `PATH` нужен только для декодирования MP3 и других форматов, которые не читает `soundfile`.

### 3. Указать путь к `ipc/`

Один раз сохранить путь, напечатанный действием `Show ReaMix IPC Path.lua`:

```powershell
.\.venv\Scripts\reamix.exe config set-ipc "<путь к ipc из Show ReaMix IPC Path.lua>"
.\.venv\Scripts\reamix.exe doctor
```

(если окружение активировано, можно просто `reamix config set-ipc "..."`; без консольного скрипта — `.\.venv\Scripts\python.exe -m reamix config set-ipc "..."`).

Путь хранится в пользовательском конфиге вне репозитория: `%APPDATA%\reamix\config.json` на Windows, `~/.config/reamix/config.json` на Linux, `~/Library/Application Support/reamix/config.json` на macOS. Переопределить файл конфига можно переменной `REAMIX_CONFIG`.

Приоритет источников пути:

1. `REAMIX_IPC_DIR` — точный путь к `ipc/`;
2. `REAMIX_ROOT` — папка, внутри которой лежит `ipc/`;
3. `ipc_dir` из пользовательского конфига (`reamix config set-ipc`);
4. `<repo>/ipc` при запуске из editable-клона;
5. `<текущая папка>/ipc`.

Посмотреть, что откуда взялось: `reamix config show` или `reamix doctor`.

---

## Быстрый старт

```python
from reamix import Bridge

b = Bridge()                         # путь к ipc берётся из конфига / env
print(b.ping()["project"])           # имя проекта, темп, длина, транспорт

for t in b.tracks():
    print(t["index"], t["name"], t["vol_db"], t["fx_count"])

print(b.fx_list(4))
print(b.fx_params(4, 1)[:5])

b.set_track(4, vol_db=-1.0)
b.fx_set_param(4, 1, 2, normalized=0.5)      # или value=<сырое значение>
b.fx_set_param(4, 1, 3, value=0.2)
```

Готовые примеры: [examples/quickstart.py](examples/quickstart.py) (чтение проекта и FX) и [examples/render_and_analyze.py](examples/render_and_analyze.py) (рендер + анализ).

Эквалайзер Pro-Q 4 одним вызовом (до 8 полос):

```python
from reamix import add_pro_q4

add_pro_q4(b, 14, [
    {"type": "low_cut", "freq": 32, "slope": 24},
    {"type": "bell", "freq": 190, "gain_db": -4.0, "q": 1.0},
    {"type": "bell", "freq": 750, "gain_db": 3.0, "q": 0.9},
])
```

Рендер и анализ:

```python
from reamix import analyze_file, format_metrics

res = b.render(
    directory="renders", pattern="mix_v1", format="evaw",
    bounds="project", sample_rate=44100, channels=2,
    tail_flag=0, add_to_project=0, normalize=0, dither=0, settings=0,
    timeout=900,
)
print(res["files"])

m = analyze_file(res["files"][0], report_dir="reports", make_plots=True)
print(format_metrics(m))
```

`analyze_file` считает LUFS-I, LRA, true peak (4× oversampling), sample peak, clipping, RMS/crest, DC, stereo correlation, side/mid, mono fold-down loss, спектральные полосы и корреляцию по полосам; пишет `.analysis.json` и PNG (waveform + RMS, spectrogram, spectrum).

### CLI

```powershell
reamix doctor
reamix config show
reamix config set-ipc "<путь к ipc>"
reamix ping
reamix tracks
reamix fx 12
reamix params 12 0
reamix set-param 12 0 3 0.5
reamix call tracks.set --args '{"track": 12, "vol_db": -6.0}'
reamix analyze mix.wav --report-dir reports
```

---

## Документация

- [docs/COMMANDS.md](docs/COMMANDS.md) — все команды моста и аргументы (`project`, `tracks`, `fx`, `sends`, `items`, `env`, `render`, `action`).
- [docs/WORKFLOW.md](docs/WORKFLOW.md) — повторяемый процесс сведения/мастеринга: бэкапы, диагностика, правки, рендер, проверка, типовые грабли REAPER 7.83.
- [docs/PLUGIN_MAPPINGS.md](docs/PLUGIN_MAPPINGS.md) — калибровки нормализованных параметров Pro-Q 4, Pro-R, Pro-C 2, Pro-L 2, ReaLimit, JS-плагинов.
- [karamush/REAPER-ReaScripts](https://github.com/karamush/REAPER-ReaScripts) — Lua-мост и другие ReaScripts; `Mixing/ReaMix Bridge/README.md` — краткое описание Lua-стороны.

### Важные ограничения

- Я не «слышу» звук: анализ численный + графики. Художественные решения (характер, «качает/не качает») нужно сверять с живым прослушиванием.
- Плагины отдают хосту только экспонированные параметры; скрытые ручки VST через `TrackFX_*` недоступны.
- `RENDER_STATS` / `RENDER_STATS_SUMMARY` не читаются: в REAPER 7.83 пустой запрос вызывает модальное окно и обрывает ReaScript-контекст. Статистику считаем по готовому файлу.
- **Не перезаписывай существующий файл рендера** без удаления: REAPER может показать модальный запрос overwrite, и `Bridge.render` упадёт по таймауту.
- **Кириллица в `RENDER_PATTERN`** заменяется на `?`/`_`; используй ASCII-шаблон, а файл переименовывай после рендера.
- **Тихий offline-рендер**: в REAPER 7.83 иногда master-mix рендер внезапно даёт 100% тишину. Помогает переключение всех master FX `enabled=false → true` перед рендером (или короткий рендер выбранной дорожки). Всегда проверяй `silence_ratio < 1`.
- `Bridge.render` блокирует REAPER на время рендера: ставь `timeout` больше ожидаемого времени.
- Изменения проекта идут в undo-блоках `ReaMix: ...`; мост сам ничего не сохраняет. `save_project_as` / `save_project_copy` вызываются только явно.

---

## Структура репозитория

```
ReaMixingBridge/
  pyproject.toml            пакет reamix (Python 3.11+)
  src/reamix/
    bridge.py               файловая очередь, Bridge, обёртки команд
    config.py               пользовательский конфиг (ipc_dir)
    audio.py                LUFS/LRA/true peak/спектр/стерео + графики
    plugins.py              Pro-Q 4 (add_pro_q4) и калибровки параметров
    cli.py, __main__.py     CLI: reamix / python -m reamix
  tests/                    pytest (аудио-метрики, очередь, конфиг, плагины)
  examples/                 quickstart.py, render_and_analyze.py
  docs/                     COMMANDS.md, WORKFLOW.md, PLUGIN_MAPPINGS.md
  LICENSE                   GPL v3
```

Рабочие папки (`.venv/`, `ipc/`, `work/`, `reports/`, `renders/`) в репозиторий не входят.

## Лицензия

GPL v3 — см. [LICENSE](LICENSE).
