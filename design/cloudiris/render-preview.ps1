Add-Type -AssemblyName PresentationCore,WindowsBase
[xml]$svg = Get-Content -LiteralPath "$PSScriptRoot\cloudiris-icon.svg" -Raw -Encoding UTF8
$visual = New-Object System.Windows.Media.DrawingVisual
$dc = $visual.RenderOpen()
$dc.PushTransform((New-Object System.Windows.Media.ScaleTransform(4.7407407407,4.7407407407)))
$converter = New-Object System.Windows.Media.BrushConverter
$dc.DrawRoundedRectangle($converter.ConvertFromString('#090E20'),$null,(New-Object System.Windows.Rect(0,0,108,108)),24,24)
foreach ($path in $svg.svg.path) {
    $brush = if ($path.fill -eq 'none') { $null } else { $converter.ConvertFromString($path.fill) }
    $pen = $null
    if ($path.stroke -ne 'none') {
        $pen = New-Object System.Windows.Media.Pen($converter.ConvertFromString($path.stroke),[double]$path.'stroke-width')
        $pen.StartLineCap = 'Round'
        $pen.EndLineCap = 'Round'
        $pen.LineJoin = 'Round'
    }
    $dc.DrawGeometry($brush,$pen,[System.Windows.Media.Geometry]::Parse($path.d))
}
$dc.Pop()
$dc.Close()
$bitmap = New-Object System.Windows.Media.Imaging.RenderTargetBitmap(512,512,96,96,[System.Windows.Media.PixelFormats]::Pbgra32)
$bitmap.Render($visual)
$encoder = New-Object System.Windows.Media.Imaging.PngBitmapEncoder
$encoder.Frames.Add([System.Windows.Media.Imaging.BitmapFrame]::Create($bitmap))
$stream = [System.IO.File]::Create("$PSScriptRoot\cloudiris-preview.png")
try { $encoder.Save($stream) } finally { $stream.Dispose() }
