param(
    [Parameter(Mandatory = $true)][string]$Pptx,
    [Parameter(Mandatory = $true)][string]$Out
)
$ErrorActionPreference = "Stop"
$app = New-Object -ComObject PowerPoint.Application
try {
    $pres = $app.Presentations.Open($Pptx, -1, 0, 0)
    $result = @{}
    foreach ($slide in $pres.Slides) {
        foreach ($sh in $slide.Shapes) {
            $tr = $sh.TextFrame2.TextRange
            $result[$sh.Name] = @([double]$tr.BoundWidth, [double]$tr.BoundHeight)
        }
    }
    ($result | ConvertTo-Json -Compress) | Set-Content -Encoding UTF8 $Out
    $pres.Close()
}
finally {
    $app.Quit()
}
Write-Output "measured $($result.Count) shapes"
