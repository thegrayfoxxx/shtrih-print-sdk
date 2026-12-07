# Установка и подключение

Требуется Python 3.11 или новее. Используйте собранный wheel SDK. Если у
вас исходный дистрибутив, выполните `uv build --no-sources` в его корне и
возьмите wheel из `dist/`. Далее команды установки предполагают, что wheel
лежит в текущей папке, а нужное окружение Python уже активировано.

```shell
python -m pip install ./shtrih_print_sdk-1.0.0-py3-none-any.whl
```

Для прямого RS‑232C вместо базовой установки укажите дополнение `serial`:

```shell
python -m pip install "./shtrih_print_sdk-1.0.0-py3-none-any.whl[serial]"
```

## Выбор транспорта

| Конфигурация | Когда использовать | Требования |
|---|---|---|
| `UdpConfig` | Прямой обмен по IPv4 UDP | IP-адрес весов и UDP-порт; Windows или Linux для проверенных сценариев |
| `SerialConfig` | Прямой обмен по RS‑232C | Дополнение `serial`, доступ к порту, настройки порта как на весах |
| `DriverConfig` | Ethernet через фирменный драйвер | Windows и зарегистрированный 32-битный `AddIn.DrvLP` |
| `DriverSerialConfig` | RS‑232C через фирменный драйвер | Windows, зарегистрированный драйвер и номер COM-порта; сквозной прогон этого варианта пока не выполнен |

Для одного клиента выбирается ровно одна конфигурация. При сбое SDK не
переключается на другой транспорт.

## Стенд без весов

На Windows или Linux установите [эмулятор 1.0.2](https://pypi.org/project/shtrih-print-emulator/1.0.2/):

```shell
python -m pip install shtrih-print-emulator==1.0.2
shtrih-print-emulator --host 127.0.0.1 --port 1111 --mass 1250
```

Оставьте процесс запущенным. Без указания базы стенд стартует с новым
каталогом в памяти. В другом терминале проверьте связь:

```python
from shtrih_print_sdk import ScaleClient, UdpConfig

with ScaleClient(UdpConfig(host="127.0.0.1")) as scale:
    identity = scale.identify()
    status = scale.read_status()
    print(identity.name, identity.protocol_major, identity.protocol_minor)
    print(status.firmware_version, status.plu_capacity, status.decimal_places)
    assert scale.read_weight() == 1250
```

На физических весах замените адрес, порт и пароль фактическими, а проверку
массы — чтением показаний. Не переносите в рабочий каталог тестовые номера
ПЛУ из примеров.

## RS‑232C

На Windows имя прямого порта выглядит как `COM3`, на Linux — например,
`/dev/ttyUSB0`. Передайте фактическое имя устройства в `SerialConfig`.
По умолчанию используется 9600 бод, 8 бит, без контроля чётности,
один стоп-бит, без управления потоком. Указанная скорость должна совпадать
с настройкой весов; другой открытый сеанс на этом порту нужно закрыть.

```python
from shtrih_print_sdk import ScaleClient, SerialConfig

with ScaleClient(SerialConfig(port="COM3", baudrate=9600)) as scale:
    print(scale.identify().name, scale.read_exchange_parameters())
```

## Windows-драйвер

Установите фирменный драйвер **для весов ШТРИХ-ПРИНТ**, который регистрирует
COM-класс `AddIn.DrvLP`. Используйте дистрибутив производителя или
авторизованной поддержки вашей модели. Сведения о компоненте и поставщике
есть в [публичной карточке сертификации 1С](https://1c.ru/news/info.jsp?id=24109).
SDK не распространяет установщик и не требует указывать путь к DLL.
Проверенная версия файла — `DrvLP.dll` `1.1.8.550`.

Для проверки регистрации откройте **32-битный Windows PowerShell** и выполните:

```powershell
[Environment]::Is64BitProcess
$device = New-Object -ComObject AddIn.DrvLP
$null = [Runtime.InteropServices.Marshal]::FinalReleaseComObject($device)
```

Первая строка должна вывести `False`; создание объекта должно пройти без
ошибки. SDK сам запускает 32-битный процесс, поэтому прикладной Python
может быть 64-битным. Для проверки через Ethernet запустите эмулятор
в Windows, где запустится драйвер, или укажите доступный ему адрес стенда:

```python
from shtrih_print_sdk import DriverConfig, ScaleClient

with ScaleClient(DriverConfig(host="127.0.0.1", port=1111)) as scale:
    print(scale.identify().name, scale.read_weight())
```

Для последовательного подключения через DLL замените конфигурацию на
`DriverSerialConfig(com_number=3, baudrate=9600)` с номером вашего порта.

## Диагностика

| Симптом | Что проверить |
|---|---|
| Прямой UDP не отвечает | Интерфейс и IP весов, порт назначения, настройки брандмауэра. В начале оставьте `synchronize=False`. `local_port` — порт клиента, `port` — весов. |
| COM-класс не зарегистрирован (`0x80040154`) | Установку 32-битного драйвера и запуск проверки именно в 32-битном Windows PowerShell. |
| Последовательный порт не открывается | Имя/номер порта, доступ текущего пользователя, другие программы, занявшие порт. При ошибках кадров также проверьте скорость и кабель. |
| `read_weight()` возвращает ошибку `152` | В этот момент нет фиксированной массы. Проверьте `read_weighing_state()`; в `read_weighing()` часть полей остаётся доступной. |
| `DeviceError` после команды | Сохраните `operation` и `code` и сверьте их с [матрицей протокола](protocol-coverage.md). Проверяйте режим весов и вместимость каталога. |
| `OutcomeUnknownError` при записи | Откройте новый сеанс и проверьте фактическое состояние. Повторять запись или печать автоматически нельзя. |

Далее: [примеры работы](guide.md), [настройки конфигураций и методы](api.md),
[поля результатов и ошибки](models.md).
