$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$device = $null
$settings = @{
    plu_access = @('GetPLUAccess', 'SetPLUAccess', 'PLUAccess', $false)
    rotate_print = @('GetTurnPrint', 'SetTurnPrint', 'TurnPrintON', $true)
    print_offset = @('GetPrintOffset', 'SetPrintOffset', 'PrintOffset', $false)
    print_contrast = @('GetBrightness', 'SetBrightness', 'Brightness', $false)
    print_on_add = @('GetPrintPPlusMode', 'SetPrintPPlusMode', 'PrintPPlusON', $true)
    legacy_print_on_selection = @('GetPrintPPlusMode', 'SetPrintPPlusMode', 'PrintPPlusON', $true)
    change_plu_price = @('GetChangePLUPriceMode', 'SetChangePLUPriceMode', 'ChangePLUPriceON', $true)
    save_plu_price = @('GetWritingPLUMode', 'SetWritingPLUMode', 'WritingPLUON', $true)
    reset_plu_after_print = @('GetResetPLUAfterPrintMode', 'SetResetPLUAfterPrintMode', 'ResetPLUafterPrintON', $true)
    record_plu_sales = @('GetRecordKeepingMode', 'SetRecordKeepingMode', 'RecordKeepingON', $true)
    forbid_free_price = @('GetFreePriceMode', 'SetFreePriceMode', 'FreePriceON', $true)
    print_on_plu_selection = @('GetPrintONPLUSelection', 'SetPrintONPLUSelection', 'PrintONPLUSelectionProp', $true)
    group_code_as_manufacture_date = @('GetUseGroupCodeAs', 'SetUseGroupCodeAs', 'UseGroupCodeAsProp', $false)
    reset_plu_timeout = @('GetResetPLUbyTimer', 'SetResetPLUbyTimer', 'ResetPLUbyTimerProp', $false)
}

function Get-Fields($names) {
    $values = @{}
    foreach ($name in $names) {
        $value = $device.$name
        if ($value -is [DateTime]) {
            $value = $value.ToString('yyyy-MM-ddTHH:mm:ss', [Globalization.CultureInfo]::InvariantCulture)
        }
        $values[$name] = $value
    }
    return $values
}

function Invoke-DeviceWrite($command) {
    $script:mutationStarted = $true
    & $command
}

function ConvertTo-DriverByteString([byte[]]$data) {
    # DrvLP converts WideString to the Windows ANSI code page before sending.
    $encoding = [Text.Encoding]::Default
    $text = $encoding.GetString($data)
    if ($text.Length -ne $data.Length -or
        [BitConverter]::ToString($encoding.GetBytes($text)) -ne [BitConverter]::ToString($data)) {
        throw 'Data cannot be passed byte-for-byte through the Windows ANSI code page'
    }
    return $text
}

function Set-PluFields($request, $extended) {
    $item = $request.record
    $device.ItemCode = [int]$item.item_code
    $device.NameFirst = [string]$item.name
    $device.NameSecond = [string]$item.second_name
    $device.Price = [decimal]$item.price_minor / [decimal][Math]::Pow(10, $device.DriverPointPosition)
    $device.Tare = [double]$item.tare_grams / 1000
    $device.ShelfLife = [int]$item.shelf_life_days
    $device.MessageNumber = [int]$item.message_number
    $device.ROSTEST = [string]$item.rostest
    $group = [int]$item.group_code_or_date
    if ($device.UseGroupCodeAsProp -eq 1) {
        $manufactured = [DateTime]::new(2001, 1, 1)
        if ($group -ne 0) {
            $manufactured = [DateTime]::new(
                (2000 + ($group -band 127)), (($group -shr 7) -band 15), ($group -shr 11)
            )
            if ($manufactured -eq [DateTime]::new(2001, 1, 1)) {
                throw 'The driver reserves manufacture date 01.01.01 to mean no date'
            }
        }
        $device.ManufacturedDate = $manufactured
    } else {
        $device.GroupCode = $group
    }
    if ($extended) {
        $device.PictureNumber = [int]$item.image_mask
        $device.LabelFormat = [int]$item.label_format
        $device.BCFormat = [int]$item.barcode_format
        $device.PrefixBCType = [int]$item.prefix_type
        $device.GoodsType = [int][bool]$item.piece_goods
        $expiry = $item.expiry_date
        if ($null -eq $expiry) {
            $device.ExpiryDate = [DateTime]::new(2001, 1, 1)
        } else {
            $device.ExpiryDate = [DateTime]::new(
                (2000 + [int]$expiry.year), [int]$expiry.month, [int]$expiry.day
            )
        }
    } else {
        # DrvLP 1.1.8.550 can carry over the priority byte into the basic price.
        $device.LabelFormat = 0
        $device.BCFormat = 0
        $device.PrefixBCType = 0
        $device.GoodsType = 0
        $device.PictureNumber = [int]$item.image_number
    }
}

