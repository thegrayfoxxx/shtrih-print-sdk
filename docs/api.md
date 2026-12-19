# Справочник API

Все имена ниже импортируются из `shtrih_print_sdk`. `ScaleClient(config)`
принимает одну из четырёх конфигураций. Вход в `with` открывает сеанс и
возвращает клиента, выход вызывает `close()`. Методы также открывают сеанс
при первом обмене, если вы управляете его временем жизни вручную. После
`close()` создайте новый экземпляр. Клиент синхронный; операции одного
экземпляра выполняются последовательно.

В таблицах запись `метод(...) → Тип` описывает возвращаемое значение. `None`
означает отсутствие данных сверх подтверждения, если не указано иное.
Числовые пределы SDK не отменяют более узких ограничений модели или прошивки.
См. [модели и ошибки](models.md) и матрицы [протокола](protocol-coverage.md)
и [драйвера](driver-coverage.md).

## Конфигурации

Все аргументы конфигураций именованные. `admin_password="0030"` —
четыре ASCII-цифры; `special_password="0000"` — четыре ASCII-символа.
Сохраняйте ведущие нули.

| Тип | Параметры, кроме общих паролей |
|---|---|
| `UdpConfig` | `host` обязателен, `port=1111` (1–65535), `local_host="0.0.0.0"`, `local_port=0` (0–65535), `timeout=1.0` с (положительный), `synchronize=False`, `recovery_attempts=3` (не менее 1), `exchange_rate_encoding=ExchangeRateEncoding.SCALED_INTEGER`. Нулевой локальный порт выбирается системой. |
| `SerialConfig` | `port` — непустое имя порта; `baudrate=9600`, `timeout=1.0` с (не менее 1), `recovery_attempts=3` (не менее 1), `exchange_rate_encoding=ExchangeRateEncoding.SCALED_INTEGER`. Требуется дополнение `serial`. |
| `DriverConfig` | `host` обязателен, `port=1111`, `local_port=0`, `timeout=1.0` с (0.001–65.535), `bridge_timeout=10.0` с (больше `timeout`). `timeout` относится к обмену драйвера с весами, `bridge_timeout` — к вызову локального процесса. |
| `DriverSerialConfig` | `com_number` обязателен (1–255), `baudrate=9600`, `timeout_ms=0` (0–255; `0` означает 256 мс), `bridge_timeout=10.0` с (больше последовательного таймаута). |

Доступные скорости: 2400, 4800, 9600, 19200, 38400, 57600 и 115200 бод.
`ExchangeRateEncoding.SCALED_INTEGER` соответствует эмулятору;
`ExchangeRateEncoding.FLOAT32` выбирает float32 в полях курса прямых команд
`11h` и `2Bh`. Публичный `rate_units` в обоих случаях остаётся целым,
масштабированным по `decimal_places`.

## Сеанс, статус и обслуживание

| Метод | Назначение |
|---|---|
| `close() → None` | Закрыть экземпляр клиента. Повторный вызов безопасен. |
| `identify() → DeviceIdentification` | Узнать тип, модель и версию протокола. |
| `read_status() → ScaleStatus` | Прочитать снимок состояния. Частичные ответы `165` и `168` возвращаются с `result_code`, если тело ответа пригодно. |
| `read_mode() → ScaleMode` | Прочитать режим, в том числе во время асинхронной очистки. |
| `beep() → None` | Подать звуковой сигнал. |
| `read_serial_number() → int` | Прочитать заводской номер (не логический номер весов). |
| `read_exchange_parameters() → ExchangeParameters` | Прочитать скорость и таймаут устройства. Только RS‑232C. |
| `set_exchange_parameters(baud_rate, timeout) → None` | Задать скорость RS‑232C и байтовый таймаут 0–255 мс (`0` означает 256 мс). После подтверждения клиент закрывается. |
| `change_admin_password(new_password) → None` | Установить новый пароль из четырёх ASCII-цифр. После подтверждения клиент закрывается. |
| `restore_defaults() → None` | Восстановить параметры устройства по RS‑232C. После подтверждения клиент закрывается; новый сеанс нужен с настройками весов после сброса. |
| `set_decimal_places(places) → None` | Положение десятичной точки: `0` или `2`. |
| `set_time(value) → None` | Местное время весов: `datetime.time` без часового пояса и микросекунд. |
| `set_date(value) → None` | `datetime.date`; годы 2000–2099. |
| `set_date_format(number) → None` | `0` — ДД-ММ-ГГ, `1` — ГГ-ММ-ДД, `2` — ММ-ДД-ГГ. |
| `set_time_format(number) → None` | `0` — 12 часов, `1` — 24 часа. |
| `set_scale_number(number) → None` | Логический номер весов `1–99`. |
| `set_sound(enabled) → None` | Включить или выключить звук (`bool`). |
| `set_exchange_rate(rate_units) → None` | Курс `0–999999` в единицах с масштабом `decimal_places`; при двух знаках `1234` означает `12,34`. |
| `read_setting(setting) → int`; `write_setting(setting, value) → None` | Чтение и запись одного параметра `ScaleSetting`; коды приведены ниже. |

