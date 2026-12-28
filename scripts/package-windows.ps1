# Build the user-facing executable first. NSIS still needs the original
# product name for its install directory and existing per-user registry keys.
param([Parameter(Mandatory)][string]$Target)
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '../native')
try {
    $cli = '../ui/node_modules/@tauri-apps/cli/tauri.js'
    $config = Get-Content -Raw -Encoding UTF8 tauri.conf.json | ConvertFrom-Json
    $legacy = Get-Content -Raw -Encoding UTF8 tauri.windows.conf.json | ConvertFrom-Json
    if ($legacy.productName -cne 'clipkeep' -or $config.identifier -cne 'com.clipkeep.clipboard') {
        throw 'Unexpected Windows upgrade identity'
    }
    $branding = @{
        productName = $config.productName
        bundle = @{ publisher = 'BevalZ' }
    } | ConvertTo-Json -Compress
    node $cli build --no-bundle --config $branding --target $Target -- --locked
    if ($LASTEXITCODE -ne 0) { throw 'Tauri build failed' }
    $binary = "target/$Target/release/clipkeep.exe"
    $info = (Get-Item $binary).VersionInfo
    if ($info.ProductName -cne '拾贴 ClipFerry' -or $info.FileDescription -cne $info.ProductName -or
        $info.CompanyName -cne 'BevalZ' -or $info.ProductVersion -cne $config.version) {
        throw "Unexpected ClipFerry file metadata: $info"
    }
    Write-Output "Verified $($info.ProductName) $($info.ProductVersion) by $($info.CompanyName)"
    node $cli bundle --target $Target --bundles nsis
    if ($LASTEXITCODE -ne 0) { throw 'NSIS packaging failed' }
} finally {
    Pop-Location
}
