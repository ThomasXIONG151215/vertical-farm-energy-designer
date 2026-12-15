param([string]$Pptx, [string]$OutFile)
$ErrorActionPreference = "Stop"
$app = New-Object -ComObject PowerPoint.Application
$pres = $app.Presentations.Open($Pptx, -1, 0, 0)
$rows = New-Object System.Collections.ArrayList
for ($i = 1; $i -le $pres.Slides.Count; $i++) {
  $s = $pres.Slides.Item($i)
  foreach ($sh in $s.Shapes) {
    $rec = [ordered]@{
      slide = $i; name = $sh.Name; type = [int]$sh.Type;
      left = [Math]::Round($sh.Left, 2); top = [Math]::Round($sh.Top, 2);
      w = [Math]::Round($sh.Width, 2); h = [Math]::Round($sh.Height, 2)
    }
    if ($sh.HasTextFrame -eq -1) {
      $tf = $sh.TextFrame2
      $tr = $tf.TextRange
      if ($tr.Text.Length -gt 0) {
        $t = $tr.Text
        if ($t.Length -gt 44) { $t = $t.Substring(0, 44) }
        $rec.bl = [Math]::Round($tr.BoundLeft - $sh.Left, 2)
        $rec.bt = [Math]::Round($tr.BoundTop - $sh.Top, 2)
        $rec.bw = [Math]::Round($tr.BoundWidth, 2)
        $rec.bh = [Math]::Round($tr.BoundHeight, 2)
        $rec.availW = [Math]::Round($sh.Width - $tf.MarginLeft - $tf.MarginRight, 2)
        $rec.availH = [Math]::Round($sh.Height - $tf.MarginTop - $tf.MarginBottom, 2)
        $rec.npara = $tr.Paragraphs().Count
        $rec.nline = $tr.Lines().Count
        $rec.fs = [Math]::Round($tr.Font.Size, 2)
        $rec.text = $t
      }
    }
    [void]$rows.Add([PSCustomObject]$rec)
  }
}
$pres.Close()
$app.Quit()
$rows | ConvertTo-Json -Depth 4 | Set-Content -Encoding UTF8 $OutFile
"WROTE $($rows.Count) shapes to $OutFile"