## Параметры `ScaleSetting`

Для двоичных настроек `0` — выключено, `1` — включено, если в таблице не указано иначе.

| Параметр | Значения |
|---|---|
| `PLU_ACCESS` | `0` — поиск по номеру ПЛУ, `1` — по коду товара. |
| `ROTATE_PRINT` | Разворот печати. |
| `PRINT_OFFSET` | `1–7` — смещение от −7 до −1, `0` или `8` — без смещения, `9–15` — от +1 до +7. Шаг 0,125 мм; положительное смещение требует прямого протокола и совместимой прошивки. |
| `PRINT_CONTRAST` | `1–15` от минимального до максимального; `0` и `8` — нормальный. |
| `PRINT_ON_ADD` | Печать по П+ (`78h`/`79h`) для обычной модели, Ф, М, ПВ. |
| `LEGACY_PRINT_ON_SELECTION` | Те же `78h`/`79h` означают печать по выбору ПЛУ на модели С. |
| `CHANGE_PLU_PRICE` | Разрешение изменения цены ПЛУ. |
| `SAVE_PLU_PRICE` | Разрешение записи цены ПЛУ. |
| `RESET_PLU_AFTER_PRINT` | Сбрасывать выбор ПЛУ после печати. |
| `RECORD_PLU_SALES` | Вести учёт по ПЛУ. |
| `FORBID_FREE_PRICE` | `0` — свободная цена разрешена, `1` — запрещена. |
| `PRINT_ON_PLU_SELECTION` | Печать по выбору ПЛУ (`8Ah`/`8Bh`). |
| `GROUP_CODE_AS_MANUFACTURE_DATE` | `0` — групповой код, `1` — дата изготовления. |
| `RESET_PLU_TIMEOUT` | Коды `0–7`: выключено, 5 с, 15 с, 30 с, 45 с, 1 мин, 2 мин, 3 мин. |

## ПЛУ, сообщения и групповая загрузка

| Метод | Назначение |
|---|---|
| `read_plu(number) → BasicPlu`; `write_plu(plu) → None` | Чтение и запись базового ПЛУ. Обычная запись может сбросить расширенные поля. |
| `read_extended_plu(number) → ExtendedPlu`; `write_extended_plu(plu) → None` | Чтение и запись расширенного ПЛУ. |
| `find_plu_by_item_code(item_code) → int` | Найти номер ПЛУ по коду товара `1–999999`. |
| `find_empty_plu() → int` | Найти свободный номер; не резервирует его. |
| `delete_plu(number) → None` | Очистить запись с указанным номером. |
| `clear_goods_db() → None` | Запустить очистку всех товаров и сообщений; за завершением следить через `read_mode()`. |
| `set_fast_load(enabled) → None` | Включить или выключить быструю загрузку; взвешивание приостанавливается. |
| `read_plu_capacity() → int`; `read_message_capacity() → int` | Вместимость текущей раскладки по товарам и сообщениям. |
| `read_message_line_count() → int` | Число строк на сообщение. |
| `read_name_line_count() → int`; `write_name_line_count(count) → None` | Число строк названия товара (`0–2`). |
| `write_db_structure(structure) → None` | Выбрать раскладку `0–5`; требуется пустая база. Очистка данных и итогов не запускается этим методом. |
| `upload_catalog(records, *, verify=True) → CatalogUploadResult` | Записать `Iterable[BasicPlu \| ExtendedPlu]`. Прямой транспорт использует блоки до шести расширенных ПЛУ, драйвер — запись по одному. При `verify=False` принятые записи получают статус `ACKNOWLEDGED` без контрольного чтения. |
| `upload_catalog_blocks(records, *, verify=True) → CatalogUploadResult` | Тот же контракт результатов для `Iterable[ExtendedPlu]` с использованием штатных блоков и в драйвере. |
| `read_message_line(message_number, line_number) → MessageLine`; `write_message_line(line) → None` | Читать и писать отдельную строку. Нумерация с 1, фактические границы задаёт раскладка. |
| `upload_messages(lines, *, verify=True) → MessageUploadResult` | Записать `Iterable[MessageLine]` блоками до восьми строк. При `verify=False` принятые строки получают статус `ACKNOWLEDGED` без контрольного чтения. |
| `enable_broadcast() → None`; `finish_broadcast() → BroadcastCounts` | Включить и завершить приём широковещательных команд на одних весах. Только Ethernet. Для загрузки вместе с проверкой готовности и очисткой режима используйте функцию ниже. |

