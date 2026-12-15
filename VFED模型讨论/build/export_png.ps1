param([string]$Pptx, [string]$OutDir)
$ErrorActionPreference = "Stop"
if (-not (Test-Path $OutDir)) { New-Item -ItemType Directory -Path $OutDir | Out-Null }
$app = New-Object -ComObject PowerPoint.Application
$pres = $app.Presentations.Open($Pptx, -1, 0, 0)
$n = $pres.Slides.Count
$issues = 0
for ($i = 1; $i -le $n; $i++) {
  $s = $pres.Slides.Item($i)
  $name = "slide-{0:d2}.png" -f $i
  $s.Export((Join-Path $OutDir $name), "PNG", 1920, 1080)
  foreach ($sh in $s.Shapes) {
    if ($sh.HasTextFrame -eq -1) {
      $tf = $sh.TextFrame2
      $tr = $tf.TextRange
      if ($tr.Text.Length -eq 0) { continue }
      $avail = $sh.Height - $tf.MarginTop - $tf.MarginBottom
      if ($tr.BoundHeight -gt $avail + 1.5) {
        $issues++
        $t = $tr.Text.Substring(0, [Math]::Min(26, $tr.Text.Length)) -replace "`r", " "
        "OVERFLOW slide=$i shape=$($sh.Name) bound=$([Math]::Round($tr.BoundHeight,1)) avail=$([Math]::Round($avail,1)) text=$t"
      }
      if ($tr.BoundWidth -gt ($sh.Width - $tf.MarginLeft - $tf.MarginRight) + 1.5) {
        $issues++
        $t = $tr.Text.Substring(0, [Math]::Min(26, $tr.Text.Length)) -replace "`r", " "
        "WIDE slide=$i shape=$($sh.Name) boundW=$([Math]::Round($tr.BoundWidth,1)) availW=$([Math]::Round($sh.Width,1)) text=$t"
      }
    }
    if ($sh.Left -lt -5 -or $sh.Top -lt -5 -or ($sh.Left + $sh.Width) -gt ($pres.PageSetup.SlideWidth + 5) -or ($sh.Top + $sh.Height) -gt ($pres.PageSetup.SlideHeight + 5)) {
      "OUTSIDE slide=$i shape=$($sh.Name)"
    }
  }
}
$pres.Close()
$app.Quit()
"EXPORTED $n slides, issues=$issues"
