# Типы данных, результаты и ошибки

Модели импортируются из `shtrih_print_sdk`. Объекты данных неизменяемые.
Для своих записей используйте именованные аргументы; копию модели с
изменениями можно сделать через `dataclasses.replace`.

## Единицы и кодировки

- Масса и тара — целые граммы, максимальная нагрузка `maximum_kg` — кг.
  `amount` означает граммы для `GoodsType.WEIGHT` (`0`) и штуки для
  `GoodsType.PIECE` (`1`). Сумматор и итоги по ПЛУ не несут тип товара.
- Цена и стоимость — целые минимальные денежные единицы. При
  `decimal_places=2` значение `12990` означает `129,90`; при `0` —
  `12990`. Для интеграции передавайте целые значения без вычислений в `float`.
- Координаты и размеры этикеток и изображений — целые миллиметры.
- В Python текст — `str`, на проводе прямого протокола — CP1251.
  Из результатов чтения убирается правое заполнение пробелами и NUL.
  В Windows отдельные методы драйвера могут дополнительно ограничивать
  кодировку и длину; сверяйте результаты записи.

## Идентификация, устройство, вес

| Тип | Поля и свойства |
|---|---|
| `DeviceIdentification` | `device_type`, `device_subtype`, `model`, `language` — коды устройства; `protocol_major`, `protocol_minor` — версия протокола. `raw_name` — байты имени в прямом режиме; `unicode_name` — имя от драйвера, если доступно; `name` — готовое отображаемое имя. |
| `ExchangeParameters` | `baud_rate` — бод; `timeout` — код таймаута от `0` до `255` в мс, `0` означает 256 мс. |
| `ScaleMode` | `mode_flags`, `submode_flags` — исходные битовые поля. `sales_clearing` и `sales_clear_failed` — признаки хода и ошибки очистки итогов продаж. |
| `ScaleStatus` | `result_code`, `firmware_version`, `hardware_variant`, `firmware_date`, `plu_capacity`, `message_capacity`, `lines_per_message`, `maximum_kg`, `division_flags`, `scale_number`, `label_number`, `mode_flags`, `submode_flags`, `keyboard_flags`, `current_date`, `current_time`, `date_format`, `time_format`, `decimal_places`, `prepack_enabled`, `sound_enabled`, `print_mode`, `autoprint_threshold_grams`, `printer_flags`, `weighing_flags`, `amount`, `tare_grams`, `price_minor`, `cost_minor`, `selected_plu`, `goods_type`, `currency_enabled`, `exchange_rate_units`, `currency_equivalent_minor`, `accumulated_cost_minor`, `accumulated_amount`, `purchase_count`, `ethernet_collisions`, `ethernet_late_collisions`, `display_type`. |
| `WeighingState` | `amount`, `goods_type`, `tare_grams`, `flags`; свойства `weight_grams`, `quantity`, `weight_fixed`, `weight_stable`. |
| `WeighingData` | `amount`, `goods_type`, `price_minor`, `cost_minor`, `result_code`; свойства `weight_grams`, `quantity`. При кодах `152` и `153` стоимость не определена (`None`), если пришёл пригодный ответ с остальными данными. |
| `Summator` | `total_minor`, `amount`, `operations` — число операций. |
| `PluSalesTotals` | `plu_number`, `total_minor`, `amount`, `sales_count`. |
| `SalesTotals` | `unlisted_weight_minor`, `unlisted_piece_minor` — итоги по весовым и штучным товарам без ПЛУ, `catalog_minor` — итог по каталогу. |

У `ScaleStatus` даты имеют вид `(день, месяц, двузначный год)`, время —
`(час, минута, секунда)`. При коде `165` текущие дата и время равны `None`,
при `168` отсутствуют три поля вместимости. `selected_plu=0` означает
отсутствие выбора; `display_type=0` через COM означает «неизвестен».
Свойства `weight_grams` и `quantity` возвращают `None`, если тип товара
не соответствует свойству. `weight_fixed` и `weight_stable` — разные
биты состояния. Данные `read_status()` являются снимком; перед записью
проверяйте актуальные параметры.

## Каталог

Обязательные поля `BasicPlu` и `ExtendedPlu`:
`number` (1–65535, но не больше вместимости устройства),
`item_code` (1–999999), `name` (до 28 байт CP1251),
`price_minor` (0–999999).

| Поле | По умолчанию | Назначение |
|---|---|---|
| `second_name` | `""` | Вторая строка названия, до 28 байт CP1251. |
| `shelf_life_days` | `0` | Срок хранения, 0–9999 дней. |
| `tare_grams` | `0` | Тара записи, 0–65535 на уровне кодека; предел конкретных весов может быть меньше. |
| `group_code_or_date` | `0` | Код группы или упакованная дата изготовления, в зависимости от настройки весов. |
| `message_number` | `0` | Номер сообщения, `0` — не привязано. |
| `rostest` | `""` | Код Ростеста, до 4 ASCII-байт. |
| `BasicPlu.image_number` | `0` | Номер изображения `0–2`, `0` — нет изображения. |
| `ExtendedPlu.label_format` | `0` | Код приоритета формата, `0–15` на уровне кодека. |
| `ExtendedPlu.barcode_format` | `0` | Код структуры штрихкода `0–14`. |
| `ExtendedPlu.image_mask` | `0` | Биты 0–3 соответствуют изображениям 1–4. |
| `ExtendedPlu.prefix_type` | `0` | Код типа префикса записи, `0–4` на уровне кодека. |
| `ExtendedPlu.piece_goods` | `False` | Штучный или весовой товар. |
| `ExtendedPlu.expiry_date` | `None` | Дата окончания срока годности (`PluDate`) или отсутствие даты. |

