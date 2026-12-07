# Практическое руководство

Типизированный Python SDK для весов ШТРИХ-ПРИНТ: идентификация, статус, чтение
фиксированной массы, запись и чтение ПЛУ и строк сообщений, загрузка
с проверочным чтением, взвешивание, фасовка и итоги продаж.

Сначала [установите SDK и выберите подключение](getting-started.md).
Все методы перечислены в [справочнике API](api.md); ограничения по моделям
и транспортам — в [матрицах покрытия](architecture.md).

## Пример

Пример рассчитан на свежий [стенд с эмулятором](getting-started.md):
он записывает ПЛУ № 1.

```python
from shtrih_print_sdk import ExtendedPlu, ScaleClient, UdpConfig

config = UdpConfig(host="127.0.0.1", port=1111, admin_password="0030")
with ScaleClient(config) as scale:
    print(scale.identify().name)
    print(scale.read_status().plu_capacity)
    print(scale.read_weight())  # целые граммы
    result = scale.upload_catalog(
        [
            ExtendedPlu(number=1, item_code=1234, name="Яблоки", price_minor=12990),
        ]
    )
    for entry in result.entries:
        print(entry.plu_number, entry.status, entry.error)
```

`price_minor` задаётся в минимальных денежных единицах; положение десятичной
точки доступно как `read_status().decimal_places`. При сбое часов (`165`)
текущие дата и время равны `None`; при ошибке структуры базы (`168`) равны
`None` поля вместимости. Остальные данные статуса доступны.

Для обычного ПЛУ используйте `BasicPlu`, `write_plu` и `read_plu`;
для расширенного — `ExtendedPlu`,
`write_extended_plu` и `read_extended_plu`. Поле `group_code_or_date` зависит
от настройки весов; дата изготовления кодируется как `PluDate(...).packed`.
Для обновления расширенных ПЛУ используйте расширенное чтение и запись:
обычная запись `50h` на эмуляторе сбрасывает расширенные поля, включая тип
товара и дату реализации. Обычное чтение этих полей не показывает.
При чтении имён убирается правое заполнение пробелами и NUL. Вместимость базы
и допустимую тару проверяют весы.

`upload_catalog` проверяет формат всех записей до отправки и останавливается после
первой записи или блока с ошибкой. `all_verified` означает совпадение всех записей
при чтении. Результат отдельно отмечает записанные, но не проверенные
записи (`acknowledged`), неизвестный исход (`unknown`), пропущенный устройством
хвост блока (`skipped`) и записи, не отправленные клиентом (`not_sent`).
При потере подтверждения одиночной записи SDK поднимает `OutcomeUnknownError`
и закрывает сеанс. Для сверки прочитайте запись из нового сеанса с новым
локальным портом. Изменения автоматически не повторяются.

## Строки сообщений

Пример предполагает, что на весах уже настроена раскладка памяти с сообщениями.
Для чистого эмулятора можно сначала выбрать раскладку `1`: она поддерживает
4000 сообщений по четыре строки. Этот шаг предназначен для пустого стенда:
если запускали пример загрузки ПЛУ выше, перезапустите эмулятор без базы.

```python
from shtrih_print_sdk import ScaleClient, UdpConfig

with ScaleClient(UdpConfig(host="127.0.0.1")) as scale:
    if scale.read_message_capacity() == 0:
        scale.write_db_structure(1)
    assert scale.read_message_line_count() >= 2
```

```python
from shtrih_print_sdk import MessageLine, ScaleClient, UdpConfig

with ScaleClient(UdpConfig(host="127.0.0.1")) as scale:
    line = MessageLine(message_number=1, line_number=2, text="Состав: яблоки")
    result = scale.upload_messages([line])
    print(result.all_verified, scale.read_message_line(1, 2).text)
```

Чтение, `write_message_line()` и `upload_messages()` доступны по UDP,
RS‑232C и через Windows-драйвер. Нумерация с 1; текст строки — до 50 байт
в CP1251. Пустая строка очищает содержимое. Вместимость и число строк
зависят от раскладки памяти (`read_status().message_capacity` и
`read_status().lines_per_message`). Например, сохранить сообщение в раскладке
`0` нельзя: в ней нет места для сообщений. SDK не меняет раскладку.

