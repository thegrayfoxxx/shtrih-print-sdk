# ШТРИХ-ПРИНТ Python SDK

`shtrih-print-sdk` — типизированный Python SDK для весов ШТРИХ-ПРИНТ.
Он читает состояние и массу, загружает ПЛУ и сообщения с проверкой записи,
управляет печатью и шаблонами этикеток, настройками весов и итогами продаж.

## Установка

Требуется Python 3.11 или новее.

```shell
python -m pip install shtrih-print-sdk
```

Для прямого обмена по RS‑232C установите дополнение `serial`:

```shell
python -m pip install "shtrih-print-sdk[serial]"
```

## Первый запуск

Для прогона без оборудования установите и запустите
[эмулятор 1.0.2](https://pypi.org/project/shtrih-print-emulator/1.0.2/):

```shell
python -m pip install shtrih-print-emulator==1.0.2
shtrih-print-emulator --host 127.0.0.1 --port 1111 --mass 1250
```

В другом терминале того же окружения:

```python
from shtrih_print_sdk import ScaleClient, UdpConfig

with ScaleClient(UdpConfig(host="127.0.0.1")) as scale:
    print(scale.identify().name)
    print(scale.read_status().plu_capacity)
    print(scale.read_weight())  # 1250 г на эмуляторе
```

## Подключение

| Конфигурация | Назначение |
|---|---|
| `UdpConfig(host="192.0.2.10", port=1111)` | Прямой IPv4 UDP; подставьте IP-адрес и порт своих весов. |
| `SerialConfig(port="COM3", baudrate=9600)` | Прямой RS‑232C; требуется дополнение `serial`. |
| `DriverConfig(host="192.0.2.10", port=1111)` | Ethernet через установленный 32-битный Windows-драйвер `AddIn.DrvLP`. |
| `DriverSerialConfig(com_number=3, baudrate=9600)` | RS‑232C через тот же Windows-драйвер. |

Способ подключения выбирается явно. Для фирменного компонента Python
может быть 64-битным: SDK запускает 32-битный Windows PowerShell.
Драйвер в дистрибутив не входит и устанавливается отдельно.

## Загрузка ПЛУ

Пример записывает ПЛУ № 1; выполняйте его на чистом эмуляторе или
используйте выделенный тестовый номер.

```python
from shtrih_print_sdk import ExtendedPlu, ScaleClient, UdpConfig

with ScaleClient(UdpConfig(host="127.0.0.1")) as scale:
    result = scale.upload_catalog(
        [
            ExtendedPlu(number=1, item_code=1234, name="Яблоки", price_minor=12990),
        ]
    )
    for entry in result.entries:
        print(entry.plu_number, entry.status, entry.error)
```

Цена задаётся в минимальных денежных единицах, масса — в граммах.
`all_verified` означает совпадение всех записей при проверочном чтении.
Если ответ на изменяющую команду потерян, SDK не отправляет её повторно.
При `OutcomeUnknownError` проверьте состояние устройства в новом сеансе.

## Документация и совместимость

- [Исходный код SDK на GitHub](https://github.com/thegrayfoxxx/shtrih-print-sdk)
- [Справочник API](https://github.com/thegrayfoxxx/shtrih-print-sdk/blob/main/docs/api.md)

Полная документация также входит в исходный архив SDK в каталоге `docs/`.

Реализованы 142 уникальных кода прямого протокола 1.6. Интеграционные прогоны
выполнены с эмулятором по UDP и виртуальному RS‑232C, а также через
`DrvLP.dll` 1.1.8.550 по Ethernet. Физические весы и Windows COM-порт пока
не проверены сквозными тестами.

Лицензия SDK — MIT; на компоненты производителя распространяются свои условия.
