param([string]$Destination = "")
$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
if (-not $Destination) { $Destination = Join-Path $projectRoot "release" }
$releaseDir = [IO.Path]::GetFullPath($Destination)
New-Item -ItemType Directory -Force -Path $releaseDir | Out-Null
$assets = @(
  @{ Source = "dist/keyboard_simulation_windows.exe"; Name = "keyboard_simulation_windows.exe"; Kind = "Windows executable" },
  @{ Source = "android/app/build/outputs/apk/debug/app-debug.apk"; Name = "keyboard_simulation_android-debug.apk"; Kind = "Android debug APK" }
)
$receipts = @()
foreach ($asset in $assets) {
  $sourcePath = Join-Path $projectRoot $asset.Source
  if (-not (Test-Path -LiteralPath $sourcePath -PathType Leaf)) {
    Write-Host "Not built: $($asset.Kind)"
    continue
  }
  $outputPath = Join-Path $releaseDir $asset.Name
  Copy-Item -LiteralPath $sourcePath -Destination $outputPath -Force
  $hash = (Get-FileHash -LiteralPath $outputPath -Algorithm SHA256).Hash.ToLowerInvariant()
  Set-Content -LiteralPath ($outputPath + ".sha256") -Value "$hash  $($asset.Name)" -Encoding ascii
  $receipts += [pscustomobject][ordered]@{ name = $asset.Name; kind = $asset.Kind; bytes = (Get-Item -LiteralPath $outputPath).Length; sha256 = $hash; source = $asset.Source }
}
if ($receipts.Count -eq 0) { throw "No built assets found. Build Windows or Android before packaging." }
[ordered]@{ version = "1.2.0"; generatedUtc = [DateTime]::UtcNow.ToString("o"); assets = @($receipts) } |
  ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $releaseDir "build-receipt.json") -Encoding utf8
$receipts | Format-Table name, bytes, sha256