Загрузка отправляет до восьми строк в блоке и возвращает состояние каждой
строки. При отказе внутри блока SDK сверяет записанный префикс, указывает
отклонённую строку и не переходит к следующим блокам. При потере ответа
блок не отправляется повторно.

## Взвешивание и итоги продаж

```python
from shtrih_print_sdk import GoodsType, ScaleClient, UdpConfig

with ScaleClient(UdpConfig(host="127.0.0.1")) as scale:
    scale.set_goods_type(GoodsType.PIECE)
    scale.set_quantity(3)
    scale.set_price(250)
    print(scale.read_weighing().cost_minor)  # 750 в минимальных денежных единицах
```

Для весового товара `read_weighing()` возвращает массу в граммах, для штучного —
количество. При нефиксированной массе (`152`) или переполнении стоимости (`153`)
`cost_minor` равен `None`; количество или масса, цена и код остаются доступны.
`read_weighing_state()` отдельно возвращает тару и признаки весового устройства.
Ноль, тара и выбор ПЛУ используют `special_password`.

`set_prepack(True)` включает фасовку. `read_summator()`, `add_to_summator()`,
`undo_summator()` и `clear_summator()` работают с текущим сумматором.
Добавление из SDK не записывает продажу. Для отчётного периода используйте
`read_plu_sales_totals()` и `read_sales_totals()`. `clear_sales_totals()`
запрашивает обнуление; состояние очистки доступно через `read_mode()`.

## Печать, шаблоны и штрихкоды

`read_printer_status()` показывает наличие бумаги, отпечатанной этикетки,
позиционирование и состояние головки. Для промотки используйте `feed_label()`.
SDK печатает обычные, итоговые и тестовые этикетки, общий отчёт по продажам или
отчёт по ПЛУ. `PrintResult.partial` соответствует коду `9`: этикетка считается
напечатанной. Обычная печать по команде SDK не записывает продажу.

На свежем эмуляторе с заданной массой 1250 г:

```python
from shtrih_print_sdk import GoodsType, ScaleClient, UdpConfig

with ScaleClient(UdpConfig(host="127.0.0.1")) as scale:
    scale.set_goods_type(GoodsType.WEIGHT)
    scale.set_price(800)
    receipt = scale.print_label()
    print(receipt.result_code, receipt.amount, receipt.cost_minor)  # 0 1250 1000
    if receipt.partial:
        print("Этикетка напечатана с предупреждением")
```

