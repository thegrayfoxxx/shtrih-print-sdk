# Матрица официального драйвера ШТРИХ-ПРИНТ

Источник: «ДрайверШтрихПринт 1_11», таблица методов и их свойств (с. 59–73),
описания методов (с. 74–134), таблица свойств (с. 135–144), приложения с
совместимостью режимов и историей версий. Стенд: Windows, `AddIn.DrvLP`,
`DrvLP.dll` с `FileVersion` **1.1.8.550**, 32-битный Windows PowerShell.
См. [архитектуру и контрольную сумму источника](architecture.md).

В сводных таблицах руководства **158 методов и 284 свойства**. На стенде
COM-объект опубликовал 174 метода и 299 свойств; совпали имена 157 методов и
282 свойств. Дополнительные имена перечислены в конце документа.

- «DLL» означает обнаружение имени через `Get-Member` у созданного COM-объекта.
  Имена сопоставлены без учёта регистра. Обнаружение имени само по себе
  не подтверждает вызов. Например, документирован `GetAvailableFonts`, а
  объект публикует `GetAvaibleFonts`; эквивалентность требует проверки.
- Четыре знака в графе «Интерфейс» — RS‑232, обычный Ethernet, широковещание,
  синхронизация. `—` соответствует отсутствию отметок (примечание 2 на с. 73
  руководства). Условия модели, протокола, режима и версии ПО устройства
  проверяются дополнительно; обозначения A1.x относятся к истории драйвера.