function Invoke-PluOperation($request) {
    $extended = $request.operation -in @('read_extended_plu','write_extended_plu')
    $writing = $request.operation -in @('write_plu','write_extended_plu')
    $code = $device.GetUseGroupCodeAs()
    if ($code -ne 0) {
        return @{code = [int]$code; description = [string]$device.ResultCodeDescription; before_write = $true}
    }
    $names = @()
    if ($writing) {
        $device.PLUNumber = [int]$request.record.number
        Set-PluFields $request $extended
        $script:mutationStarted = $true
        if ($extended) { $code = $device.SetPLUDataEx() }
        else { $code = $device.SetPLUData() }
    } else {
        $device.PLUNumber = [int]$request.number
        if ($extended) { $code = $device.GetPLUDataEx() }
        else { $code = $device.GetPLUData() }
        $names = @(
            'ItemCode','NameFirst','NameSecond','Price','Tare','ShelfLife','MessageNumber',
            'ROSTEST','GroupCode','ManufacturedDate','UseGroupCodeAsProp','PictureNumber','DriverPointPosition'
        )
        if ($extended) {
            $names += @('LabelFormat','BCFormat','PrefixBCType','GoodsType','ExpiryDate')
        }
    }
    $reply = @{code = [int]$code}
    if ($code -eq 0) { $reply.values = Get-Fields $names }
    else { $reply.description = [string]$device.ResultCodeDescription }
    return $reply
}

function Set-MessageFields($line) {
    $device.MessageNumber = [int]$line.message_number
    $device.StringNumber = [int]$line.line_number
    $device.MessageString = [string]$line.text
}

function Write-MessageBlock($lines) {
    $code = $device.ClearMessageBlock()
    if ($code -eq 0) {
        foreach ($line in $lines) {
            Set-MessageFields $line
            $code = $device.AddMessageToBlock()
            if ($code -ne 0) { break }
        }
    }
    if ($code -ne 0) {
        return @{code = [int]$code; fault = [string]$device.ResultCodeDescription; before_write = $true}
    }
    $script:mutationStarted = $true
    $code = $device.SetMessageBlockData()
    $reply = @{code = [int]$code}
    if ($code -eq 0) {
        $reply.values = @{}
    } else {
        $reply.description = [string]$device.ResultCodeDescription
        $reply.wire_response = [string]$device.Output
    }
    return $reply
}

function Write-PluBlock($records) {
    $code = $device.GetUseGroupCodeAs()
    if ($code -eq 0) { $code = $device.ClearBlock() }
    if ($code -eq 0) {
        foreach ($record in $records) {
            $device.PLUNumber = [int]$record.number
            Set-PluFields @{record = $record} $true
            $code = $device.AddPLUToBlock()
            if ($code -ne 0) { break }
        }
    }
    if ($code -ne 0) {
        return @{code = [int]$code; fault = [string]$device.ResultCodeDescription; before_write = $true}
    }
    $script:mutationStarted = $true
    $code = $device.SetPLUBlockData()
    if ($code -eq 0) { return @{code = 0; values = @{}} }
    return @{code = [int]$code; description = [string]$device.ResultCodeDescription; wire_response = [string]$device.Output}
}