`upload_catalog_broadcast(network, targets, records, *, local_host="0.0.0.0",
packet_interval=0.01, settle_delay=0.1) → BroadcastUploadResult` — функция
уровня модуля для прямого IPv4 UDP. `network` — CIDR-строка или `IPv4Network`,
`targets` — `Iterable[UdpConfig]` с одним удалённым портом и без
синхронизации, `records` — `Iterable[BasicPlu | ExtendedPlu]`. Интервалы в
секундах, неотрицательные. Функция проверяет готовность, завершает приём на
целях и проверяет счётчики и записи после отправки. См. [пример](guide.md).

## Взвешивание и итоги

| Метод | Назначение |
|---|---|
| `read_weight() → int` | Фиксированная масса нетто, г. Если её нет, возможен `DeviceError` с кодом `152`. |
| `read_weighing() → WeighingData`; `read_weighing_state() → WeighingState` | Масса/количество, цена и стоимость; отдельно тара и флаги стабильности. |
| `zero() → None`; `tare_current() → None`; `set_tare(grams) → None` | Установить ноль, взять тару взвешиванием или задать её в граммах (`0–32767`, дополнительные пределы устанавливают весы). |
| `set_price(price_minor) → None`; `set_quantity(quantity) → None` | Текущая цена (`0–999999` минимальных единиц) и количество штучного товара (`0–99`). Не записывают ПЛУ. |
| `set_goods_type(goods_type) → None` | `GoodsType.WEIGHT` или `GoodsType.PIECE`. |
| `set_currency_equivalent(enabled) → None` | Переключить расчёт валютного эквивалента (`bool`). |
| `select_plu(number) → None` | Выбрать ПЛУ или сбросить выбор (`0`). |
| `set_prepack(enabled) → None` | Режим фасовки (`bool`). |
| `read_summator() → Summator`; `add_to_summator() → None` | Прочитать сумматор и добавить текущую операцию. Добавление не записывает продажу. |
| `undo_summator() → None`; `clear_summator() → None` | Отменить последнее добавление или очистить сумматор. |
| `read_plu_sales_totals(number) → PluSalesTotals`; `read_sales_totals() → SalesTotals` | Итоги по товару или общие итоги. |
| `clear_sales_totals() → None` | Запустить обнуление итогов; проверять `read_mode().sales_clearing` и `sales_clear_failed`. |

Ноль, операции с тарой, выбор ПЛУ, обычная печать и эмуляция клавиши используют
специальный пароль. Остальные команды, требующие пароля, используют административный.

## Печать, геометрия и штрихкоды

