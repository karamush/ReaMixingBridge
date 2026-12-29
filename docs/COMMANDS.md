# Справочник команд Karamush Mix Bridge

Формат запроса: `{"id": "...", "cmd": "<команда>", "args": {...}}`.
Ответ: `{"id": "...", "ok": true, "result": ...}` или `{"ok": false, "error": "..."}`.

**Селекторы дорожки (`track`):** число `1..N` (с 1), GUID (`"{...}"` или без скобок), `"master"`.
**Индексы FX (`fx`), параметров (`param`), айтемов (`item`), sends (`index`), конвертов (`env`) — с 0.**
`fx` и `param` также принимают точное имя строкой.

## Проект и транспорт

| Команда | Аргументы | Результат |
|---|---|---|
| `ping` | — | `pong`, версии, краткий `project` |
| `project.info` | — | имя, путь, длина, SR, темп, размер такта, число дорожек/маркеров/регионов, `dirty`, `transport` |
| `project.markers` | — | `{markers: [...], regions: [...]}`; у регионов `position`, `end`, `length` |
| `project.save_as` | `path` | сохраняет активный проект под новым именем (становится текущим файлом) |
| `project.save_copy` | `path` | сохраняет копию, не меняя имя/`dirty` активного проекта |
| `transport.get` | — | `state` (`stopped`/`playing`/`paused`/`recording`), `play_state`, `cursor`, `play_position`, `repeat`, `playrate`, `time_sel_start/end`, `loop_start/end` |
| `transport.set` | `position`, `seek_play` (bool), `repeat` (bool), `time_sel: [s,e]`, `loop: [s,e]`, `action`: `play`/`stop`/`pause`/`record`/`toggle_play`/`go_start`/`go_end` | новое состояние, как `transport.get` |

## Дорожки и мастер

| Команда | Аргументы | Результат |
|---|---|---|
| `tracks.list` | — | массив дорожек (без мастера) |
| `track.get` | `track` | объект дорожки (для `master`: `index=0, is_master=true`) |
| `tracks.set` | `track` + поля ниже | обновлённый объект + `changed` |
| `tracks.add` | `name`, `position` (1-based позиция вставки; по умолчанию в конец) + поля `tracks.set` | новая дорожка |

Поля `tracks.set`:
- `name` (str), `vol_lin` **или** `vol_db`, `pan` (-1..1), `mute` (bool), `solo` (bool или 0..3), `selected` (bool), `recarm` (bool), `recmon` (int), `color_rgb: [r,g,b]` (0..255), `folder_depth` (int; не для master), `nchan` (2..128; не для master).
- В объекте дорожки: `index`, `guid`, `name`, `vol_lin`, `vol_db`, `pan`, `mute`, `solo`, `selected`, `folder_depth`, `folder_compact`, `nchan`, `recarm`, `recmon`, `recinput`, `automode`, `color`, `color_rgb`, `fx_count`, `item_count`, `send_count`.

## Плагины (FX)

| Команда | Аргументы | Результат |
|---|---|---|
| `fx.list` | `track` | `[{index, name, enabled, bypassed, offline, is_instrument, param_count, preset, preset_index, preset_count}]` |
| `fx.params` | `track`, `fx` | `[{index, name, value, normalized, min, max, mid, formatted, step, small_step, large_step, is_toggle}]` |
| `fx.param.set` | `track`, `fx`, `param`, ровно одно из `value` (raw) / `normalized` (0..1) | обновлённый параметр |
| `fx.set_params` | `track`, `fx`, `params: [{param, value|normalized}, ...]` | массив обновлённых параметров |
| `fx.add` | `track`, `name`, `position` (0-based позиция вставки; иначе в конец), `once` (bool: добавить только если такого ещё нет), `preset_index` или `preset` (опционально) | объект нового FX |
| `fx.remove` | `track`, `fx` | `{removed, fx_count}` |
| `fx.set_enabled` | `track`, `fx`, `enabled` (bool) **или** `bypassed` (bool) | объект FX |
| `fx.set_offline` | `track`, `fx`, `offline` (bool) | объект FX |
| `fx.set_preset` | `track`, `fx`, `index` (int) **или** `name` (str) | объект FX; поддержка пресетов зависит от плагина |
| `fx.move` | `track`, `fx`, `dest_track` (опц.), `dest_index` (0-based позиция в целевой цепочке; по умолчанию в конец) | `{track, fx, dest_track, fx_info}` |

`name` для `fx.add` — как в FX browser / `fx.list`: например `"ReaEQ (Cockos)"`, `"ReaComp (Cockos)"`, `"VST3: FabFilter Pro-Q 2 (FabFilter)"`, `"JS: ..."`. Можно указывать префикс типа (`VST3:`, `VST:`, `JS:`).

## Sends

| Команда | Аргументы | Результат |
|---|---|---|
| `sends.list` | `track` | массив sends: `{index, dest_index, dest_guid, dest_name, vol_lin, vol_db, pan, mute, phase, mono, mode, src_chan, dst_chan, midi_flags}` |
| `sends.add` | `track` (источник), `dest` (приёмник), опц. поля как в `sends.set` | новый send |
| `sends.set` | `track`, `index`, поля: `vol_lin`/`vol_db`, `pan`, `mute`, `phase`, `mono`, `mode` (`post`/`pre_fx`/`post_fx`/`pre_receive` или число REAPER), `src_chan`, `dst_chan`, `midi_flags` | обновлённый send |
| `sends.remove` | `track`, `index` | `{removed, sends_left}` |