function Set-LabelGeometry($layout, $barcodeHeight) {
    $device.LabelLength = [int]$layout[0]
    $fields = @(
        'GoodsName','ShopName','Date','Time','ShelfLife','Weight','Tare','Price',
        'LabelNumber','ScalesNumber','GroupCode','Message','Cost','BC',
        'InscrPackage','InscrShelfLife','InscrWeight','InscrPrice','InscrCost',
        'Picture1','Picture2','FrameStart','FrameEnd','PLUNumber','ItemCode','SumCount'
    )
    $index = 1
    foreach ($field in $fields) {
        $x = [int]$layout[$index]
        $y = [int]$layout[$index + 1]
        $index += 2
        switch ($field) {
            'FrameStart' { $device.RectLeftPos = $x; $device.RectUpPos = $y }
            'FrameEnd' { $device.RectRightPos = $x; $device.RectBottomPos = $y }
            default {
                $xProperty = $field + 'XPos'
                $yProperty = $field + 'YPos'
                $device.$xProperty = $x
                $device.$yProperty = $y
            }
        }
        if ($field -eq 'BC') {
            $device.BCHeight = [int]$barcodeHeight
            $index++
        }
    }
}

function Invoke-ScaleOperation($request) {
    $names = @()
    switch ($request.operation) {
        'upload_catalog_block' { return Write-PluBlock $request.records }
        'read_setting' {
            $getter = $settings[$request.setting][0]
            $code = $device.$getter()
            $names = @('Output')
        }
        'write_setting' {
            $setting = $settings[$request.setting]
            $setter = $setting[1]
            $property = $setting[2]
            if ($request.setting -eq 'print_offset') {
                # DrvLP 1.1.8.550 maps its 0..7 adjustment to wire codes 8..1.
                $device.PrintOffset = 8 - [int]$request.value
            } elseif ($request.setting -eq 'forbid_free_price') {
                # FreePriceON describes permission, while 89h uses 1 for prohibition.
                $device.FreePriceON = -not [bool]$request.value
            } elseif ($setting[3]) {
                $device.$property = [bool]$request.value
            } else {
                $device.$property = [int]$request.value
            }
            $code = Invoke-DeviceWrite { $device.$setter() }
        }
        'open' {
            if ([Environment]::Is64BitProcess) { throw 'AddIn.DrvLP requires an x86 process' }
            $script:device = New-Object -ComObject AddIn.DrvLP
            if ($null -ne $request.com_number) {
                $device.DeviceInterface = 0
                $device.ComNumber = [int]$request.com_number
                $device.PortNumber = 0
                $device.BaudRate = [int]$request.baud_code
                $device.TimeOut = [int]$request.timeout_ms
            } else {
                $device.DeviceInterface = 1
                $device.RemoteHost = [string]$request.host
                $device.RemotePort = [int]$request.port
                $device.LocalPort = [int]$request.local_port
                $device.TimeoutUDP = [int]$request.timeout_ms
            }
            $device.Broadcast = $false
            $device.Synchronize = $false
            $device.Password = [int]$request.password
            $device.Password2 = [string]$request.special_password
            $code = $device.Connect()
        }
        'close' { $code = $device.Disconnect() }
        'beep' { $code = $device.Beep() }
        'enable_broadcast' { $code = Invoke-DeviceWrite { $device.TurnOnBroadCast() } }
        'finish_broadcast' {
            $code = Invoke-DeviceWrite { $device.FinishBroadcast() }
            $names = @('Output')
        }
        'read_exchange_parameters' {
            $device.PortNumber = [int]$request.port
            $code = $device.GetExchangeParam()
            $names = @('BaudRate','TimeOut')
        }
        'set_exchange_parameters' {
            $device.PortNumber = [int]$request.port
            $device.BaudRate = [int]$request.baud_code
            $device.TimeOut = [int]$request.timeout
            $code = Invoke-DeviceWrite { $device.SetExchangeParam() }
        }
        'restore_defaults' { $code = Invoke-DeviceWrite { $device.RestoreParam() } }
        'emulate_key' {
            $device.Key = [int]$request.key
            $code = Invoke-DeviceWrite { $device.KeyEmulation() }
        }
        'set_keyboard_lock' {
            $device.LockKeyboardON = [bool]$request.locked
            $code = Invoke-DeviceWrite { $device.LockKeyboard() }
        }
        'read_label_header' {
            $code = $device.GetLabelTitle()
            $names = @('Output','LabelTitle')
        }
        'write_label_header' {
            $device.LabelTitle = ConvertTo-DriverByteString $request.data
            $code = Invoke-DeviceWrite { $device.SetLabelTitle() }
        }
        'read_total_label_header' {
            $code = $device.GetTotalLabelTitle()
            $names = @('Output','TotalLabelTitle')
        }
        'write_total_label_header' {
            $device.TotalLabelTitle = ConvertTo-DriverByteString $request.data
            $code = Invoke-DeviceWrite { $device.SetTotalLabelTitle() }
        }
        'read_advertisement' {
            $code = $device.GetReclameMessage()
            $names = @('Output','ReclameString')
        }
        'write_advertisement' {
            $device.ReclameString = ConvertTo-DriverByteString $request.data
            $code = Invoke-DeviceWrite { $device.SetReclameMessage() }
        }
        'show_urgent_message' {
            $device.ReclameString = ConvertTo-DriverByteString $request.data
            $code = Invoke-DeviceWrite { $device.ShowMessage1() }
        }
        'read_hotkey' {
            $device.Hotkey = [int]$request.number
            $code = $device.GetHotkeyValue()
            $names = @('HotkeyType','Price','PLUNumber','HotkeyValue','DriverPointPosition','Output')
        }
        'write_hotkey' {
            $device.Hotkey = [int]$request.number
            $device.HotkeyType = [int]$request.function
            switch ([int]$request.function) {
                0 { $device.Price = [decimal]$request.value / [decimal][Math]::Pow(10, $device.DriverPointPosition) }
                1 { $device.PLUNumber = [int]$request.value }
                default { $device.HotkeyValue = [long]$request.value }
            }
            $code = Invoke-DeviceWrite { $device.SetHotkeyValue() }
        }
        'read_function_keys' {
            $code = $device.GetFunctionKeys()
            $names = @('FuncKeyValue')
        }
        'write_function_keys' {
            $device.FuncKeyValue = [int]$request.value
            $code = Invoke-DeviceWrite { $device.SetFunctionKeys() }
        }
        'upload_display_currency_symbol' {
            $device.SymbolNumber = [int]$request.symbol_number
            $device.SymbolSize = [int]$request.size
            $device.SymbolData = ConvertTo-DriverByteString $request.data
            $code = Invoke-DeviceWrite { $device.LoadDisplaySymbol() }
        }
        'upload_print_currency_symbol' {
            $device.SymbolNumber = [int]$request.symbol_number
            $device.SymbolSize = [int]$request.size
            $device.SymbolData = ConvertTo-DriverByteString $request.data
            $code = Invoke-DeviceWrite { $device.LoadPrintSymbol() }
        }
        'change_admin_password' {
            $device.NewPassword = [int]$request.new_password
            $code = Invoke-DeviceWrite { $device.SetPassword() }
        }
        'read_serial_number' {
            $code = $device.GetSerialNumber()
            $names = @('SerialNumberProp')
        }
        'set_decimal_places' {
            $device.PointPosition = [int]$request.position
            $code = Invoke-DeviceWrite { $device.SetPointPosition() }
        }
        'set_time' {
            $parts = $request.time -split ':'
            $device.Time = [DateTime]::new(2000, 1, 1, [int]$parts[0], [int]$parts[1], [int]$parts[2])
            $code = Invoke-DeviceWrite { $device.SetTime() }
        }
        'set_date' {
            $parts = $request.date -split '-'
            $device.Date = [DateTime]::new([int]$parts[0], [int]$parts[1], [int]$parts[2])
            $code = Invoke-DeviceWrite { $device.SetDate() }
        }
        'set_scale_number' {
            $device.ScalesNumber = [int]$request.number
            $code = Invoke-DeviceWrite { $device.SetScalesNumber() }
        }
        'set_sound' {
            $device.SoundON = [bool]$request.enabled
            $code = Invoke-DeviceWrite { $device.SetSoundMode() }
        }
        'set_exchange_rate' {
            $device.CurrencyCourse = [decimal]$request.rate_units / [decimal][Math]::Pow(10, $device.DriverPointPosition)
            $code = Invoke-DeviceWrite { $device.SetCurrencyCourse() }
        }
        'clear_goods_db' { $code = Invoke-DeviceWrite { $device.ClearGoodsDB() } }
        'delete_plu' {
            $device.PLUNumber = [int]$request.number
            $code = Invoke-DeviceWrite { $device.DeletePLUData() }
        }
        'set_fast_load' {
            $device.QuickLoadON = [bool]$request.enabled
            $code = Invoke-DeviceWrite { $device.SetLoadMode() }
        }
        'find_plu_by_item_code' {
            $device.ItemCode = [int]$request.item_code
            $code = $device.GetPLUNumberByCode()
            $names = @('PLUNumber')
        }
        'find_empty_plu' {
            $code = $device.GetEmptyPLUNumber()
            $names = @('PLUNumber')
        }
        'read_plu_capacity' {
            $code = $device.GetPLUCount()
            $names = @('PLUCount')
        }
        'read_message_capacity' {
            $code = $device.GetMessagesCount()
            $names = @('MessagesCount')
        }
        'read_message_line_count' {
            $code = $device.GetStringsCountInMessage()
            $names = @('StringsCountInMessage')
        }
        'read_name_line_count' {
            $code = $device.GetStringsCountInName()
            $names = @('StringsCountInName')
        }
        'write_name_line_count' {
            $device.StringsCountInName = [int]$request.count
            $code = Invoke-DeviceWrite { $device.SetStringsCountInName() }
        }
        'write_db_structure' {
            $device.DBStructProp = [int]$request.structure
            $code = Invoke-DeviceWrite { $device.SetDBStruct() }
        }
        'identify' {
            $code = $device.GetDeviceMetrics()
            $names = @('UMajorType','UMinorType','UMajorProtocolVersion','UMinorProtocolVersion','UModel','UCodePage','UDescription')
        }
        'read_status' {
            $code = $device.GetLPStatus()
            $names = @(
                'VersionLP','Embodiment','DateLP','PLUCount','MessagesCount','StringsCountInMessage',
                'WeightLimit','Discreteness','ScalesNumber','LabelNumber','Mode','AdvancedMode',
                'KeyboardMode','Date','Time','DateFormat','TimeFormat','PointPosition','PackagingON',
                'SoundON','PrintMode','AutoprintWeight','PrinterMode','WeightDeviceMode','Weight',
                'Quantity','Tare','Price','Cost','CurPLU','GoodsType','CurrEquivOn','CurrencyCourse',
                'CurrEquiv','sSum','sWeight','sSalesCount','Collision','LateCollision'
            )
        }
        'read_weight' {
            $code = $device.GetWeight()
            $names = @('Weight')
        }
        'read_mode' {
            $code = $device.GetMode()
            $names = @('Mode','AdvancedMode')
        }
        'zero' { $code = Invoke-DeviceWrite { $device.SetZero() } }
        'tare_current' { $code = Invoke-DeviceWrite { $device.SetTare() } }
        'set_tare' {
            $device.Tare = [double]$request.grams / 1000
            $code = Invoke-DeviceWrite { $device.SetTareValue() }
        }
        'set_price' {
            $device.Price = [decimal]$request.price_minor / [decimal][Math]::Pow(10, $device.DriverPointPosition)
            $code = Invoke-DeviceWrite { $device.SetPrice() }
        }
        'set_quantity' {
            $device.Quantity = [int]$request.quantity
            $code = Invoke-DeviceWrite { $device.SetQuantity() }
        }
        'set_goods_type' {
            $device.GoodsType = [int]$request.goods_type
            $code = Invoke-DeviceWrite { $device.SetGoodsType() }
        }
        'set_currency_equivalent' {
            $device.CurrEquivOn = [bool]$request.enabled
            $code = Invoke-DeviceWrite { $device.SetCurrEquivMode() }
        }
        'select_plu' {
            $device.CurPLU = [int]$request.number
            $code = Invoke-DeviceWrite { $device.SetCurPLU() }
        }
        'read_weighing' {
            $code = $device.GetDisplayData()
            $names = @('Weight','Quantity','Price','Cost','GoodsType','DriverPointPosition','Output')
        }
        'read_weighing_state' {
            $code = $device.GetWeightDeviceStatus()
            $names = @('Weight','Quantity','Tare','GoodsType','WeightDeviceMode')
        }
        'set_prepack' {
            $device.PackagingON = [bool]$request.enabled
            $code = Invoke-DeviceWrite { $device.SetPackagingMode() }
        }
        'read_summator' {
            $code = $device.GetSummator()
            $names = @('sSum','sWeight','sSalesCount','DriverPointPosition')
        }
        'add_to_summator' { $code = Invoke-DeviceWrite { $device.AddSummator() } }
        'undo_summator' { $code = Invoke-DeviceWrite { $device.CancelAddingSummator() } }
        'clear_summator' { $code = Invoke-DeviceWrite { $device.ClearSummator() } }
        'read_plu_sales_totals' {
            $device.PLUNumber = [int]$request.number
            $code = $device.GetPLUCharge()
            $names = @('TotalSum','TotalWeight','TotalSalesCount','DriverPointPosition')
        }
        'read_sales_totals' {
            $code = $device.GetCharge()
            $names = @('TotalSumWeightGoods','TotalSumPieceGoods','TotalSumAllPLU','DriverPointPosition')
        }
        'clear_sales_totals' { $code = Invoke-DeviceWrite { $device.ClearCash() } }
        'read_printer_status' {
            $code = $device.GetPrinterStatus()
            $names = @('PrinterMode')
        }
        'set_print_mode' {
            $device.PrintMode = [int]$request.value
            $code = Invoke-DeviceWrite { $device.SetPrintMode() }
        }
        'set_autoprint_threshold' {
            $device.AutoprintWeight = [double]$request.value / 1000
            $code = Invoke-DeviceWrite { $device.SetAutoPrintWeight() }
        }
        'set_date_format' {
            $device.DateFormat = [int]$request.value
            $code = Invoke-DeviceWrite { $device.SetDateFormat() }
        }
        'set_time_format' {
            $device.TimeFormat = [int]$request.value
            $code = Invoke-DeviceWrite { $device.SetTimeFormat() }
        }
        'read_print_stock' {
            $code = $device.GetPrintContinuousRibbonMode()
            $names = @('PrintContinuousRibbonON')
        }
        'set_print_stock' {
            $device.PrintContinuousRibbonON = [bool]$request.value
            $code = Invoke-DeviceWrite { $device.SetPrintContinuousRibbonMode() }
        }
        'read_label_sensor_mode' {
            $code = $device.GetControlLabelMode()
            $names = @('ControlLabelProp')
        }
        'set_label_sensor_mode' {
            $device.ControlLabelProp = [int]$request.value
            $code = Invoke-DeviceWrite { $device.SetControlLabelMode() }
        }
        'read_printable_fields' {
            $code = $device.GetPrintableFields()
            $names = @('PrintableFields')
        }
        'set_printable_fields' {
            $device.PrintableFields = [int]$request.value
            $code = Invoke-DeviceWrite { $device.SetPrintableFields() }
        }
        'read_shop_name_line' {
            $device.StringNumber = [int]$request.number
            $code = $device.GetShopName()
            $names = @('Output')
        }
        'write_shop_name_line' {
            $device.StringNumber = [int]$request.number
            $device.ShopName = ConvertTo-DriverByteString $request.data
            $code = Invoke-DeviceWrite { $device.SetShopName() }
        }
        'feed_label' { $code = Invoke-DeviceWrite { $device.FeedDocument() } }
        'print_label' {
            $code = Invoke-DeviceWrite { $device.PrintLabel() }
            $names = @('Output')
        }
        'print_total_label' { $code = Invoke-DeviceWrite { $device.PrintTotalLabel() } }
        'print_test_label' { $code = Invoke-DeviceWrite { $device.PrintTestLabel() } }
        'print_sales_report' {
            $device.ReportType = [int]($request.number -eq 0)
            if ($request.number -ne 0) { $device.PLUNumber = [int]$request.number }
            $code = Invoke-DeviceWrite { $device.PrintCashReport() }
        }
        'read_label_format' {
            $code = $device.GetLabelFormat()
            $names = @('LabelFormat')
        }
        'set_label_format' {
            $device.LabelFormat = [int]$request.number
            $code = Invoke-DeviceWrite { $device.SetLabelFormat() }
        }
        'read_label_layout' {
            $device.LabelFormat = [int]$request.number
            $code = $device.GetLabelParams()
            $names = @('Output')
        }
        'write_label_layout' {
            $device.LabelFormat = [int]$request.number
            Set-LabelGeometry $request.layout $request.barcode_height
            $code = Invoke-DeviceWrite { $device.SetLabelParams() }
        }
        'read_extra_label_layout' {
            $device.LabelFormat = [int]$request.number
            $code = $device.GetLabelParamsEx()
            $names = @('Output')
        }
        'write_extra_label_layout' {
            $device.LabelFormat = [int]$request.number
            $fields = @(
                'Picture3','Picture4','ExpiryDate','ManufacturedDate','Brutto','Netto',
                'CurrEquiv','InscrExpiry','InscrManufactured','InscrBrutto',
                'StaticText1','StaticText2','StaticText3','StaticText4','StaticText5'
            )
            for ($index = 0; $index -lt $fields.Count; $index++) {
                $field = $fields[$index]
                $device.($field + 'XPos') = [int]$request.data[2 * $index]
                $device.($field + 'YPos') = [int]$request.data[2 * $index + 1]
            }
            $device.BCTestLine = [bool]$request.data[30]
            $code = Invoke-DeviceWrite { $device.SetLabelParamsEx() }
        }
        'read_label_fonts' {
            $device.LabelFormat = [int]$request.number
            $code = $device.GetFonts()
            $names = @('Output')
        }
        'write_label_fonts' {
            $device.LabelFormat = [int]$request.number
            $fields = @(
                'GoodsName','ShopName','Date','Time','ShelfLife','Weight','Tare','Price',
                'LabelNumber','ScalesNumber','GroupCode','Message','Cost','InscrPackage',
                'InscrShelfLife','InscrWeight','InscrPrice','InscrCost','PLUNumber','ItemCode',
                'SumCount','ExpiryDate','ManufacturedDate','Brutto','Netto','CurrEquiv',
                'InscrExpiry','InscrManufactured','InscrBrutto',
                'StaticText1','StaticText2','StaticText3','StaticText4','StaticText5'
            )
            for ($index = 0; $index -lt $fields.Count; $index++) {
                $device.('Font' + $fields[$index]) = [int]$request.data[$index]
            }
            $code = Invoke-DeviceWrite { $device.SetFonts() }
        }
        'read_available_label_fonts' {
            $code = $device.GetAvaibleFonts()
            $names = @('AvaibleFontsProp')
        }
        'read_label_field_lengths' {
            $code = $device.GetStringsLength()
            $names = @('Output')
        }
        'read_label_text' {
            $device.StringNumber = [int]$request.number
            $code = $device.GetStaticText()
            $names = @('Output')
        }
        'write_label_text' {
            $device.StringNumber = [int]$request.number
            $device.StaticTextProp = ConvertTo-DriverByteString $request.data
            $code = Invoke-DeviceWrite { $device.SetStaticText() }
        }
        'read_label_image_size' {
            $device.PictureNumber = [int]$request.number
            $code = $device.GetPictureSize()
            $names = @('Output')
        }
        'read_label_image_position' {
            $device.PictureNumber = [int]$request.number
            $code = $device.GetPictureCoords()
            $names = @('Output')
        }
        'write_label_image_position' {
            $device.PictureNumber = [int]$request.number
            $field = 'Picture' + $request.number
            $device.($field + 'XPos') = [int]$request.data[0]
            $device.($field + 'YPos') = [int]$request.data[1]
            $code = Invoke-DeviceWrite { $device.SetPictureCoords() }
        }
        'prepare_label_image' {
            $blocks = @(foreach ($block in $request.blocks) { ConvertTo-DriverByteString $block })
            return @{code = 0; values = @{blocks = $blocks}}
        }
        'upload_label_image' {
            $device.PictureNumber = [int]$request.number
            $field = 'Picture' + $request.number
            $device.($field + 'Width') = [int]$request.width
            $device.($field + 'Length') = [int]$request.height
            $device.LineNumber = [int]$request.block
            $device.LineData = [string]$request.text
            $code = Invoke-DeviceWrite { $device.LoadLineData() }
        }
        'read_barcode_format' {
            $code = $device.GetBCFormat()
            $names = @('BCFormat')
        }
        'set_barcode_format' {
            $device.BCFormat = [int]$request.number
            $code = Invoke-DeviceWrite { $device.SetBCFormat() }
        }
        'read_barcode_prefix_type' {
            $code = $device.GetPrefixBCType()
            $names = @('PrefixBCType')
        }
        'set_barcode_prefix_type' {
            $device.PrefixBCType = [int]$request.number
            $code = Invoke-DeviceWrite { $device.SetPrefixBCType() }
        }
        'read_barcode_prefixes' {
            $code = $device.GetPrefixBC()
            $names = @('PrefixBCWeightGoods','PrefixBCPieceGoods','PrefixBCTotalLabel')
        }
        'set_barcode_prefix' {
            $value = [int]$request.value
            switch ([int]$request.kind) {
                0 {
                    $device.PrefixBCWeightGoods = $value
                    $code = Invoke-DeviceWrite { $device.SetWeightPrefixBC() }
                }
                1 {
                    $device.PrefixBCPieceGoods = $value
                    $code = Invoke-DeviceWrite { $device.SetPiecePrefixBC() }
                }
                2 {
                    $device.PrefixBCTotalLabel = $value
                    $code = Invoke-DeviceWrite { $device.SetTotalPrefixBC() }
                }
                default { throw 'Invalid barcode prefix kind' }
            }
        }
        'read_gs1_prefix' {
            $code = $device.GetGS1Prefix()
            $names = @('GS1BCPrefix')
        }
        'set_gs1_prefix' {
            $device.GS1BCPrefix = [int]$request.value
            $code = Invoke-DeviceWrite { $device.SetGS1Prefix() }
        }
        'read_gs1_company' {
            $code = $device.GetGS1Number()
            $names = @('GS1PlantNumber')
        }
        'set_gs1_company' {
            $device.GS1PlantNumber = [int]$request.value
            $code = Invoke-DeviceWrite { $device.SetGS1Number() }
        }
        'read_ean5_mode' {
            $code = $device.GetUseEAN5()
            $names = @('UseEAN5Prop')
        }
        'set_ean5_mode' {
            $device.UseEAN5Prop = [int]$request.value
            $code = Invoke-DeviceWrite { $device.SetUseEAN5() }
        }
        'read_message_line' {
            $device.MessageNumber = [int]$request.message_number
            $device.StringNumber = [int]$request.line_number
            $code = $device.GetMessageData()
            $names = @('MessageString')
        }
        'write_message_line' {
            Set-MessageFields $request.line
            $script:mutationStarted = $true
            $code = $device.SetMessageData()
        }
        'upload_messages' { return (Write-MessageBlock $request.lines) }
        { $_ -in @('read_plu','read_extended_plu','write_plu','write_extended_plu') } {
            return (Invoke-PluOperation $request)
        }
        default { throw 'Unsupported SDK operation' }
    }
    $reply = @{code = [int]$code}
    if ($code -eq 0 -or
        ($request.operation -eq 'read_status' -and $code -in @(165, 168)) -or
        ($request.operation -eq 'read_weighing' -and $code -in @(152, 153)) -or
        ($code -eq 9 -and $request.operation -in @('print_label','print_total_label','print_test_label','print_sales_report'))) {
        $reply.values = Get-Fields $names
    } else {
        $reply.description = [string]$device.ResultCodeDescription
    }
    return $reply
}

try {
    while ($null -ne ($line = [Console]::ReadLine())) {
        $request = $null
        $script:mutationStarted = $false
        try {
            $request = ConvertFrom-Json -InputObject $line
            $reply = Invoke-ScaleOperation $request
        } catch {
            $reply = @{code = -1; fault = $_.Exception.Message; before_write = (-not $script:mutationStarted)}
        }
        [Console]::WriteLine((ConvertTo-Json -InputObject $reply -Compress -Depth 6))
        if ($request.operation -eq 'close') { break }
    }
} finally {
    if ($null -ne $device) {
        if ($device.Connected) { $null = $device.Disconnect() }
        $null = [Runtime.InteropServices.Marshal]::FinalReleaseComObject($device)
    }
}