| Метод | Назначение |
|---|---|
| `read_printer_status() → PrinterStatus`; `feed_label() → None` | Прочитать флаги принтера или промотать носитель. |
| `print_label() → PrintedLabel`; `print_total_label() → PrintResult`; `print_test_label() → PrintResult` | Обычная, итоговая и тестовая этикетка. Итоговая требует непустого сумматора и может его очистить. |
| `print_sales_report(number=0) → PrintResult` | Отчёт по ПЛУ, `0` — общий. |
| `set_print_mode(mode) → None`; `set_autoprint_threshold(grams) → None` | Режим `0` выключен, `1` разрешена печать, `2` автопечать; порог в граммах. Оба значения читаются через `read_status()`. |
| `read_print_stock() → int`; `set_print_stock(mode) → None` | `0` — этикетки, `1` — непрерывная лента. |
| `read_label_sensor_mode() → int`; `set_label_sensor_mode(mode) → None` | `0` — без проверки, `1` — проверять, `2` — выборочная проверка. |
| `read_printable_fields() → PrintableField`; `set_printable_fields(fields) → None` | Прочитать или заменить маску печатаемых полей. |
| `read_label_format() → int`; `set_label_format(number) → None` | Активный формат `0–14`. |
| `read_label_layout(number) → LabelLayout`; `write_label_layout(layout) → None` | Базовая геометрия: чтение `0–14`, запись `10–14`. |
| `read_extra_label_layout(number) → ExtraLabelLayout`; `write_extra_label_layout(layout) → None` | Дополнительные координаты и флаг проверочной линии штрихкода, те же диапазоны. |
| `read_label_fonts(number) → LabelFonts`; `write_label_fonts(fonts) → None` | Шрифты всех текстовых элементов формата; чтение `0–14`, запись `10–14`. |
| `read_available_label_fonts() → frozenset[int]`; `read_label_field_lengths() → dict[LabelElement \| ExtraLabelElement, int]` | Доступные номера шрифтов и длины фиксированных полей в символах. |
| `read_label_text(number) → str`; `write_label_text(number, text) → None` | Общие текстовые слоты `1–5`, до 30 байт CP1251. |
| `read_label_image_size(number) → LabelImageSize`; `read_label_image_position(number) → LabelPosition`; `write_label_image_position(number, position) → None` | Размер и собственные координаты изображения `1–4`; `(0, 0)` отменяет переопределение позиции. |
| `upload_label_image(number, size, pixels) → None` | Записать монохромное изображение `1–4`. Порядок битов MSB first, `1` — чёрный, 8 пикселей/мм, до 400 байт. Возврат подтверждает блоки; протокол не читает пиксели обратно. |
| `read_barcode_format() → int`; `set_barcode_format(number) → None` | Структура штрихкода `0–14`. |
| `read_barcode_prefix_type() → int`; `set_barcode_prefix_type(number) → None` | Код типа префикса `0–3`. |
| `read_barcode_prefixes() → BarcodePrefixes`; `set_barcode_prefix(kind, value) → None` | Весовой, штучный или итоговый префикс (`BarcodePrefixKind`, значение `0–99`). |
| `read_gs1_prefix() → int`; `set_gs1_prefix(value) → None` | Префикс GS1 `0–999`. |
| `read_gs1_company() → int`; `set_gs1_company(value) → None` | Номер предприятия GS1 `0–9999999`. |
| `read_ean5_mode() → int`; `set_ean5_mode(value) → None` | `0` — выключено, `1` — дата годности, `2` — масса. |

## Тексты, дисплей и клавиатура

| Метод | Назначение |
|---|---|
| `read_shop_name_line(number) → str`; `write_shop_name_line(number, text) → None` | Строка названия магазина `1–2`, до 28 байт CP1251. |
| `read_label_header() → str`; `write_label_header(text) → None` | Заголовок обычной этикетки, до 28 байт. Поддержка чтения `90h` зависит от прошивки. |
| `read_total_label_header() → str`; `write_total_label_header(text) → None` | Заголовок итоговой этикетки, до 28 байт. |
| `read_advertisement() → str`; `write_advertisement(text) → None` | Рекламный текст, до 22 байт. |
| `show_urgent_message(text) → None` | Показать срочный текст до 22 байт; команды чтения нет. |
| `emulate_key(key) → None`; `set_keyboard_lock(locked) → None` | Послать код клавиши (`0–255`, назначение зависит от модели) или изменить блокировку (`bool`). |
| `read_hotkey(number) → HotkeyValue`; `write_hotkey(number, function, value=0) → None` | Горячая клавиша `1–255` с фактическим пределом модели. `function` — `HotkeyFunction` или код `0–255`; `value` — беззнаковый 32-битный параметр. |
| `read_function_keys() → FunctionKey`; `write_function_keys(flags) → None` | Маска функциональных клавиш (`FunctionKey` или целое `0–255`). Биты модели С отличаются. |
| `upload_display_currency_symbol(number, data) → None`; `upload_print_currency_symbol(number, data) → None` | Слот `1` или `2`; ровно 7 байт для дисплея или 48 байт для печати. |

Длина текстов измеряется в CP1251-байтах. Ввод с NUL, превышение лимита
или символы вне кодировки могут быть отклонены до записи. Для COM-передачи
графики SDK проверяет, что байты можно передать без потерь через системную
ANSI-кодировку Windows.
