$widgetPath = Join-Path $PSScriptRoot 'StrataOrb.exe'
if (Test-Path -LiteralPath $widgetPath -PathType Leaf) {
    & $widgetPath
    return
}

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$script:BaseUrl = "http://127.0.0.1:18080"
$script:Job = $null
$script:Exiting = $false
$script:PetState = "idle"
$script:FrameIndex = 0
$script:PetSource = [System.Drawing.Image]::FromFile((Join-Path $PSScriptRoot "..\pets\orb-v1\spritesheet.png"))

function Open-Strata {
    $shortcut = Join-Path ([Environment]::GetFolderPath("Desktop")) "Qwen 4 Strata.lnk"
    if (Test-Path $shortcut) { Start-Process $shortcut } else { Start-Process $script:BaseUrl }
}

function Set-PetStatus([string]$text, [string]$color = "#d8e2ed") {
    if ($script:StatusLabel) {
        $script:StatusLabel.Text = $text
        $script:StatusLabel.ForeColor = [System.Drawing.ColorTranslator]::FromHtml($color)
    }
    $script:Tray.Text = "Qwen 4 Strata — $text"
}

function Show-Pet {
    if ($script:Pet) { $script:Pet.Show(); $script:Pet.Activate() }
}

function Get-PetFrame {
    if ($script:PetState -eq "working") { $row = 7; $frames = 6 }
    elseif ($script:PetState -eq "failed") { $row = 5; $frames = 8 }
    else { $row = 0; $frames = 6 }
    $index = $script:FrameIndex % $frames
    $bitmap = New-Object System.Drawing.Bitmap(192, 208)
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    $dest = New-Object System.Drawing.Rectangle(0, 0, 192, 208)
    $src = New-Object System.Drawing.Rectangle(($index * 192), ($row * 208), 192, 208)
    $graphics.DrawImage($script:PetSource, $dest, $src, [System.Drawing.GraphicsUnit]::Pixel)
    $graphics.Dispose()
    return $bitmap
}

$script:Pet = New-Object System.Windows.Forms.Form
$script:Pet.Text = "Strata — помощник"
$script:Pet.Width = 360
$script:Pet.Height = 440
$script:Pet.StartPosition = "Manual"
$area = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
$script:Pet.Location = [System.Drawing.Point]::new([Math]::Max($area.Left,$area.Right-380),[Math]::Max($area.Top,$area.Bottom-470))
$script:Pet.TopMost = $true
$script:Pet.BackColor = [System.Drawing.ColorTranslator]::FromHtml("#171a1b")
$script:Pet.ForeColor = [System.Drawing.ColorTranslator]::FromHtml("#d8e2ed")
$script:Pet.FormBorderStyle = "FixedToolWindow"
$script:Pet.MaximizeBox = $false
$script:Pet.MinimizeBox = $false
$script:Pet.add_FormClosing({ if (-not $script:Exiting) { $_.Cancel = $true; $script:Pet.Hide() } })

$script:PetImage = New-Object System.Windows.Forms.PictureBox
$script:PetImage.SetBounds(14, 14, 192, 208)
$script:PetImage.BackColor = [System.Drawing.ColorTranslator]::FromHtml("#171a1b")
$script:PetImage.SizeMode = "CenterImage"
$script:PetImage.Image = Get-PetFrame
$script:Pet.Controls.Add($script:PetImage)

$script:StatusLabel = New-Object System.Windows.Forms.Label
$script:StatusLabel.SetBounds(218, 30, 125, 80)
$script:StatusLabel.Font = New-Object System.Drawing.Font("Segoe UI", 10, [System.Drawing.FontStyle]::Bold)
$script:StatusLabel.Text = "Готов к работе"
$script:StatusLabel.ForeColor = [System.Drawing.ColorTranslator]::FromHtml("#7bc98c")
$script:Pet.Controls.Add($script:StatusLabel)

$script:HintLabel = New-Object System.Windows.Forms.Label
$script:HintLabel.SetBounds(218, 122, 125, 75)
$script:HintLabel.Text = "Qwen 4 локально. Закрытие скрывает в трей."
$script:HintLabel.Font = New-Object System.Drawing.Font("Segoe UI", 9)
$script:Pet.Controls.Add($script:HintLabel)

$script:Input = New-Object System.Windows.Forms.TextBox
$script:Input.SetBounds(14, 234, 225, 30)
$script:Input.Text = "Что спросить?"
$script:Input.ForeColor = [System.Drawing.Color]::Gray
$script:Input.add_Enter({ if ($script:Input.Text -eq "Что спросить?") { $script:Input.Clear(); $script:Input.ForeColor = [System.Drawing.Color]::Black } })
$script:Pet.Controls.Add($script:Input)