Для наблюдения за видом этикетки установите дополнительную опцию `labels`
[эмулятора](https://pypi.org/project/shtrih-print-emulator/1.0.2/) и
запустите его с `--labels-dir labels`. Это покажет результат эмулятора;
физическое позиционирование и качество печати зависят от весов и носителя.

Настройки печати доступны через тот же клиент:

```python
from shtrih_print_sdk import PrintableField, ScaleClient, UdpConfig

with ScaleClient(UdpConfig(host="127.0.0.1")) as scale:
    scale.set_printable_fields(PrintableField.DATE | PrintableField.PRICE_AND_COST)
    scale.write_shop_name_line(1, "Магазин")
    scale.set_date_format(0)  # ДД-ММ-ГГ
    scale.set_time_format(1)  # 24 часа
```

Для автопечати задайте порог в граммах через `set_autoprint_threshold()` и
включите режим через `set_print_mode(2)`. Эти параметры и форматы даты и
времени читаются через `read_status()`. Тип носителя и режим датчика доступны
через `read_print_stock()` / `set_print_stock()` и
`read_label_sensor_mode()` / `set_label_sensor_mode()`.

`read_label_layout()` читает базовые координаты форматов `0`–`14`;
`write_label_layout()` записывает только пользовательские `10`–`14`. Пример
создаёт формат `10` на основе встроенного формата:

```python
from dataclasses import replace

from shtrih_print_sdk import LabelElement, LabelPosition, ScaleClient, UdpConfig

with ScaleClient(UdpConfig(host="127.0.0.1")) as scale:
    layout = scale.read_label_layout(0)
    positions = dict(layout.positions)
    positions[LabelElement.BARCODE] = LabelPosition(x_mm=4, y_mm=6)
    scale.write_label_layout(
        replace(
            layout,
            format_number=10,
            length_mm=45,
            positions=positions,
            barcode_height_mm=8,
        )
    )
    scale.set_label_format(10)
```

Для EAN‑13 доступны выбор структуры, типа префикса, весового, штучного и
итогового префиксов, а также номера предприятия и префикса GS1.
`set_ean5_mode()` управляет дополнением EAN‑5.

`read_extra_label_layout()` и `write_extra_label_layout()` работают с дополнительными
координатами, включая пять пользовательских надписей, и проверочной линией
штрихкода. `read_label_fonts()`, `write_label_fonts()` и
`read_available_label_fonts()` работают со шрифтами. Как и для базовой геометрии,
запись координат и шрифтов доступна для форматов `10`–`14`. Сами надписи общие
для всех форматов: `write_label_text(1, "Состав: яблоки")` записывает первую
надпись; предел — 30 байт CP1251 на слот.

`upload_label_image(number, size, pixels)` загружает изображение в слот `1`–`4`.
Передайте размер `LabelImageSize` в миллиметрах и готовые монохромные строки:
8 пикселей на миллиметр, старший бит первым, `1` — чёрный. Предел — 400 байт.
Загрузку подтверждают ответы на все блоки; прочитать обратно можно только размер
и собственные координаты, без пикселей. Координаты `(0, 0)` отменяют переопределение
позиции из шаблона. Для печати включите соответствующий бит в `ExtendedPlu.image_mask`.
Если Windows-кодировка не позволяет передать блок через COM побайтно, SDK
отклоняет загрузку до записи первого блока.

В `DrvLP.dll` 1.1.8.550 третий байт положения ШК вычисляется из координаты
Y и свойства `BCHeight`. SDK проверяет результат чтением; если сочетание
координаты и высоты нельзя передать через драйвер без искажения, запись
отклоняется до отправки. Такие шаблоны записывайте в явном прямом режиме.

## RS‑232C и синхронный UDP

Для RS‑232C установите SDK с дополнением `serial` и передайте
`SerialConfig(port="COM3")` на Windows или `SerialConfig(port="/dev/ttyUSB0")`
на Linux. По умолчанию: 9600 бод, 8N1, без управления потоком. Через
последовательный порт доступны те же операции со статусом, массой, ПЛУ и сообщениями.
`read_exchange_parameters()` читает скорость и таймаут устройства,
`set_exchange_parameters()` меняет их. После изменения параметров порта,
пароля администратора или восстановления настроек создайте новый `ScaleClient`.

Для UDP задайте `UdpConfig(host="127.0.0.1", synchronize=True)`. Синхронизация
применяется к установке нуля и тары, выбору ПЛУ, печати, изменению сумматора
и обнулению итогов. Чтение статуса, массы и ПЛУ использует обычные кадры UDP, как
предписывает протокол.

В этих режимах `recovery_attempts` ограничивает число запросов сохранённого
ответа. Изменяющая команда не посылается повторно. Невосстановимый ответ
на запись даёт `OutcomeUnknownError`. Если ответ получен, но UDP-клиент
не смог подтвердить готовность весов принять следующую команду, результат
текущей операции сохраняется, а сеанс закрывается. `SessionBusyError`
означает, что перед новой командой обнаружен незавершённый обмен.

## Подключение через Windows-драйвер

Установите и зарегистрируйте 32-битный `AddIn.DrvLP`. В примере выше замените
`UdpConfig(...)` на `DriverConfig(host="127.0.0.1", port=1111, admin_password="0030")`
и импортируйте `DriverConfig` из `shtrih_print_sdk`. SDK запускает локальный
32-битный Windows PowerShell, поэтому Python может быть 64-битным.
`timeout` ограничивает ожидание ответа весов в драйвере, а `bridge_timeout`
отдельно ограничивает ожидание ответа процесса-посредника.

Для COM-порта предусмотрен `DriverSerialConfig(com_number=3, baudrate=9600)`.
Этот путь проверен с подставным мостом; сквозного теста с Windows COM-портом
пока не было.

Драйверная `upload_catalog()` записывает и проверяет ПЛУ по одному.
`upload_catalog_blocks()` принимает расширенные ПЛУ и использует штатные
блоки до шести записей с проверкой принятых записей. Перед операциями с ПЛУ
бэкенд читает настройку группового кода через `GetUseGroupCodeAs`;
прошивка должна поддерживать эту команду. При прямом обмене `01.01.01` можно
передать как дату, но в драйвере она обозначает незаданную дату ПЛУ и читается
как `None` (или `0` для упакованной даты изготовления). Для пустой даты
реализации используйте `expiry_date=None`.

Бэкенд проверен на `DrvLP.dll` 1.1.8.550 с эмулятором 1.0.2 (ШТРИХ-ПРИНТ 4.5).
Поддержка старых прошивок и физического оборудования пока не подтверждена.

## Обслуживание весов

В [матрице протокола](protocol-coverage.md) перечислены все 142 кода:
поиск и удаление ПЛУ, структура каталога, часы и пароль, режимы печати,
горячие клавиши, тексты дисплея и символы валют. Однобайтовые параметры
читаются и записываются через `read_setting(setting)` и
`write_setting(setting, value)`, где `setting` — значение `ScaleSetting`.

`clear_goods_db()` запускает асинхронную очистку товаров и сообщений;
завершение проверяется через `read_mode()`. `write_db_structure()` требует
пустой базы и не очищает данные автоматически.

При смене пароля или параметров порта сначала подготовьте новую
конфигурацию, затем выполните команду. Если подтверждение получено,
текущий клиент закрывается. При неизвестном исходе проверьте связь в
новом сеансе с прежними и изменёнными параметрами, прежде чем решать,
нужна ли повторная запись. `restore_defaults()` относится к параметрам
устройства; это не замена очистке товаров, сообщений и итогов.

Эмулятор хранит валютный курс как масштабированное целое. Для весов,
использующих формат `float32`, в прямом режиме задаётся
`exchange_rate_encoding=ExchangeRateEncoding.FLOAT32`.

## Широковещательная загрузка каталога

```python
from shtrih_print_sdk import ExtendedPlu, UdpConfig, upload_catalog_broadcast

result = upload_catalog_broadcast(
    "192.168.10.0/24",
    [UdpConfig(host="192.168.10.21"), UdpConfig(host="192.168.10.22")],
    [ExtendedPlu(number=1, item_code=1234, name="Яблоки", price_minor=12990)],
)
print(result.all_verified)
for target in result.targets:
    print(target.host, target.counts, target.enable_error, target.finish_error)
    for entry in target.catalog.entries:
        print(entry.plu_number, entry.status)
```

Укажите фактическую IPv4-подсеть весов. У всех целей должен совпадать удалённый
UDP-порт; синхронизация должна быть выключена. Если одна из целей не подтвердила
готовность, данные каталога не отправляются. Используйте сеть, в которой других
весов с включённым приёмом нет: широковещательный пакет адресуется всей подсети.

`counts` показывает число принятых и успешно обработанных **пакетов** на
конкретных весах. Один пакет может содержать до шести расширенных ПЛУ.
`all_verified` требует совпадения обоих счётчиков с числом запланированных
пакетов и успешного чтения всех записей. При потере ответа об отключении
приёма `finish_error` сохраняет ошибку, а счётчики остаются неизвестными.
Широковещательный приём проверен на двух экземплярах эмулятора под Linux.

## Разработка

Требуются Python 3.11+ и `uv`. `shtrih-print-emulator` устанавливается в
группу разработки для интеграционных тестов.

```shell
uv sync --locked
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked ty check
uv run --locked python -m unittest discover -s tests -v
uv build --no-sources
```

Для запуска дополнительных тестов на Windows-стенде с установленным драйвером:

```powershell
$env:SHTRIH_TEST_DRIVER = "1"
uv run --locked python -m unittest discover -s tests -v
```

Обычная матрица CI Linux/Windows запускается без официального драйвера.
