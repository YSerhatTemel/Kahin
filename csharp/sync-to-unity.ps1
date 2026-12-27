# Copies the Unity-safe source (Kahin.Core and Kahin.Agents: .cs files and .asmdef)
# into a Unity project. Only source is copied, never bin/ or obj/.
#
#   powershell -ExecutionPolicy Bypass -File sync-to-unity.ps1 -UnityProject "C:\Users\you\KahinGame"
param([Parameter(Mandatory = $true)][string]$UnityProject)

$target = Join-Path $UnityProject "Assets\Kahin"
foreach ($name in @("Kahin.Core", "Kahin.Agents")) {
    $src = Join-Path $PSScriptRoot $name
    $dst = Join-Path $target $name
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    Get-ChildItem -Path $dst -Filter *.cs | Remove-Item -Force
    Get-ChildItem -Path $src -Filter *.cs | Copy-Item -Destination $dst -Force
    Get-ChildItem -Path $src -Filter *.asmdef | Copy-Item -Destination $dst -Force
}
Write-Host "Copied Kahin.Core and Kahin.Agents to $target"