`src_chan`/`dst_chan` кодируют каналы как в REAPER (`I_SRCCHAN`: младшие 10 бит — смещение канала, старшие — число каналов, `-1` — без аудио; `I_DSTCHAN`: младшие 10 бит — индекс приёмника, `+1024` — в моно). Для sidechain-посыла на каналы 3/4 приёмника: `src_chan = 0` (стерео с 1/2), `dst_chan = 2` (начать с канала 3; при необходимости `+1024` для моно).

## Айтемы и тейки

| Команда | Аргументы | Результат |
|---|---|---|
| `items.list` | `track` | `[{index, position, length, vol_lin, vol_db, fadein, fadeout, mute, selected, take_count, take_name, source, is_midi, take_vol_lin, take_vol_db, take_pan, take_pitch, take_playrate, take_start_offset}]` |
| `items.add` | `track`, `file`, `position` (по умолчанию 0), `length` (опц.), `name` (опц.) | новый айтем |
| `items.set` | `track`, `item`, поля: `vol_lin`/`vol_db`, `mute`, `fadein`, `fadeout`, `take_vol_lin`/`take_vol_db` | обновлённый айтем |

## Автоматизация (конверты)

Селектор конверта: `fx` + `param` (+ `create: true`, чтобы создать FX-конверт) **или** `env` — 0-based индекс/имя/`<VOLENV2` для трековых конвертов. Значения точек — **raw** в тех же единицах, что `value` в `fx.params` (для track volume — линейная громкость с учётом `scaling_mode`).

| Команда | Аргументы | Результат |
|---|---|---|
| `env.list` | `track` | `[{index, name, scaling_mode, point_count}]` |
| `env.get` | `track`, селектор, `from`/`to` (опц. фильтр времени) | `{index, name, scaling_mode, point_count, points: [{time, value, shape, tension, selected}]}` |
| `env.create_fx` | `track`, `fx`, `param` | `{created, name, point_count}` |
| `env.add_points` | `track`, селектор, `points: [{time, value, shape?, tension?}, ...]`, `clear` (bool, опц.) | конверт с точками |
| `env.clear` | `track`, селектор | пустой конверт |
| `env.set_active` | `track`, селектор, `active` (bool) | `{active}` |

Формы (`shape`): 0 linear, 1 square, 2 slow start/end, 3 fast start, 4 fast end, 5 bezier (натяжение `tension`).

## Рендер и действия

| Команда | Аргументы | Результат |
|---|---|---|
| `render.get_settings` | — | текущие настройки рендера проекта (без `RENDER_STATS`!) |
| `render.configure` | любые из: `settings` (битмаска `RENDER_SETTINGS`), `bounds` (`custom`/`project`/`time_selection`/`regions`/`selected_items`/`selected_regions`/`markers`/`selected_markers` или число), `start`, `finish`, `sample_rate`, `channels`, `tail_ms`, `tail_flag`, `add_to_project` (битмаска), `normalize`, `dither`, `directory` (`RENDER_FILE`), `pattern` (`RENDER_PATTERN`), `format` (`RENDER_FORMAT`; напр. `"evaw"` = WAV) | новые настройки + `targets` |
| `render.start` | — | запускает действие `42230` (render с авто-закрытием диалога), возвращает `targets` |
| `action.run` | `id` (число или именованный id, напр. `_SWS_...`), `flag` (опц.) | `{executed}` |

`RENDER_SETTINGS`: `0` — master mix; `&1` stems+master, `&2` stems only, `&4` multichannel, `&8` render matrix, `&16` mono media to mono files, `&32` selected items, `&64` selected items via master, `&128` selected tracks via master, ...  
`RENDER_TAILFLAG` (какие границы получают хвост): `1` custom, `2` entire project, `4` time selection, `8` markers/regions, `16` selected items, `32` selected markers/regions. `0` — без хвоста.  
`format="evaw"` в тесте дал WAV 24-bit PCM (sample rate/channels — из `sample_rate`/`channels`, `RENDER_SRATE=0` — проектный SR). `targets` — точные пути будущих файлов через `;`.

Полезные действия: `40859` — New project tab (удобно для тестов/черновиков), `40860` — Close current project tab, `42230` — рендер с авто-закрытием.

## Служебные

| Команда | Аргументы | Результат |
|---|---|---|
| `shutdown` | — | останавливает Lua-цикл моста (ответ успевает записаться); повторный запуск — действие `Karamush Mix Bridge.lua` в REAPER |

## Ошибки

- `ok=false` → Python бросает `BridgeCommandError` с текстом и traceback Lua.
- Нет ответа за `timeout` → `BridgeTimeout`; в сообщении указан возраст heartbeat и подсказка. Команда могла остаться в очереди и выполниться позже — не отправляйте её повторно вслепую для изменяющих операций.
- Модификация проекта выполняется в undo-блоке `ReaMix: <описание>`; при ошибке внутри команды блок всё равно закрывается, частичные изменения можно откатить.