- «Стенд» — выполнен вызов в цепочке 64-битный Python → 32-битный PowerShell →
  драйвер → UDP-эмулятор 1.0.2: `Connect`, `GetLPStatus`, `GetWeight` (1250 г),
  `Disconnect`. «Эмулятор» — подтверждённый ранее сценарий из документации
  [эмулятора](https://github.com/thegrayfoxxx/shtrih-print-emulator/blob/v1.0.2/docs/windows.md)
  (расширенный блок ПЛУ, строки сообщений, пользовательский формат).
  Эта отметка относится к сценарию в целом. «SDK» означает прогон через
  `ScaleClient(DriverConfig(...))` из 64-битного Python с тем же UDP-эмулятором.
  Проверки на физических весах предстоят.
- Целевые операции SDK указывают план реализации. Свойства COM — параметры
  операции в процессе-посреднике, включая общие `ResultCode` и
  `ResultCodeDescription` для диагностики.

## Документированные методы

`read_setting()` / `write_setting()` проверены через DLL и эмулятор для
`PLUAccess`, `TurnPrintON`, `PrintOffset` (коды до 8), `Brightness`,
`PrintPPlusON` (обычная модель и С), `ChangePLUPriceON`, `WritingPLUON`,
`ResetPLUafterPrintON`, `RecordKeepingON`, `FreePriceON`,
`PrintONPLUSelectionProp`, `UseGroupCodeAsProp` и `ResetPLUbyTimerProp`.
SDK сверяет код параметра в `Output`, так что значения совпадают с прямым
протоколом даже там, где драйвер преобразует COM-свойства.

- Проверено через SDK и DLL: обслуживание (`Beep`, `SetPassword`,
  `GetSerialNumber`, `SetPointPosition`, `SetDate`, `SetTime`, `SetScalesNumber`,
  `SetSoundMode`, `TurnOnBroadCast`, `FinishBroadcast`), администрирование
  каталога (`SetLoadMode`, `ClearGoodsDB`, `DeletePLUData`, `GetPLUNumberByCode`,
  `GetEmptyPLUNumber`, `GetPLUCount`, `GetMessagesCount`,
  `GetStringsCountInMessage`, `GetStringsCountInName`, `SetStringsCountInName`,
  `SetDBStruct`) и команды клавиатуры, заголовков, сообщений и символов валют.
  `SetCurrencyCourse` сквозным тестом подтверждён для `0`: ненулевой курс
  имеет разные представления в DLL и эмуляторе.
- `GetExchangeParam`, `SetExchangeParam` и `RestoreParam` подключены к
  `DriverSerialConfig`; Windows-стенд с COM-портом не проверен.
- Менеджер локальных логических устройств `*LD`, окно `ShowProperties`
  и внутренний повторный разбор `GetPreviousAnswer` — функции Windows-драйвера,
  а не отдельные команды весов. SDK задаёт подключение явной конфигурацией,
  а восстановление потерянного ответа реализует на уровне прямого транспорта.

| Метод | Действие | Параметры и результаты (основные) | Стр. | Интерфейс | Примечание по версии | Цель SDK | Проверка |
|---|---|---|---:|:---:|---|---|---|
| `AddLD` | Добавляет локальное ЛУ; номер выдаётся в LDNumber. | вх: `LDName`, `LDComNumber`, `LDBaudRate`, `LDInterface`, `LDBroadcast` …; вых: `LDNumber` | 74 | — | — | Логические устройства | DLL |
| `DeleteLD` | Удаляет локальное ЛУ по LDNumber. | вх: `LDNumber` | 75 | — | — | Логические устройства | DLL |
| `GetActiveLD` | Читает номер и индекс активного ЛУ. | вых: `LDNumber`, `LDIndex` | 75 | — | — | Логические устройства | DLL |
| `GetCountLD` | Читает количество локальных ЛУ. | вых: `LDCount` | 75 | — | — | Логические устройства | DLL |
| `GetParamLD` | Читает параметры локального ЛУ по LDNumber. | вх: `LDNumber`; вых: `LDName`, `LDComNumber`, `LDBaudRate`, `LDInterface`, `LDBroadcast` … | 76 | — | — | Логические устройства | DLL |
| `SetActiveLD` | Делает ЛУ активным и копирует его параметры в свойства драйвера. | вх: `LDNumber`; вых: `ComNumber`, `BaudRate`, `DeviceInterface`, `Broadcast`, `RemotePort` … | 76 | — | — | Логические устройства | DLL |
| `SetParamLD` | Пишет параметры локального ЛУ по LDNumber. | вх: `LDNumber`, `LDName`, `LDComNumber`, `LDBaudRate`, `LDInterface` … | 77 | — | — | Логические устройства | DLL |
| `EnumLD` | Читает параметры ЛУ по индексу; список ЛУ хранится локально. | вх: `LDIndex`; вых: `LDNumber`, `LDName`, `LDComNumber`, `LDBaudRate`, `LDInterface` … | 77 | — | — | Логические устройства | DLL |
| `Beep` | Выдаёт звуковой сигнал. | — | 78 | `+++-` | — | Сеанс и диагностика | DLL |
| `Connect` | Устанавливает соединение; неявно вызывает GetDeviceMetrics и GetLPStatus. | вх: `PortNumber`, `ComNumber`, `BaudRate`, `TimeOut`, `RemoteHost` …; вых: `Connected` | 78 | `++--` | — | открытие сеанса | DLL, SDK |
| `Disconnect` | Разрывает соединение. | вых: `Connected` | 79 | `++--` | — | закрытие сеанса | DLL, SDK |
| `GetDeviceMetrics` | Читает идентификацию устройства: тип, модель, версии, кодовую страницу. | вых: `UmajorProtocolVersion`, `UminorProtocolVersion`, `UmajorType`, `UminorType`, `Umodel` … | 79 | `++--` | — | `identify` | DLL, SDK |
| `GetLPStatus` | Читает полное состояние КЭ и его параметры. | вых: `Date`, `Time`, `VersionLP`, `BuildLP`, `DateLP` … | 80 | `++--` | — | `read_status` | DLL, SDK |
| `GetMode` | Читает режим и подрежим КЭ. | вых: `Mode`, `AdvancedMode` | 83 | `++--` | — | `read_mode` | DLL, SDK |
| `SetLoadMode` | Включает/выключает режим быстрой загрузки; расчёт веса в нём не ведётся. | вх: `Password`, `QuickLoadON` | 84 | `++--` | A1.3+ | Каталог и сообщения | DLL |
| `GetExchangeParam` | Читает скорость и таймаут КЭ; только RS232, порт 0. | вх: `Password`, `PortNumber`; вых: `BaudRate`, `TimeOut` | 84 | `+---` | — | Сеанс и диагностика | DLL |
| `SetExchangeParam` | Меняет скорость и таймаут КЭ; только RS232, порт 0. | вх: `Password`, `PortNumber`, `BaudRate`, `TimeOut` | 84 | `+---` | — | Сеанс и диагностика | DLL |
| `SetPassword` | Меняет пароль доступа к КЭ. | вх: `Password`, `NewPassword` | 85 | `++-+` | — | Сеанс и диагностика | DLL |
| `RestoreParam` | Восстанавливает параметры КЭ; для протокола 1.1 по Ethernet не поддерживается. | вх: `Password` | 85 | `+---` | — | Сеанс и диагностика | DLL |
| `TurnOnBroadCast` | Разрешает приём широковещательных команд; только Ethernet. | вх: `Password` | 85 | `-+--` | — | Сеанс и диагностика | DLL |
| `FinishBroadcast` | Запрещает широковещание и возвращает счётчики команд; только Ethernet. | вх: `Password`; вых: `CommCount`, `SuccessCommCount` | 85 | `-+--` | — | Сеанс и диагностика | DLL |
| `ShowProperties` | Открывает локальное окно настройки свойств драйвера. | вх: `ComNumber`, `BaudRate`, `DeviceInterface`, `RemoteHost`, `RemotePort`; вых: `Connected` | 86 | — | — | Сеанс и диагностика | DLL |
| `GetPreviousAnswer` | Повторно разбирает ответ на предыдущую команду; без сохранённого ответа — ошибка. | вых: `Output`, `isPreviousAnswer` | 86 | — | A1.1+ | Сеанс и диагностика | DLL |
| `SetDate` | Устанавливает дату в КЭ. | вх: `Password`, `Date` | 87 | `++--` | — | Настройки весов | DLL |
| `SetTime` | Устанавливает время в КЭ. | вх: `Password`, `Time` | 87 | `++--` | — | Настройки весов | DLL |
| `SetPointPosition` | Устанавливает положение десятичной точки. | вх: `Password`, `PointPosition` | 87 | `++--` | — | Настройки весов | DLL |
| `SetDateFormat` | Устанавливает формат даты. | вх: `Password`, `DateFormat` | 87 | `++--` | — | `set_date_format` | DLL, SDK |
| `SetTimeFormat` | Устанавливает формат времени. | вх: `Password`, `TimeFormat` | 88 | `++--` | — | `set_time_format` | DLL, SDK |
| `SetScalesNumber` | Устанавливает номер весов. | вх: `Password`, `ScalesNumber` | 88 | `++--` | — | Настройки весов | DLL |
| `GetSerialNumber` | Читает заводской номер весов. | вх: `Password`; вых: `SerialNumberProp` | 88 | — | A1.8+ | Настройки весов | DLL |
| `SetPrintMode` | Устанавливает режим печати. | вх: `Password`, `PrintMode` | 88 | `++--` | — | `set_print_mode` | DLL, SDK |
| `SetSoundMode` | Включает/выключает звук. | вх: `Password`, `SoundON` | 88 | `++--` | — | Настройки весов | DLL |
| `SetPackagingMode` | Включает/выключает фасовку. | вх: `Password`, `PackagingON` | 89 | `++--` | — | `set_prepack` | DLL, SDK |
| `SetAutoPrintWeight` | Устанавливает порог автопечати. | вх: `Password`, `AutoprintWeight` | 89 | `++--` | — | `set_autoprint_threshold` | DLL, SDK |
| `SetCurrencyCourse` | Устанавливает курс валюты. | вх: `Password`, `CurrencyCourse` | 89 | `++--` | — | Настройки весов | DLL |
| `GetPLUAccess` | Читает доступ к ПЛУ. | вх: `Password`; вых: `PLUAccess` | 89 | `++--` | A1.1+ | Настройки весов | DLL |
| `SetPLUAccess` | Устанавливает доступ к ПЛУ. | вх: `Password`, `PLUAccess` | 90 | `++--` | A1.1+ | Настройки весов | DLL |
| `GetEmptyPLUNumber` | Ищет пустое ПЛУ по всей таблице; таймаут 5 с. | вх: `Password`; вых: `PLUNumber` | 90 | — | A1.8+ | Каталог и сообщения | DLL |
| `GetPLUNumberByCode` | Ищет ПЛУ по коду товара; таймаут 5 с. | вх: `Password`; вых: `PLUNumber` | 90 | — | A1.8+ | Каталог и сообщения | DLL |
| `GetLabelFormat` | Читает формат этикетки. | вх: `Password`; вых: `LabelFormat` | 90 | `++--` | — | `read_label_format` | DLL, SDK |
| `SetLabelFormat` | Устанавливает формат этикетки. | вх: `Password`, `LabelFormat` | 91 | `++--` | — | `set_label_format` | DLL, SDK |
| `GetPrefixBCType` | Читает тип префикса ШК. | вх: `Password`; вых: `PrefixBCType` | 91 | `++--` | — | `read_barcode_prefix_type` | DLL, SDK |
| `SetPrefixBCType` | Устанавливает тип префикса ШК. | вх: `Password`, `PrefixBCType` | 92 | `++--` | — | `set_barcode_prefix_type` | DLL, SDK |
| `GetBCFormat` | Читает структуру ШК. | вх: `Password`; вых: `BCFormat` | 92 | `++--` | — | `read_barcode_format` | DLL, SDK |
| `SetBCFormat` | Устанавливает структуру ШК. | вх: `Password`, `BCFormat` | 92 | `++--` | — | `set_barcode_format` | DLL, SDK |
| `GetPrefixBC` | Читает штучный, итоговый и весовой префиксы ШК. | вх: `Password`; вых: `PrefixBCWeightGoods`, `PrefixBCPieceGoods`, `PrefixBCTotalLabel` | 93 | `++--` | — | `read_barcode_prefixes` | DLL, SDK |
| `SetPiecePrefixBC` | Устанавливает штучный префикс ШК. | вх: `Password`, `PrefixBCPieceGoods` | 93 | `++--` | — | `set_barcode_prefix` | DLL, SDK |
| `SetTotalPrefixBC` | Устанавливает итоговый префикс ШК. | вх: `Password`, `PrefixBCTotalLabel` | 93 | `++--` | — | `set_barcode_prefix` | DLL, SDK |
| `SetWeightPrefixBC` | Устанавливает весовой префикс ШК. | вх: `Password`, `PrefixBCWeightGoods` | 93 | `++--` | — | `set_barcode_prefix` | DLL, SDK |
| `GetGS1Prefix` | Читает GS1-префикс ШК. | вх: `Password`; вых: `GS1BCPrefix` | 94 | `++--` | A1.7+ | `read_gs1_prefix` | DLL, SDK |
| `SetGS1Prefix` | Пишет GS1-префикс ШК. | вх: `Password`, `GS1BCPrefix` | 94 | `++--` | A1.7+ | `set_gs1_prefix` | DLL, SDK |
| `GetGS1Number` | Читает GS1-номер предприятия. | вх: `Password`; вых: `GS1PlantNumber` | 94 | `++--` | A1.7+ | `read_gs1_company` | DLL, SDK |
| `SetGS1Number` | Пишет GS1-номер предприятия. | вх: `Password`, `GS1PlantNumber` | 94 | `++--` | A1.7+ | `set_gs1_company` | DLL, SDK |
| `GetUseEAN5` | Читает признак использования EAN5. | вх: `Password`; вых: `UseEAN5Prop` | 95 | — | A1.8+ | `read_ean5_mode` | DLL, SDK |
| `SetUseEAN5` | Пишет признак использования EAN5. | вх: `Password`, `UseEAN5Prop` | 95 | — | A1.8+ | `set_ean5_mode` | DLL, SDK |
| `GetPrintPPlusMode` | Читает режим «Печать по П+». | вх: `Password`; вых: `PrintPPlusON` | 95 | `++--` | — | Печать и принтер | DLL |
| `SetPrintPPlusMode` | Устанавливает режим «Печать по П+». | вх: `Password`, `PrintPPlusON` | 95 | `++--` | — | Печать и принтер | DLL |
| `GetPrintContinuousRibbonMode` | Читает режим печати на непрерывной ленте. | вх: `Password`; вых: `PrintContinuousRibbonON` | 96 | `++--` | — | `read_print_stock` | DLL, SDK |
| `SetPrintContinuousRibbonMode` | Устанавливает режим печати на непрерывной ленте. | вх: `Password`, `PrintContinuousRibbonON` | 96 | `++--` | — | `set_print_stock` | DLL, SDK |
| `GetControlLabelMode` | Читает режим датчика этикетки. | вх: `Password`; вых: `ControlLabelON`, `ControlLabelProp` | 96 | `++--` | — | `read_label_sensor_mode` | DLL, SDK |
| `SetControlLabelMode` | Устанавливает режим датчика этикетки. | вх: `Password`, `ControlLabelON`, `ControlLabelProp` | 96 | `++--` | — | `set_label_sensor_mode` | DLL, SDK |
| `GetPrintableFields` | Читает печатаемые поля. | вх: `Password`; вых: `PrintableFields` | 97 | `++--` | — | `read_printable_fields` | DLL, SDK |
| `SetPrintableFields` | Устанавливает печатаемые поля. | вх: `Password`, `PrintableFields` | 97 | `++--` | — | `set_printable_fields` | DLL, SDK |
| `GetChangePLUPriceMode` | Читает режим изменения цены ПЛУ. | вх: `Password`; вых: `ChangePLUPriceON` | 97 | `++--` | — | Каталог и сообщения | DLL |
| `SetChangePLUPriceMode` | Устанавливает режим изменения цены ПЛУ. | вх: `Password`, `ChangePLUPriceON` | 98 | `++--` | — | Каталог и сообщения | DLL |
| `GetWritingPLUMode` | Читает режим записи цены ПЛУ. | вх: `Password`; вых: `WritingPLUON` | 98 | `++--` | — | Каталог и сообщения | DLL |
| `SetWritingPLUMode` | Устанавливает режим записи цены ПЛУ. | вх: `Password`, `WritingPLUON` | 98 | `++--` | — | Каталог и сообщения | DLL |
| `GetResetPLUAfterPrintMode` | Читает сброс ПЛУ после печати. | вх: `Password`; вых: `ResetPLUafterPrintON` | 98 | `++--` | — | Каталог и сообщения | DLL |
| `SetResetPLUAfterPrintMode` | Устанавливает сброс ПЛУ после печати. | вх: `Password`, `ResetPLUafterPrintON` | 99 | `++--` | — | Каталог и сообщения | DLL |
| `GetResetPLUbyTimer` | Читает сброс ПЛУ по таймеру. | вх: `Password`; вых: `ResetPLUbyTimerProp` | 99 | — | A1.7+ | Настройки весов | DLL |
| `SetResetPLUbyTimer` | Устанавливает сброс ПЛУ по таймеру. | вх: `Password`, `ResetPLUbyTimerProp` | 99 | — | A1.7+ | Настройки весов | DLL |
| `GetRecordKeepingMode` | Читает учёт по ПЛУ. | вх: `Password`; вых: `RecordKeepingON` | 99 | `++--` | — | Каталог и сообщения | DLL |
| `SetRecordKeepingMode` | Устанавливает учёт по ПЛУ. | вх: `Password`, `RecordKeepingON` | 100 | `++--` | — | Каталог и сообщения | DLL |
| `GetFreePriceMode` | Читает режим свободной цены. | вх: `Password`; вых: `FreePriceON` | 100 | `++--` | A1.1+ | Каталог и сообщения | DLL |
| `SetFreePriceMode` | Устанавливает режим свободной цены. | вх: `Password`, `FreePriceON` | 100 | `++--` | A1.1+ | Каталог и сообщения | DLL |
| `GetPrintONPLUSelection` | Читает печать по выбору ПЛУ. | вх: `Password`; вых: `PrintONPLUSelectionProp` | 100 | `++--` | A1.7+ | Каталог и сообщения | DLL |
| `SetPrintONPLUSelection` | Устанавливает печать по выбору ПЛУ. | вх: `Password`, `PrintONPLUSelectionProp` | 101 | `++--` | A1.7+ | Каталог и сообщения | DLL |
| `GetUseGroupCodeAs` | Читает назначение группового кода. | вх: `Password`; вых: `UseGroupCodeAsProp` | 101 | `++--` | A1.7+ | Внутренний вызов перед чтением или записью ПЛУ | DLL, SDK |
| `SetUseGroupCodeAs` | Устанавливает назначение группового кода. | вх: `Password`, `UseGroupCodeAsProp` | 101 | `++--` | A1.7+ | Каталог и сообщения | DLL |
| `GetLabelTitle` | Читает заголовок обычной этикетки. | вх: `Password`; вых: `LabelTitle` | 101 | `++--` | — | Форматы этикеток | DLL |
| `SetLabelTitle` | Устанавливает заголовок обычной этикетки. | вх: `Password`, `LabelTitle` | 101 | `+++-` | — | Форматы этикеток | DLL |
| `GetTotalLabelTitle` | Читает заголовок итоговой этикетки. | вх: `Password`; вых: `TotalLabelTitle` | 102 | `++--` | — | Форматы этикеток | DLL |
| `SetTotalLabelTitle` | Устанавливает заголовок итоговой этикетки. | вх: `Password`, `TotalLabelTitle` | 102 | `+++-` | — | Форматы этикеток | DLL |
| `GetShopName` | Читает название магазина. | вх: `Password`, `StringNumber`; вых: `ShopName` | 102 | `++--` | — | `read_shop_name_line` | DLL, SDK |
| `SetShopName` | Устанавливает название магазина. | вх: `Password`, `StringNumber`, `ShopName` | 102 | `+++-` | — | `write_shop_name_line` | DLL, SDK |
| `GetReclameMessage` | Читает рекламную строку. | вх: `Password`; вых: `ReclameString` | 103 | `++--` | — | Форматы этикеток | DLL |
| `SetReclameMessage` | Устанавливает рекламную строку. | вх: `Password`, `ReclameString` | 103 | `+++-` | — | Форматы этикеток | DLL |
| `ShowMessage1` | Показывает срочное сообщение на дисплее КЭ. | вх: `Password`, `ReclameString` | 103 | `+++-` | — | Форматы этикеток | DLL |
| `GetStaticText` | Читает редактируемый текст этикетки. | вх: `Password`, `StringNumber`; вых: `StaticTextProp` | 103 | `++--` | A1.7+ | `read_label_text` | DLL, SDK |
| `SetStaticText` | Пишет редактируемый текст этикетки. | вх: `Password`, `StaticTextProp`, `StringNumber` | 104 | `++--` | A1.7+ | `write_label_text` | DLL, SDK |
| `SetPLUData` | Пишет основные поля ПЛУ; дату реализации и тип товара не записывает. | вх: `Password`, `PLUNumber`, `Price`, `Tare`, `ItemCode` … | 104 | `+++-` | — | `write_plu` | DLL, SDK |
| `SetPLUDataEx` | Пишет расширенный ПЛУ; КЭ 3.0+. Для даты изготовления и полей формата, ШК и префикса нужен протокол 1.4+. | вх: `Password`, `PLUNumber`, `Price`, `Tare`, `ItemCode` … | 105 | `+++-` | A1.3+ | `write_extended_plu` | DLL, SDK |
| `SetPLUBlockData` | Пишет блок из 1–6 ПЛУ последовательно; при ошибке SDK проверяет номер ПЛУ в кадре `55h`. | вх: `Password`; вых: `PLUNumber`, `Output` | 106 | `+++-` | A1.3+ | `upload_catalog_blocks` | DLL, SDK |
| `AddPLUToBlock` | Добавляет ПЛУ в блок; не более 6 ПЛУ, ошибка переполнения исправлена в A1.5.510. | вх: `PLUNumber`, `Price`, `Tare`, `ItemCode`, `NameFirst` … | 106 | — | A1.3+ | `upload_catalog_blocks` | DLL, SDK |
| `ClearBlock` | Очищает блок данных, удаляя из него данные обо всех ПЛУ. | — | 107 | — | A1.3+ | `upload_catalog_blocks` | DLL, SDK |
| `GetPLUData` | Читает основные поля ПЛУ; дату реализации и тип товара не читает. | вх: `Password`, `PLUNumber`; вых: `Price`, `Tare`, `ItemCode`, `NameFirst`, `NameSecond` … | 107 | `++--` | — | `read_plu` | DLL, SDK |
| `GetPLUDataEx` | Читает все поля ПЛУ, включая дату реализации и тип; КЭ 3.0+. | вх: `Password`, `PLUNumber`; вых: `Price`, `Tare`, `ItemCode`, `NameFirst`, `NameSecond` … | 108 | `++--` | A1.3+ | `read_extended_plu` | DLL, SDK |
| `SetMessageData` | Пишет одну строку сообщения. | вх: `Password`, `MessageNumber`, `StringNumber`, `MessageString` | 109 | `+++-` | — | `write_message_line` | DLL, SDK |
| `GetMessageData` | Читает одну строку сообщения. | вх: `Password`, `MessageNumber`, `StringNumber`; вых: `MessageString` | 110 | `++--` | — | `read_message_line` | DLL, SDK |
| `AddMessageToBlock` | Добавляет строку сообщения в блок. | вх: `MessageNumber`, `StringNumber`, `MessageString` | 110 | — | A1.7+ | `upload_messages` | DLL, SDK |
| `SetMessageBlockData` | Пишет блок до 8 строк; SDK использует адрес отказа из `Output`, поскольку свойства COM могут быть устаревшими. | вх: `Password`; вых: `MessageNumber`, `StringNumber`, `Output` | 110 | `+++-` | A1.7+ | `upload_messages` | DLL, SDK |
| `ClearMessageBlock` | Очищает блок сообщений. | — | 111 | — | A1.7+ | `upload_messages` | DLL, SDK |
| `DeletePLUData` | Очищает ПЛУ с указанным номером. | вх: `Password`, `PLUNumber` | 111 | `++--` | — | Каталог и сообщения | DLL |
| `ClearGoodsDB` | Очищает таблицы товаров и сообщений. | вх: `Password` | 111 | `++-+` | — | Каталог и сообщения | DLL |
| `SetDBStruct` | Меняет структуру товарной базы; требует пустых таблиц, затем ClearGoodsDB/ClearCash. | вх: `Password`, `DBStructProp` | 111 | `++--` | A1.8+ | Структура каталога | DLL |
| `GetPLUCharge` | Читает итоги по ПЛУ без обнуления. | вх: `Password`, `PLUNumber`; вых: `TotalSum`, `TotalSalesCount`, `TotalWeight` | 112 | `++--` | — | `read_plu_sales_totals` | DLL, SDK |
| `GetCharge` | Читает общие итоги без обнуления. | вх: `Password`; вых: `TotalSumAllPLU`, `TotalSumPieceGoods`, `TotalSumWeightGoods` | 112 | `++--` | — | `read_sales_totals` | DLL, SDK |
| `ClearCash` | Обнуляет общие итоги и итоги по ПЛУ. | вх: `Password` | 112 | `++-+` | — | `clear_sales_totals` | DLL, SDK |
| `SetZero` | Обнуляет показания массы; Password2. | вх: `Password2` | 113 | `++-+` | — | `zero` | DLL, SDK (отказ) |
| `SetTare` | Берёт актуальную массу как тару; Password2. | вх: `Password2` | 113 | `++-+` | — | `tare_current` | DLL, SDK |
| `SetPrice` | Устанавливает цену в КЭ. | вх: `Password`, `Price` | 113 | `++--` | — | `set_price` | DLL, SDK |
| `SetCurPLU` | Выбирает товар по номеру ПЛУ; Password2. | вх: `Password2`, `CurPLU` | 113 | `++-+` | — | `select_plu` | DLL, SDK |
| `SetGoodsType` | Задаёт тип выбранного товара: весовой или штучный. | вх: `Password`, `GoodsType` | 114 | `++--` | — | `set_goods_type` | DLL, SDK |
| `GetWeight` | Читает актуальную массу в кг. | вх: `Password`; вых: `Weight` | 114 | `++--` | — | `read_weight` | DLL, SDK |
| `GetDisplayData` | Читает массу/количество, цену, стоимость и тип товара. | вх: `Password`; вых: `Weight`, `Quantity`, `Price`, `Cost`, `GoodsType` | 114 | `++--` | — | `read_weighing` | DLL, SDK |
| `SetTareValue` | Задаёт тару из свойства Tare; Password2. | вх: `Password2`, `Tare` | 115 | `++-+` | — | `set_tare` | DLL, SDK |
| `SetCurrEquivMode` | Устанавливает/сбрасывает подсчёт валютного эквивалента. | вх: `Password`, `CurrEquivOn` | 115 | `++--` | — | `set_currency_equivalent` | DLL, SDK |
| `SetQuantity` | Устанавливает количество штучного товара. | вх: `Password`, `Quantity` | 115 | `++--` | — | `set_quantity` | DLL, SDK |
| `GetWeightDeviceStatus` | Читает признаки автонуля, тары, успокоения и текущие значения. | вх: `Password`; вых: `WeightDeviceMode`, `Weight`, `Quantity`, `Tare`, `GoodsType` | 115 | `++--` | — | `read_weighing_state` | DLL, SDK |
| `FeedDocument` | Промотка бумаги; таймаут 5 с. | вх: `Password` | 116 | `++-+` | — | `feed_label` | DLL, SDK |
| `PrintLabel` | Печатает этикетку по текущим массе/количеству, цене и стоимости; Password2. | вх: `Password2`; вых: `Weight`, `Quantity`, `Cost`, `GoodsType`, `Output` | 116 | `++-+` | — | `print_label` | DLL, SDK |
| `PrintTestLabel` | Печатает тестовую этикетку для проверки качества печати. | вх: `Password` | 116 | `++-+` | — | `print_test_label` | DLL, SDK |
| `PrintCashReport` | Печатает общий отчёт или отчёт по ПЛУ. | вх: `Password`, `ReportType`, `PLUNumber` | 117 | `++-+` | — | `print_sales_report` | DLL, SDK |
| `PrintTotalLabel` | Печатает итоговую этикетку; сумматор должен быть не пуст. | вх: `Password` | 117 | `++-+` | — | `print_total_label` | DLL, SDK |
| `GetTurnPrint` | Читает разворот печати. | вх: `Password`; вых: `TurnPrintON` | 117 | — | A1.7+ | Печать и принтер | DLL |
| `SetTurnPrint` | Устанавливает разворот печати. | вх: `Password`, `TurnPrintON` | 117 | — | A1.7+ | Печать и принтер | DLL |
| `GetPrintOffset` | Читает смещение печати. | вх: `Password`; вых: `PrintOffset` | 118 | `++--` | — | Печать и принтер | DLL |
| `SetPrintOffset` | Устанавливает смещение печати. | вх: `Password`, `PrintOffset` | 118 | `++--` | — | Печать и принтер | DLL |
| `GetBrightness` | Читает контраст печати. | вх: `Password`; вых: `Brightness` | 118 | `++--` | — | Печать и принтер | DLL |
| `SetBrightness` | Устанавливает контраст печати. | вх: `Password`, `Brightness` | 118 | `++--` | — | Печать и принтер | DLL |
| `GetPrinterStatus` | Читает состояние печатающего устройства. | вх: `Password`; вых: `PrinterMode` | 119 | `++--` | — | `read_printer_status` | DLL, SDK |
| `GetLabelParams` | Читает координаты формата; SDK использует кадр протокола 1.6 из `Output`. | вх: `Password`, `LabelFormat`; вых: `LabelLength`, координаты … | 119 | `++--` | — | `read_label_layout` | DLL, SDK |
| `SetLabelParams` | Пишет координаты формата; SDK проверяет преобразование `BCHeight` и сверяет запись чтением. | вх: `Password`, `LabelFormat`, `LabelLength`, координаты … | 121 | `++--` | — | `write_label_layout` | DLL, SDK |
| `GetLabelParamsEx` | Читает дополнительные координаты формата этикетки. | вх: `Password`, `LabelFormat`; вых: `Picture3XPos`, `Picture3YPos`, `Picture4XPos`, `Picture4YPos` … | 122 | `++--` | A1.7+ | `read_extra_label_layout` | DLL, SDK |
| `SetLabelParamsEx` | Пишет дополнительные координаты формата этикетки. | вх: `Password`, `LabelFormat`, `Picture3XPos`, `Picture3YPos`, `Picture4XPos` … | 123 | `++--` | A1.7+ | `write_extra_label_layout` | DLL, SDK |
| `GetAvailableFonts` | Читает битовую маску доступных встроенных шрифтов. | вх: `Password`; вых: `AvaibleFontsProp` | 124 | `++--` | A1.7+ | `read_available_label_fonts` | DLL: `GetAvaibleFonts`, SDK |
| `GetFonts` | Читает шрифты выбранного формата этикетки. | вх: `Password`, `LabelFormat`; вых: `FontGoodsName`, `FontShopName`, `FontDate`, `FontTime`, `FontShelfLife` … | 125 | `++--` | A1.7+ | `read_label_fonts` | DLL, SDK |
| `SetFonts` | Пишет шрифты; только для форматов 10–14. | вх: `Password`, `LabelFormat`, `FontGoodsName`, `FontShopName`, `FontDate` … | 126 | `++--` | A1.7+ | `write_label_fonts` | DLL, SDK |
| `GetStringsLength` | Читает длины строковых элементов этикетки. | вх: `Password`; вых: `FontDate`, `FontTime`, `FontShelfLife`, `FontWeight`, `FontTare` … | 127 | `++--` | A1.7+ | `read_label_field_lengths` | DLL, SDK |
| `LoadLineData` | Загружает изображение 1–4 блоками; номер изображения задаётся в атрибутах товара. | вх: `Password`, `Picture1Length`, `Picture1Width`, `Picture2Length`, `Picture2Width` … | 128 | `+++-` | — | `upload_label_image` | DLL, SDK, сравнение пикселей в эмуляторе |
| `LoadDisplaySymbol` | Загружает символ валюты для экрана. | вх: `Password`, `SymbolNumber`, `SymbolSize`, `SymbolData` | 128 | `+++-` | — | Графика и символы | DLL |
| `LoadPrintSymbol` | Загружает символ валюты для печати. | вх: `Password`, `SymbolNumber`, `SymbolSize`, `SymbolData` | 128 | `+++-` | — | Графика и символы | DLL |
| `GetPictureSize` | Читает размеры изображения с указанным номером. | вх: `Password`, `PictureNumber`; вых: `Picture1Length`, `Picture1Width`, `Picture2Length`, `Picture2Width`, `Picture3Length` … | 129 | `++--` | — | `read_label_image_size` | DLL, SDK |
| `GetPLUCount` | Читает максимальное число ПЛУ для текущей структуры базы. | вх: `Password`; вых: `PLUCount` | 129 | `++--` | — | Структура каталога | DLL |
| `GetMessagesCount` | Читает максимальное число сообщений для текущей структуры базы. | вх: `Password`; вых: `MessagesCount` | 129 | `++--` | — | Структура каталога | DLL |
| `GetStringsCountInMessage` | Читает число строк в сообщении для текущей структуры базы. | вх: `Password`; вых: `StringsCountInMessage` | 130 | `++--` | — | Структура каталога | DLL |
| `GetStringsCountInName` | Читает число строк в наименовании товара. | вх: `Password`; вых: `StringsCountInName` | 130 | `++--` | — | Структура каталога | DLL |
| `SetStringsCountInName` | Пишет число строк в наименовании товара. | вх: `Password`, `StringsCountInName` | 130 | `++--` | — | Структура каталога | DLL |
| `GetSummator` | Читает сумму, массу/количество и число операций сумматора. | вх: `Password`; вых: `sSum`, `sWeight`, `sSalesCount` | 131 | `++--` | — | `read_summator` | DLL, SDK |
| `AddSummator` | Добавляет текущие стоимость и массу/количество в сумматор. | вх: `Password` | 131 | `++-+` | — | `add_to_summator` | DLL, SDK |
| `CancelAddingSummator` | Отменяет последнее добавление в сумматор. | вх: `Password` | 131 | `++-+` | — | `undo_summator` | DLL, SDK |
| `ClearSummator` | Очищает сумматор. | вх: `Password` | 131 | `++-+` | — | `clear_summator` | DLL, SDK |
| `LockKeyboard` | Блокирует/разблокирует клавиатуру КЭ. | вх: `Password`, `LockKeyboardON`; вых: `KeyboardMode` | 132 | `+++-` | — | Клавиатура | DLL |
| `KeyEmulation` | Эмулирует нажатие клавиши; Password2. | вх: `Password2`, `Key` | 132 | `++-+` | — | Клавиатура | DLL |
| `GetHotkeyValue` | Читает функцию, привязанную к клавише быстрого доступа. | вх: `Password`, `Hotkey`; вых: `HotkeyType`, `Price`, `PLUNumber`, `HotkeyValue` | 132 | `++--` | — | Клавиатура | DLL |
| `SetHotkeyValue` | Привязывает функцию к клавише быстрого доступа. | вх: `Password`, `Hotkey`, `HotkeyType`, `Price`, `PLUNumber` … | 133 | `+++-` | — | Клавиатура | DLL |
| `GetFunctionKeys` | Читает значение параметра «Функциональные клавиши». | вх: `Password`; вых: `FuncKeyValue` | 133 | `++--` | A1.3+ | Клавиатура | DLL |
| `SetFunctionKeys` | Пишет значение параметра «Функциональные клавиши». | вх: `Password`, `FuncKeyValue` | 134 | `++--` | A1.3+ | Клавиатура | DLL |

## Свойства из руководства

Тип и доступ приведены по таблице производителя (`R` — чтение, `W` — запись,
`RW` — чтение и запись; расшифровка типов — в разделе «Типы данных»).
Доступ к свойству из SDK покрывается через использующие его операции.

| Свойство | Тип | Доступ | Стр. | DLL |
|---|:---:|:---:|---:|---|
| `AdvancedMode` | `I` | R | 144 | `AdvancedMode` |
| `AutoprintWeight` | `F` | RW | 145 | `AutoprintWeight` |
| `AvaibleFontsProp` | `I` | R | 144 | `AvaibleFontsProp` |
| `BaudRate` | `I` | RW | 145 | `BaudRate` |
| `BCFormat` | `I` | RW | 145 | `BCFormat` |
| `BCHeight` | `I` | RW | 146 | `BCHeight` |
| `BCTestLine` | `L` | RW | 146 | `BCTestLine` |
| `BCXPos` | `I` | RW | 147 | `BCXPos` |
| `BCYPos` | `I` | RW | 147 | `BCYPos` |
| `Brightness` | `I` | RW | 147 | `Brightness` |
| `Broadcast` | `L` | RW | 147 | `Broadcast` |
| `BroadcastPause` | `I` | RW | 148 | `BroadcastPause` |
| `BruttoXPos` | `I` | RW | 148 | `BruttoXPos` |
| `BruttoYPos` | `I` | RW | 148 | `BruttoYPos` |
| `BuildLP` | `I` | R | 148 | `BuildLP` |
| `ChangePLUPriceON` | `L` | RW | 148 | `ChangePLUPriceON` |
| `Collision` | `I` | R | 149 | `Collision` |
| `CommCount` | `I` | R | 149 | `CommCount` |
| `ComNumber` | `I` | RW | 149 | `ComNumber` |
| `Connected` | `L` | R | 149 | `Connected` |
| `ControlLabelON` | `L` | RW | 149 | `ControlLabelON` |
| `ControlLabelProp` | `I` | RW | 150 | `ControlLabelProp` |
| `Cost` | `C` | R | 150 | `Cost` |
| `CostXPos` | `I` | RW | 150 | `CostXPos` |
| `CostYPos` | `I` | RW | 150 | `CostYPos` |
| `CurPLU` | `I` | RW | 150 | `CurPLU` |
| `CurrencyCourse` | `F` | RW | 151 | `CurrencyCourse` |
| `CurrEquiv` | `C` | R | 151 | `CurrEquiv` |
| `CurrEquivOn` | `L` | RW | 151 | `CurrEquivOn` |
| `CurrEquivXPos` | `I` | RW | 151 | `CurrEquivXPos` |
| `CurrEquivYPos` | `I` | RW | 151 | `CurrEquivYPos` |
| `Date` | `D` | RW | 152 | `Date` |
| `DateFormat` | `I` | RW | 152 | `DateFormat` |
| `DateLP` | `D` | R | 152 | `DateLP` |
| `DateXPos` | `I` | RW | 152 | `DateXPos` |
| `DateYPos` | `I` | RW | 152 | `DateYPos` |
| `DBStructProp` | `I` | R | 153 | `DBStructProp` |
| `DeviceInterface` | `I` | RW | 153 | `DeviceInterface` |
| `Discreteness` | `I` | R | 153 | `Discreteness` |
| `DriverPointPosition` | `I` | RW | 153 | `DriverPointPosition` |
| `Embodiment` | `I` | R | 154 | `Embodiment` |
| `ExpiryDate` | `D` | RW | 154 | `ExpiryDate` |
| `ExpiryDateXPos` | `I` | RW | 154 | `ExpiryDateXPos` |
| `ExpiryDateYPos` | `I` | RW | 155 | `ExpiryDateYPos` |
| `FileVersionLS` | `W` | R | 155 | `FileVersionLS` |
| `FileVersionMS` | `W` | R | 155 | `FileVersionMS` |
| `FontBrutto` | `I` | RW | 155 | `FontBrutto` |
| `FontCost` | `I` | RW | 155 | `FontCost` |
| `FontCurrEquiv` | `I` | RW | 156 | `FontCurrEquiv` |
| `FontDate` | `I` | RW | 156 | `FontDate` |
| `FontExpiryDate` | `I` | RW | 156 | `FontExpiryDate` |
| `FontGoodsName` | `I` | RW | 156 | `FontGoodsName` |
| `FontGroupCode` | `I` | RW | 157 | `FontGroupCode` |
| `FontInscrBrutto` | `I` | RW | 157 | `FontInscrBrutto` |
| `FontInscrCost` | `I` | RW | 157 | `FontInscrCost` |
| `FontInscrExpiry` | `I` | RW | 157 | `FontInscrExpiry` |
| `FontInscrManufactured` | `I` | RW | 158 | `FontInscrManufactured` |
| `FontInscrPackage` | `I` | RW | 158 | `FontInscrPackage` |
| `FontInscrPrice` | `I` | RW | 158 | `FontInscrPrice` |
| `FontInscrShelfLife` | `I` | RW | 158 | `FontInscrShelfLife` |
| `FontInscrWeight` | `I` | RW | 159 | `FontInscrWeight` |
| `FontItemCode` | `I` | RW | 159 | `FontItemCode` |
| `FontLabelNumber` | `I` | RW | 159 | `FontLabelNumber` |
| `FontManufacturedDate` | `I` | RW | 159 | `FontManufacturedDate` |
| `FontMessage` | `I` | RW | 160 | `FontMessage` |
| `FontNetto` | `I` | RW | 160 | `FontNetto` |
| `FontPLUNumber` | `I` | RW | 160 | `FontPLUNumber` |
| `FontPrice` | `I` | RW | 160 | `FontPrice` |
| `FontScalesNumber` | `I` | RW | 161 | `FontScalesNumber` |
| `FontShelfLife` | `I` | RW | 161 | `FontShelflife` |
| `FontShopName` | `I` | RW | 161 | `FontShopName` |
| `FontStaticText1` | `I` | RW | 161 | `FontStaticText1` |
| `FontStaticText2` | `I` | RW | 162 | `FontStaticText2` |
| `FontStaticText3` | `I` | RW | 162 | `FontStaticText3` |
| `FontStaticText4` | `I` | RW | 162 | `FontStaticText4` |
| `FontStaticText5` | `I` | RW | 162 | `FontStaticText5` |
| `FontSumCount` | `I` | RW | 162 | `FontSumCount` |
| `FontTare` | `I` | RW | 163 | `FontTare` |
| `FontTime` | `I` | RW | 163 | `FontTime` |
| `FontWeight` | `I` | RW | 163 | `FontWeight` |
| `FreePriceON` | `L` | RW | 163 | `FreePriceON` |
| `FuncKeyValue` | `I` | RW | 164 | `FuncKeyValue` |
| `GoodsNameXPos` | `I` | RW | 164 | `GoodsNameXPos` |
| `GoodsNameYPos` | `I` | RW | 164 | `GoodsNameYPos` |
| `GoodsType` | `I` | RW | 165 | `GoodsType` |
| `GroupCode` | `I` | RW | 165 | `GroupCode` |
| `GroupCodeXPos` | `I` | RW | 165 | `GroupCodeXPos` |
| `GroupCodeYPos` | `I` | RW | 165 | `GroupCodeYPos` |
| `GS1BCPrefix` | `I` | RW | 165 | `GS1BCPrefix` |
| `GS1PlantNumber` | `I` | RW | 166 | `GS1PlantNumber` |
| `Hotkey` | `I` | RW | 166 | `Hotkey` |
| `HotkeyType` | `I` | RW | 166 | `HotkeyType` |
| `HotkeyValue` | `I` | RW | 166 | `HotkeyValue` |
| `Input` | `S` | R | 166 | `Input` |
| `InscrBruttoXPos` | `I` | RW | 167 | `InscrBruttoXPos` |
| `InscrBruttoYPos` | `I` | RW | 167 | `InscrBruttoYPos` |
| `InscrCostXPos` | `I` | RW | 167 | `InscrCostXPos` |
| `InscrCostYPos` | `I` | RW | 167 | `InscrCostYPos` |
| `InscrExpiryXPos` | `I` | RW | 167 | `InscrExpiryXPos` |
| `InscrExpiryYPos` | `I` | RW | 168 | `InscrExpiryYPos` |
| `InscrManufacturedXPos` | `I` | RW | 168 | `InscrManufacturedXPos` |
| `InscrManufacturedYPos` | `I` | RW | 168 | `InscrManufacturedYPos` |
| `InscrPackageXPos` | `I` | RW | 168 | `InscrPackageXPos` |
| `InscrPackageYPos` | `I` | RW | 169 | `InscrPackageYPos` |
| `InscrPriceXPos` | `I` | RW | 169 | `InscrPriceXPos` |
| `InscrPriceYPos` | `I` | RW | 169 | `InscrPriceYPos` |
| `InscrShelfLifeXPos` | `I` | RW | 169 | `InscrShelfLifeXPos` |
| `InscrShelfLifeYPos` | `I` | RW | 170 | `InscrShelfLifeYPos` |
| `InscrWeightXPos` | `I` | RW | 170 | `InscrWeightXPos` |
| `InscrWeightYPos` | `I` | RW | 170 | `InscrWeightYPos` |
| `Invader` | `S` | R | 170 | `Invader` |
| `InvaderPort` | `I` | R | 170 | `InvaderPort` |
| `isPreviousAnswer` | `L` | R | 170 | `isPreviousAnswer` |
| `ItemCode` | `I` | RW | 171 | `ItemCode` |
| `ItemCodeXPos` | `I` | RW | 171 | `ItemCodeXPos` |
| `ItemCodeYPos` | `I` | RW | 171 | `ItemCodeYPos` |
| `Key` | `I` | W | 171 | `Key` |
| `KeyboardMode` | `I` | R | 172 | `KeyboardMode` |
| `LabelFormat` | `I` | RW | 172 | `LabelFormat` |
| `LabelLength` | `I` | RW | 173 | `LabelLength` |
| `LabelNumber` | `I` | R | 173 | `LabelNumber` |
| `LabelNumberXPos` | `I` | RW | 173 | `LabelNumberXPos` |
| `LabelNumberYPos` | `I` | RW | 173 | `LabelNumberYPos` |
| `LabelTitle` | `S` | RW | 174 | `LabelTitle` |
| `LateCollision` | `I` | R | 174 | `LateCollision` |
| `LDBaudRate` | `I` | RW | 174 | `LDBaudRate` |
| `LDBroadcast` | `L` | RW | 174 | `LDBroadcast` |
| `LDBroadcastPause` | `I` | RW | 174 | `LDBroadcastPause` |
| `LDComNumber` | `I` | RW | 175 | `LDComNumber` |
| `LDCount` | `I` | R | 175 | `LDCount` |
| `LDIndex` | `I` | RW | 175 | `LDIndex` |
| `LDInterface` | `I` | RW | 175 | `LDInterface` |
| `LDLocalPort` | `I` | RW | 175 | `LDLocalPort` |
| `LDName` | `S` | RW | 175 | `LDName` |
| `LDNumber` | `I` | RW | 176 | `LDNumber` |
| `LDRemoteHost` | `S` | RW | 176 | `LDRemoteHost` |
| `LDRemotePort` | `I` | RW | 176 | `LDRemotePort` |
| `LDSynchronize` | `L` | RW | 176 | `LDSynchronize` |
| `LDTimeout` | `I` | RW | 176 | `LDTimeout` |
| `LDTimeoutUDP` | `I` | RW | 176 | `LDTimeoutUDP` |
| `LineData` | `S` | W | 177 | `LineData` |
| `LineNumber` | `I` | W | 177 | `LineNumber` |
| `LocalPort` | `I` | RW | 177 | `LocalPort` |
| `LockKeyboardON` | `L` | RW | 177 | `LockKeyboardON` |
| `ManufacturedDataXPos` | `I` | RW | 178 | имя не найдено |
| `ManufacturedDataYPos` | `I` | RW | 178 | имя не найдено |
| `ManufacturedDate` | `D` | RW¹ | 177 | `ManufacturedDate` |
| `MessageNumber` | `I` | RW | 178 | `MessageNumber` |
| `MessagesCount` | `I` | R | 178 | `MessagesCount` |
| `MessageString` | `S` | RW | 178 | `MessageString` |
| `MessageXPos` | `I` | RW | 179 | `MessageXPos` |
| `MessageYPos` | `I` | RW | 179 | `MessageYPos` |
| `Mode` | `I` | R | 179 | `Mode` |
| `NameFirst` | `S` | RW | 180 | `NameFirst` |
| `NameSecond` | `S` | RW | 180 | `NameSecond` |
| `NettoXPos` | `I` | RW | 180 | `NettoXPos` |
| `NettoYPos` | `I` | RW | 180 | `NettoYPos` |
| `NewPassword` | `I` | W | 180 | `NewPassword` |
| `Output` | `S` | R | 181 | `Output` |
| `PackagingON` | `L` | RW | 181 | `PackagingON` |
| `Password` | `I` | RW | 181 | `Password` |
| `Password2` | `S` | W | 181 | `Password2` |
| `Picture1Length` | `I` | RW | 181 | `Picture1Length` |
| `Picture1Width` | `I` | RW | 181 | `Picture1Width` |
| `Picture1XPos` | `I` | RW | 182 | `Picture1XPos` |
| `Picture1YPos` | `I` | RW | 182 | `Picture1YPos` |
| `Picture2Length` | `I` | RW | 182 | `Picture2Length` |
| `Picture2Width` | `I` | RW | 182 | `Picture2Width` |
| `Picture2XPos` | `I` | RW | 182 | `Picture2XPos` |
| `Picture2YPos` | `I` | RW | 183 | `Picture2YPos` |
| `Picture3Length` | `I` | RW | 183 | `Picture3Length` |
| `Picture3Width` | `I` | RW | 183 | `Picture3Width` |
| `Picture3XPos` | `I` | RW | 183 | `Picture3XPos` |
| `Picture3YPos` | `I` | RW | 183 | `Picture3YPos` |
| `Picture4Length` | `I` | RW | 184 | `Picture4Length` |
| `Picture4Width` | `I` | RW | 184 | `Picture4Width` |
| `Picture4XPos` | `I` | RW | 184 | `Picture4XPos` |
| `Picture4YPos` | `I` | RW | 184 | `Picture4YPos` |
| `PictureNumber` | `I` | RW | 185 | `PictureNumber` |
| `PLUAccess` | `I` | RW | 185 | `PLUAccess` |
| `PLUCount` | `I` | R | 185 | `PLUCount` |
| `PLUNumber` | `I` | RW | 185 | `PLUNumber` |
| `PLUNumberXPos` | `I` | RW | 186 | `PLUNumberXPos` |
| `PLUNumberYPos` | `I` | RW | 186 | `PLUNumberYPos` |
| `PointPosition` | `I` | RW | 186 | `PointPosition` |
| `PortNumber` | `I` | RW | 186 | `PortNumber` |
| `PrefixBCPieceGoods` | `I` | RW | 186 | `PrefixBCPieceGoods` |
| `PrefixBCTotalLabel` | `I` | RW | 187 | `PrefixBCTotalLabel` |
| `PrefixBCType` | `I` | RW | 187 | `PrefixBCType` |
| `PrefixBCWeightGoods` | `I` | RW | 187 | `PrefixBCWeightGoods` |
| `Price` | `C` | RW | 187 | `Price` |
| `PriceXPos` | `I` | RW | 188 | `PriceXPos` |
| `PriceYPos` | `I` | RW | 188 | `PriceYPos` |
| `PrintableFields` | `I` | RW | 188 | `PrintableFields` |
| `PrintContinuousRibbonON` | `L` | RW | 188 | `PrintContinuousRibbonON` |
| `PrinterMode` | `I` | R | 189 | `PrinterMode` |
| `PrintMode` | `I` | RW | 189 | `PrintMode` |
| `PrintOffset` | `I` | RW | 189 | `PrintOffset` |
| `PrintONPLUSelectionProp` | `L` | RW | 190 | `PrintONPLUSelectionProp` |
| `PrintPPlusON` | `L` | RW | 190 | `PrintPPlusON` |
| `Quantity` | `I` | RW | 190 | `Quantity` |
| `QuickLoadON` | `L` | W | 190 | `QuickLoadON` |
| `ReclameString` | `S` | RW | 190 | `ReclameString` |
| `RecordKeepingON` | `L` | RW | 191 | `RecordKeepingON` |
| `RectBottomPos` | `I` | RW | 191 | `RectBottomPos` |
| `RectLeftPos` | `I` | RW | 191 | `RectLeftPos` |
| `RectRightPos` | `I` | RW | 191 | `RectRightPos` |
| `RectUpPos` | `I` | RW | 192 | `RectUpPos` |
| `RemoteHost` | `S` | RW | 192 | `RemoteHost` |
| `RemotePort` | `I` | RW | 192 | `RemotePort` |
| `ReportType` | `I` | RW | 192 | `ReportType` |
| `ResetPLUafterPrintON` | `L` | RW | 192 | `ResetPLUafterPrintON` |
| `ResetPLUbyTimerProp` | `I` | RW | 193 | `ResetPLUbyTimerProp` |
| `ResultCode` | `I` | R | 193 | `ResultCode` |
| `ResultCodeDescription` | `S` | R | 195 | `ResultCodeDescription` |
| `ROSTEST` | `S` | RW | 195 | `ROSTEST` |
| `ScalesNumber` | `I` | RW | 196 | `ScalesNumber` |
| `ScalesNumberXPos` | `I` | RW | 196 | `ScalesNumberXPos` |
| `ScalesNumberYPos` | `I` | RW | 196 | `ScalesNumberYPos` |
| `SerialNumberProp` | `I` | R | 196 | `SerialNumberProp` |
| `ShelfLife` | `I` | RW | 196 | `ShelfLife` |
| `ShelfLifeXPos` | `I` | RW | 197 | `ShelfLifeXPos` |
| `ShelfLifeYPos` | `I` | RW | 197 | `ShelfLifeYPos` |
| `ShopName` | `S` | RW | 197 | `ShopName` |
| `ShopNameXPos` | `I` | RW | 197 | `ShopNameXPos` |
| `ShopNameYPos` | `I` | RW | 197 | `ShopNameYPos` |
| `SoundON` | `L` | RW | 198 | `SoundON` |
| `sSalesCount` | `I` | R | 198 | `sSalesCount` |
| `sSum` | `C` | R | 198 | `sSum` |
| `StaticText1XPos` | `I` | RW | 198 | `StaticText1XPos` |
| `StaticText1YPos` | `I` | RW | 198 | `StaticText1YPos` |
| `StaticText2XPos` | `I` | RW | 199 | `StaticText2XPos` |
| `StaticText2YPos` | `I` | RW | 199 | `StaticText2YPos` |
| `StaticText3XPos` | `I` | RW | 199 | `StaticText3XPos` |
| `StaticText3YPos` | `I` | RW | 199 | `StaticText3YPos` |
| `StaticText4XPos` | `I` | RW | 199 | `StaticText4XPos` |
| `StaticText4YPos` | `I` | RW | 200 | `StaticText4YPos` |
| `StaticText5XPos` | `I` | RW | 200 | `StaticText5XPos` |
| `StaticText5YPos` | `I` | RW | 200 | `StaticText5YPos` |
| `StaticTextProp` | `S` | RW | 200 | `StaticTextProp` |
| `StringNumber` | `I` | W | 201 | `StringNumber` |
| `StringsCountInMessage` | `I` | R | 201 | `StringsCountInMessage` |
| `StringsCountInName` | `I` | RW | 201 | `StringsCountInName` |
| `SuccessCommCount` | `I` | R | 201 | `SuccessCommCount` |
| `SumCountXPos` | `I` | RW | 201 | `SumCountXPos` |
| `SumCountYPos` | `I` | RW | 202 | `SumCountYPos` |
| `sWeight` | `I` | R | 202 | `sWeight` |
| `SymbolData` | `S` | W | 202 | `SymbolData` |
| `SymbolNumber` | `I` | W | 202 | `SymbolNumber` |
| `SymbolSize` | `I` | W | 203 | `SymbolSize` |
| `Synchronize` | `L` | RW | 203 | `Synchronize` |
| `Tare` | `F` | RW | 203 | `Tare` |
| `TareXPos` | `I` | RW | 203 | `TareXPos` |
| `TareYPos` | `I` | RW | 204 | `TareYPos` |
| `Time` | `T` | RW | 204 | `Time` |
| `TimeFormat` | `I` | RW | 204 | `TimeFormat` |
| `TimeOut` | `I` | RW | 204 | `TimeOut` |
| `TimeoutUDP` | `I` | RW | 204 | `TimeoutUDP` |
| `TimeXPos` | `I` | RW | 205 | `TimeXPos` |
| `TimeYPos` | `I` | RW | 205 | `TimeYPos` |
| `TotalLabelTitle` | `S` | RW | 205 | `TotalLabelTitle` |
| `TotalSalesCount` | `I` | R | 205 | `TotalSalesCount` |
| `TotalSum` | `C` | R | 205 | `TotalSum` |
| `TotalSumAllPLU` | `C` | R | 206 | `TotalSumAllPLU` |
| `TotalSumPieceGoods` | `C` | R | 206 | `TotalSumPieceGoods` |
| `TotalSumWeightGoods` | `C` | R | 206 | `TotalSumWeightGoods` |
| `TotalWeight` | `W` | R | 206 | `TotalWeight` |
| `TurnPrintON` | `L` | RW | 206 | `TurnPrintON` |
| `UCodePage` | `I` | R | 206 | `UCodePage` |
| `UDescription` | `S` | R | 207 | `UDescription` |
| `UmajorProtocolVersion` | `I` | R | 207 | `UMajorProtocolVersion` |
| `UmajorType` | `I` | R | 207 | `UMajorType` |
| `UminorProtocolVersion` | `I` | R | 207 | `UMinorProtocolVersion` |
| `UminorType` | `I` | R | 207 | `UMinorType` |
| `Umodel` | `I` | R | 208 | `UModel` |
| `UseEAN5Prop` | `I` | RW | 208 | `UseEAN5Prop` |
| `UseGroupCodeAsProp` | `I` | RW | 208 | `UseGroupCodeAsProp` |
| `VersionLP` | `S` | R | 208 | `VersionLP` |
| `Weight` | `F` | RW | 208 | `Weight` |
| `WeightDeviceMode` | `I` | R | 209 | `WeightDeviceMode` |
| `WeightLimit` | `I` | R | 209 | `WeightLimit` |
| `WeightXPos` | `I` | RW | 209 | `WeightXPos` |
| `WeightYPos` | `I` | RW | 209 | `WeightYPos` |
| `WritingPLUON` | `L` | RW | 210 | `WritingPLUON` |

¹ Для `ManufacturedDate` доступ указан по описанию свойства на с. 177;
в сводной таблице значение доступа отсутствует.

## Дополнительные имена установленной DLL

Эти имена отсутствуют в соответствующей таблице руководства 1.11.
Возможности, сигнатуры и применимость потребуют отдельной проверки.
Ниже приведено наблюдение на стенде для 1.1.8.550.

**Методы (17):** `ClearTransactions`, `EnterGraduationMode`, `EnterSystemMenuMode`, `GetAvaibleFonts`, `GetLicense`, `GetPictureCoords`, `GetTransaction`, `GetTransactionsCount`, `GetUnderwinderMode`, `PrintCopy`, `PrintImage`, `SetImageParams`, `SetLanguage`, `SetLicense`, `SetPhysicalAddress`, `SetPictureCoords`, `SetUnderwinderMode`.

`GetPictureCoords` и `SetPictureCoords` проверены через SDK на DLL и эмуляторе:
`read_label_image_position()` и `write_label_image_position()`.

**Свойства (17):** `DisplayType`, `Image`, `Language`, `License`, `ManufacturedDateXPos`, `ManufacturedDateYPos`, `PhysicalAddress`, `TransactionNumber`, `TransactionsCount`, `TransAmount`, `TransBrutto`, `TransDate`, `TransIDString`, `TransNetto`, `TransPLUNumber`, `TransTime`, `UnderwinderMode`.