$script:AskButton = New-Object System.Windows.Forms.Button
$script:AskButton.SetBounds(248, 233, 96, 32)
$script:AskButton.Text = "Спросить"
$script:Pet.Controls.Add($script:AskButton)

$script:Pet.AcceptButton = $script:AskButton
$script:ReplyLabel = New-Object System.Windows.Forms.TextBox
$script:ReplyLabel.Multiline = $true
$script:ReplyLabel.ReadOnly = $true
$script:ReplyLabel.ScrollBars = "Vertical"
$script:ReplyLabel.BackColor = $script:Pet.BackColor
$script:ReplyLabel.ForeColor = $script:Pet.ForeColor
$script:ReplyLabel.SetBounds(14, 277, 330, 100)
$script:ReplyLabel.Font = New-Object System.Drawing.Font("Segoe UI", 9.5)
$script:ReplyLabel.Text = "Отвечу через локальную Qwen 4. Можно закрыть окно — работа продолжится в фоне."
$script:Pet.Controls.Add($script:ReplyLabel)

$script:OpenButton = New-Object System.Windows.Forms.Button
$script:OpenButton.SetBounds(14, 385, 330, 30)
$script:OpenButton.Text = "Открыть все чаты"
$script:OpenButton.add_Click({ Open-Strata })
$script:Pet.Controls.Add($script:OpenButton)

$script:AskButton.add_Click({
    $prompt = $script:Input.Text.Trim()
    if (-not $prompt -or $prompt -eq "Что спросить?") { return }
    $script:AskButton.Enabled = $false
    $script:PetState = "working"
    Set-PetStatus "Думаю…" "#6ea8ff"
    $script:ReplyLabel.Text = "Генерирую ответ. Окно можно закрыть — процесс продолжится."
    $body = @{ messages = @(@{ role = "user"; content = $prompt }); max_tokens = 256; stream = $false } | ConvertTo-Json -Depth 5 -Compress
    $script:Job = Start-Job -ScriptBlock {
        param($url, $json)
        $ErrorActionPreference = "Stop"
        Invoke-RestMethod -Uri "$url/v1/chat/completions" -Method Post -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($json)) -TimeoutSec 900
    } -ArgumentList $script:BaseUrl, $body
})

$script:Tray = New-Object System.Windows.Forms.NotifyIcon
$script:Tray.Icon = [System.Drawing.SystemIcons]::Application
$script:Tray.Visible = $true
$script:Tray.add_DoubleClick({ Open-Strata })
$menu = New-Object System.Windows.Forms.ContextMenuStrip
$openItem = $menu.Items.Add("Открыть Strata")
$openItem.add_Click({ Open-Strata })
$petItem = $menu.Items.Add("Показать помощника")
$petItem.add_Click({ Show-Pet })
$statusItem = $menu.Items.Add("Обновить статус")
$statusItem.add_Click({
    try {
        $health = Invoke-RestMethod -Uri "$script:BaseUrl/health" -TimeoutSec 5
        if ($health.loaded) { Set-PetStatus "Модель готова" "#7bc98c" } else { Set-PetStatus "Модель не загружена" "#e0a060" }
    } catch { Set-PetStatus "Strata недоступна" "#e07070" }
})
$exitItem = $menu.Items.Add("Выйти из меню помощника")
$exitItem.add_Click({
    $script:Exiting = $true
    $script:Tray.Visible = $false
    $script:Tray.Dispose()
    $script:Pet.Close()
    [System.Windows.Forms.Application]::Exit()
})
$script:Tray.ContextMenuStrip = $menu

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 250
$timer.add_Tick({
    $script:FrameIndex++
    $nextFrame = Get-PetFrame
    $oldFrame = $script:PetImage.Image
    $script:PetImage.Image = $nextFrame
    if ($oldFrame) { $oldFrame.Dispose() }
    if ($script:Job) {
        if ($script:Job.State -eq "Completed") {
            try {
                $answer = Receive-Job $script:Job -ErrorAction Stop
                $script:ReplyLabel.Text = [string]$answer.choices[0].message.content
                $script:PetState = "idle"
                Set-PetStatus "Готово" "#7bc98c"
            } catch {
                $script:ReplyLabel.Text = $_.Exception.Message
                $script:PetState = "failed"
                Set-PetStatus "Ошибка ответа" "#e07070"
            }
            Remove-Job $script:Job
            $script:Job = $null
            $script:AskButton.Enabled = $true
        } elseif ($script:Job.State -eq "Failed") {
            $script:ReplyLabel.Text = "Не удалось получить ответ. Проверьте модель и свободную память."
            $script:PetState = "failed"
            Set-PetStatus "Ошибка ответа" "#e07070"
            Remove-Job $script:Job
            $script:Job = $null
            $script:AskButton.Enabled = $true
        }
    }
})
$timer.Start()
Show-Pet
[System.Windows.Forms.Application]::Run()