`PluDate(day, month, year)` принимает именованные аргументы; `year` —
двузначный. `packed` — число для поля даты изготовления,
`PluDate.from_packed(value)` декодирует его и возвращает `None` для нуля.
В проверенной DLL `01.01.01` зарезервировано как отсутствие даты. Прямой
протокол и драйвер могут по-разному трактовать некоторые приоритеты формата.

`MessageLine(message_number=…, line_number=…, text=…)` адресует одну
строку, обе координаты с 1: пределы на уровне кодека `65535` и `255`,
но реальная вместимость определяется раскладкой. Лимит текста — 50
байт CP1251. Строка `""` очищает содержимое.

## Результаты записи и рассылки

`CatalogUploadResult.entries` — кортеж `CatalogEntryResult(plu_number,
status, error)`. `MessageUploadResult.entries` — кортеж
`MessageLineResult(message_number, line_number, status, error)`.
Порядок совпадает с входом. `all_verified` означает, что каждая запись
подтверждена проверочным чтением. У записей `error` — объект `ScaleError`
или `None`.

| `CatalogEntryStatus` | Что известно |
|---|---|
| `VERIFIED` (`verified`) | Данные прочитаны обратно и совпали. |
| `ACKNOWLEDGED` (`acknowledged`) | Весы подтвердили запись. Контрольное чтение отключено (`verify=False`) либо не удалось; во втором случае `error` содержит причину. |
| `VERIFICATION_FAILED` (`verification_failed`) | Результат проверки отрицательный: ответ не совпал либо весы отвергли проверочное чтение. |
| `REJECTED` (`rejected`) | Весы отвергли запись. |
| `UNKNOWN` (`unknown`) | Не удалось установить, выполнена ли запись. |
| `SKIPPED` (`skipped`) | Запись входила в отправленный блок после адреса ошибки, устройство до неё не дошло. |
| `NOT_SENT` (`not_sent`) | Команда с записью не была отправлена. |

`BroadcastCounts(received, succeeded)` считает **команды**, а не ПЛУ.
В `BroadcastTargetResult` поля `host`, `catalog`, `counts`, `enable_error`,
`finish_error` описывают одну цель; `counts` может быть `None`.
В `BroadcastUploadResult` поля `planned_datagrams`, `sent_datagrams`,
`targets`, `send_error` описывают всю рассылку. `all_verified` требует
отсутствия ошибок, отправки всех пакетов и совпадения независимых
счётчиков и записей по каждой цели.

## Печать и элементы этикетки

| Тип | Поля и свойства |
|---|---|
| `PrinterStatus` | `flags`; свойства `paper_present`, `label_present`, `positioned`, `head_open`. |
| `PrintResult` | `result_code`: `0` — успех, `9` — этикетка считается напечатанной с предупреждением. `partial` верно для кода `9`. |
| `PrintedLabel` | Дополняет `PrintResult` полями `cost_minor`, `amount`, `goods_type`. Могут быть `None`, если пригодных данных о печати нет. |
| `BarcodePrefixes` | `weight`, `piece`, `total`; соответственно `BarcodePrefixKind.WEIGHT`, `PIECE`, `TOTAL`. |
| `PrintableField` | Маска: `DATE`, `TIME`, `LABEL_NUMBER`, `SCALE_NUMBER`, `TARE`, `SHELF_LIFE`, `PRICE_AND_COST`, `CURRENCY_SYMBOLS` (биты 0–7). Объединяйте через `\|`; `PrintableField(0)` — пустая маска. |
| `LabelPosition` | `x_mm`, `y_mm` (байтовые значения `0–255`; прошивка определяет допустимое положение и специальные значения). |
| `LabelLayout` | `format_number`, `length_mm`, `positions` (`LabelElement → LabelPosition`), `barcode_height_mm`. |
| `ExtraLabelLayout` | `format_number`, `positions` (`ExtraLabelElement → LabelPosition`), `barcode_test_line`. |
| `LabelFonts` | `format_number`, `fonts` (элемент базовой или дополнительной геометрии → номер шрифта `0–6`). |
| `LabelImageSize` | `width_mm`, `height_mm`. Для загрузки ширина `1–54`, высота `1–120`, `width_mm × height_mm × 8` байт, не больше 400. |

Ключи геометрии:

| Тип | Элементы |
|---|---|
| `LabelElement`: текст и числа | `GOODS_NAME`, `SHOP_NAME`, `DATE`, `TIME`, `SHELF_LIFE`, `WEIGHT`, `TARE`, `PRICE`, `LABEL_NUMBER`, `SCALE_NUMBER`, `GROUP_CODE`, `MESSAGE`, `COST`, `PLU_NUMBER`, `ITEM_CODE`, `SUMMATOR_COUNT`. |
| `LabelElement`: подписи | `PACKED_TITLE`, `SHELF_LIFE_TITLE`, `WEIGHT_TITLE`, `PRICE_TITLE`, `COST_TITLE`. |
| `LabelElement`: графика | `BARCODE`, `IMAGE_1`, `IMAGE_2`, `FRAME_START`, `FRAME_END`. |
| `ExtraLabelElement`: дополнительные поля | `IMAGE_3`, `IMAGE_4`, `SHELF_LIFE_DAYS`, `MANUFACTURE_DATE`, `GROSS_WEIGHT`, `CALCULATED_NET_WEIGHT`, `CURRENCY_EQUIVALENT`, `SHELF_LIFE_DAYS_TITLE`, `MANUFACTURE_DATE_TITLE`, `GROSS_WEIGHT_TITLE`, `TEXT_1`, `TEXT_2`, `TEXT_3`, `TEXT_4`, `TEXT_5`. |

При записи позиции или шрифты должны включать **все** ключи соответствующего
результата чтения. Проще прочитать шаблон и изменить нужные элементы в копии.
Шрифты не применяются к штрихкоду, изображениям или рамке.

## Клавиатура

`HotkeyValue` содержит `number`, числовой `function`, `value`.
`price_minor` определено для `HotkeyFunction.SET_PRICE` (код `0`),
`plu_number` — для `HotkeyFunction.SELECT_PLU` (код `1`); иначе
эти свойства возвращают `None`. Поддержка кодов зависит от модели и DLL.

| Коды `HotkeyFunction` | Имена в порядке кодов |
|---|---|
| 0–6 | `SET_PRICE`, `SELECT_PLU`, `SET_PREPACK`, `SET_PRINT_MODE`, `SET_PRINT_OFFSET`, `SET_PRINT_CONTRAST`, `SET_CONTINUOUS_RIBBON` |
| 7–13 | `SET_LABEL_FORMAT`, `SET_PRINT_ON_ADD`, `SET_PRINT_TYPE`, `SET_LABEL_SENSOR`, `SET_RESET_AFTER_PRINT`, `NONE`, `SELECT_BY_ITEM_CODE` |
| 14–19 | `SET_CURRENCY_EQUIVALENT`, `ENTER_TIME`, `ENTER_DATE`, `ENTER_AUTOPRINT_THRESHOLD`, `ENTER_CURRENCY_COURSE`, `ENTER_CUSTOM_BARCODE` |
| 20–26 | `ENTER_MANUFACTURE_DATE`, `ENTER_PLU_NUMBER`, `ENTER_ITEM_CODE`, `SET_PRINT_ON_SELECT`, `ENTER_FIXED_WEIGHT`, `ENTER_EXPIRY_DATE`, `ENTER_SALE_DATE` |
| 255 | `UNPROGRAMMED` |

`FunctionKey` сохраняет битовую маску функциональных клавиш. На обычной
модели биты 0–4 — `DATE_TIME`, `CURRENCY_EQUIVALENT`, `AUTO_PACKAGING`,
`RECORD`, `SUMMATOR`. На модели С биты 0–1 соответствуют `TARE` и `ZERO`,
причём установленный бит `ZERO` отключает ноль. Не переносите маску между
моделями без проверки.

## Ошибки

| Тип | Значение и действия |
|---|---|
| `ScaleError` | Базовый тип ошибок SDK. Некорректные аргументы отдельно могут вызывать `ValueError` или `TypeError`. |
| `DeviceError` | Весы ответили кодом отказа. Поля `operation`, `code`, `description`, `data` сохраняют доступную диагностику. |
| `DriverError` | Не удалось вызвать или интерпретировать ответ драйвера. `code` может быть отрицательным кодом DLL либо `None`. |
| `TransportError` | Сбой открытия, отправки или приёма в транспорте. |
| `ResponseTimeoutError` | Ответ не пришёл вовремя; наследует `TransportError`. |
| `SessionBusyError` | Обнаружен незавершённый обмен или сохранённый ответ другого клиента; наследует `TransportError`. |
| `ProtocolError` | Кадр или данные нельзя однозначно интерпретировать. |
| `CommandRejectedError` | Весы отклонили кадр сигналом NAK; наследует `ProtocolError`. |
| `UnsupportedOperationError` | Операция не реализуема на выбранном транспорте или с выбранным драйвером. |
| `OutcomeUnknownError` | Изменяющая команда могла выполниться, но ответ не удалось подтвердить. Поля `operation` и `reason` содержат контекст. |

При `OutcomeUnknownError` создайте новый сеанс. Для обычного UDP
используйте новый локальный порт, чтобы задержавшийся ответ не попал в
новый запрос. Проверьте запись чтением либо проверьте состояние устройства.
Для печати, обнуления и других команд без однозначного результата чтения
решение о повторе принимает приложение или оператор. Код `9` у печати —
предупреждение о выполненной операции, а не повод для повтора.
