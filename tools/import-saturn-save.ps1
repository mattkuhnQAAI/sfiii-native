param(
    [string]$Work = $PSScriptRoot,
    [string]$SelfTestScreenshot = ''
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$root = [IO.Path]::GetFullPath($Work).TrimEnd('\')
$backup = Join-Path $root 'experimental-backup.bin'
$ink = [Drawing.Color]::FromArgb(13, 25, 53)
$panelBlue = [Drawing.Color]::FromArgb(26, 42, 82)
$cream = [Drawing.Color]::FromArgb(255, 241, 210)
$gold = [Drawing.Color]::FromArgb(223, 190, 121)
$muted = [Drawing.Color]::FromArgb(194, 207, 231)

$form = New-Object Windows.Forms.Form
$form.Text = 'SFIII Native - Save Manager'
$form.ClientSize = [Drawing.Size]::new(620, 357)
$form.FormBorderStyle = 'FixedDialog'
$form.StartPosition = 'CenterScreen'
$form.MaximizeBox = $false
$form.MinimizeBox = $false
$form.BackColor = $ink
$form.ForeColor = $cream
$form.Font = [Drawing.Font]::new('Segoe UI', 10)

function Add-Label($Parent, [string]$Text, [int]$X, [int]$Y, [int]$Width, [int]$Height) {
    $label = New-Object Windows.Forms.Label
    $label.Text = $Text
    $label.SetBounds($X, $Y, $Width, $Height)
    $Parent.Controls.Add($label)
    return $label
}

function Add-Button([string]$Text, [int]$X, [int]$Y, [int]$Width) {
    $button = New-Object Windows.Forms.Button
    $button.Text = $Text
    $button.SetBounds($X, $Y, $Width, 38)
    $button.FlatStyle = 'Flat'
    $button.FlatAppearance.BorderColor = $gold
    $button.BackColor = $panelBlue
    $button.ForeColor = $cream
    $form.Controls.Add($button)
    return $button
}

$heading = Add-Label $form 'Save Manager' 24 18 560 32
$heading.Font = [Drawing.Font]::new('Georgia', 19, [Drawing.FontStyle]::Bold)
$hint = Add-Label $form 'Import or export the ordinary saves shown under Continue in the game.' 25 59 575 27
$hint.ForeColor = $muted

$storage = New-Object Windows.Forms.GroupBox
$storage.Text = 'Saturn memory'
$storage.ForeColor = $gold
$storage.SetBounds(25, 94, 570, 84)
$form.Controls.Add($storage)
$cart = New-Object Windows.Forms.RadioButton
$cart.Text = 'Cartridge memory'
$cart.ForeColor = $cream
$cart.SetBounds(14, 26, 245, 27)
$cart.Checked = $true
$storage.Controls.Add($cart)
$internal = New-Object Windows.Forms.RadioButton
$internal.Text = 'Internal memory'
$internal.ForeColor = $cream
$internal.SetBounds(275, 26, 245, 27)
$storage.Controls.Add($internal)
(Add-Label $storage '512 KiB' 35 53 200 20).ForeColor = $muted
(Add-Label $storage '32 KiB' 296 53 200 20).ForeColor = $muted

$import = Add-Button 'Import BIN / YSBAK...' 25 194 278
$export = Add-Button 'Export saves as BIN...' 317 194 278
$status = Add-Label $form 'Quick states stay in the native-states folder. Use F5 and F9 in game.' 25 248 572 42
$status.ForeColor = $muted
$openFolder = Add-Button 'Open save folder' 25 304 177
$close = Add-Button 'Close' 490 304 105
$form.CancelButton = $close

function Assert-GameClosed {
    $running = Get-CimInstance Win32_Process -Filter "Name='saturn.exe'" | Where-Object {
        $_.ExecutablePath -and $_.ExecutablePath.StartsWith($root + '\', [StringComparison]::OrdinalIgnoreCase)
    }
    if ($running) { throw 'Close this game before importing or exporting saves.' }
}

function Invoke-SaveCommand([string[]]$Command) {
    $config = Join-Path $root 'save-import-python.txt'
    $python = if (Test-Path -LiteralPath $config) {
        ([IO.File]::ReadAllText($config)).Trim()
    } else { (Get-Command python -ErrorAction SilentlyContinue).Source }
    if (-not $python) { throw 'Python 3 is required. Open the Save Manager from the SFIII launcher.' }
    $device = if ($cart.Checked) { 'cartridge' } else { 'internal' }
    $ErrorActionPreference = 'Continue'
    $lines = & $python -X utf8 -B (Join-Path $root 'import-saturn-save.py') --backup $backup --device $device @Command 2>&1
    return @{ Code = $LASTEXITCODE; Text = ($lines -join [Environment]::NewLine) }
}

function Show-SaveError([string]$Action, [string]$Message) {
    $status.Text = "$Action failed. Check the message for details."
    [Windows.Forms.MessageBox]::Show($form, $Message, "$Action failed", 'OK', 'Error') | Out-Null
}

$import.Add_Click({
    try {
        Assert-GameClosed
        $picker = New-Object Windows.Forms.OpenFileDialog
        try {
            $picker.Title = 'Choose ordinary Saturn saves to import'
            $picker.Filter = 'SFIII save exports (*.bin;*.ysbak)|*.bin;*.ysbak'
            $picker.Multiselect = $true
            if ($picker.ShowDialog($form) -ne 'OK') { return }
            $selected = $picker.FileNames
        } finally { $picker.Dispose() }
        Assert-GameClosed
        $result = Invoke-SaveCommand $selected
        if ($result.Code -ne 0 -and $result.Text -match 'already exists') {
            $answer = [Windows.Forms.MessageBox]::Show($form,
                'Replace saves with the same name in the selected memory? A backup of that memory will be kept.',
                'Replace matching saves?', 'YesNo', 'Warning', 'Button2')
            if ($answer -ne 'Yes') { return }
            Assert-GameClosed
            $result = Invoke-SaveCommand (@('--replace') + $selected)
        }
        if ($result.Code -ne 0) { throw $result.Text }
        $deviceLabel = if ($cart.Checked) { 'cartridge' } else { 'internal' }
        $status.Text = "Imported to $deviceLabel memory. Start the game and choose Continue."
    } catch { Show-SaveError 'Import' $_.Exception.Message }
})

$export.Add_Click({
    try {
        Assert-GameClosed
        $folder = New-Object Windows.Forms.FolderBrowserDialog
        try {
            $folder.Description = 'Choose where to put the exported BIN files.'
            if ($folder.ShowDialog($form) -ne 'OK') { return }
            $destination = Join-Path $folder.SelectedPath ('SFIII-save-export-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
        } finally { $folder.Dispose() }
        Assert-GameClosed
        $result = Invoke-SaveCommand @('--export', $destination)
        if ($result.Code -ne 0) { throw $result.Text }
        $status.Text = 'Exported BIN files. The export folder is open.'
        Start-Process explorer.exe -ArgumentList ('"' + $destination + '"')
    } catch { Show-SaveError 'Export' $_.Exception.Message }
})

$openFolder.Add_Click({
    Start-Process explorer.exe -ArgumentList ('"' + $root + '"')
})
$close.Add_Click({ $form.Close() })

if ($SelfTestScreenshot) {
    $form.Add_Shown({
        try {
            if (-not $cart.Checked -or $internal.Checked -or -not $import.Enabled -or -not $export.Enabled) {
                throw 'Save Manager action or memory defaults are incorrect.'
            }
            $internal.Checked = $true
            if ($cart.Checked) { throw 'Memory options must be mutually exclusive.' }
            $cart.Checked = $true
            $form.Refresh()
            $bitmap = [Drawing.Bitmap]::new($form.Width, $form.Height)
            try {
                $form.DrawToBitmap($bitmap, [Drawing.Rectangle]::new(0, 0, $form.Width, $form.Height))
                $bitmap.Save($SelfTestScreenshot, [Drawing.Imaging.ImageFormat]::Png)
            } finally { $bitmap.Dispose() }
        } finally { $form.Close() }
    })
}

try { [void]$form.ShowDialog() } finally { $form.Dispose() }
