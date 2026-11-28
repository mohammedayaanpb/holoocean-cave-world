param(
    [Parameter(Mandatory = $true)]
    [string]$HoloOceanRoot,
    [string]$EngineRoot = 'C:\Program Files\Epic Games\UE_5.3',
    [string]$Python = 'python'
)

$ErrorActionPreference = 'Stop'
$HoloOceanRoot = (Resolve-Path -LiteralPath $HoloOceanRoot).Path
$projectDir = Join-Path $HoloOceanRoot 'engine'
$project = Join-Path $projectDir 'Holodeck.uproject'
$editorBuild = Join-Path $EngineRoot 'Engine\Build\BatchFiles\Build.bat'
$uat = Join-Path $EngineRoot 'Engine\Build\BatchFiles\RunUAT.bat'
$clientInit = Join-Path $HoloOceanRoot 'client\src\holoocean\__init__.py'
foreach ($file in @($project, $clientInit, $editorBuild, $uat)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing build prerequisite: $file" }
}
$scenarioFile = Join-Path $PSScriptRoot 'UuvCave-HoveringImagingSonar.json'
$scenario = Get-Content -LiteralPath $scenarioFile -Raw | ConvertFrom-Json
$worldNames = @($scenario.world, 'UuvCaveHeadlights')
$mapNames = $worldNames + 'UuvCaveExplore'
$maps = $mapNames | ForEach-Object { "/Game/CaveWorld/$_" }
$info = & $Python -c 'import json, holoocean; from holoocean.util import get_holoocean_path; print(json.dumps([get_holoocean_path(), holoocean.__version__]))'
if ($LASTEXITCODE -ne 0) { throw 'Select a Python environment containing the local HoloOcean client.' }
$clientInfo = $info | ConvertFrom-Json
$worldRoot = $clientInfo[0]
$version = $clientInfo[1]
$clientSource = Get-Content -LiteralPath $clientInit -Raw
if ($clientSource -notmatch '(?m)^__version__\s*=\s*["'']([^"'']+)["'']') {
    throw "Could not read the HoloOcean checkout version from $clientInit"
}
if ($Matches[1] -ne $version) {
    throw "Checkout version $($Matches[1]) differs from active Python client $version. Use the matching Python environment."
}
$packageDir = Join-Path $worldRoot 'worlds\CaveWorld'
$configPath = Join-Path $packageDir 'config.json'
if ((Test-Path $configPath) -and ((Get-Content $configPath -Raw | ConvertFrom-Json).name -ne 'CaveWorld')) {
    throw "A different package is already registered at $packageDir"
}
$assetSource = Join-Path $PSScriptRoot 'Content\CaveWorld'
$assetTarget = Join-Path $projectDir 'Content\CaveWorld'
$assets = @('SM_UuvCave.uasset', 'M_URockA.uasset') + @($mapNames | ForEach-Object { "$_.umap" })
# Check the entire set before copying any files into an existing checkout.
foreach ($asset in $assets) {
    $source = Join-Path $assetSource $asset
    $target = Join-Path $assetTarget $asset
    if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { throw "Missing cave asset: $source" }
    if (Test-Path -LiteralPath $target) {
        if (-not (Test-Path -LiteralPath $target -PathType Leaf) -or
            (Get-FileHash -LiteralPath $source).Hash -ne (Get-FileHash -LiteralPath $target).Hash) {
            throw "A different asset already exists at $target. Move your version aside or select another checkout."
        }
    }
}
New-Item -Path $assetTarget -ItemType Directory -Force | Out-Null
foreach ($asset in $assets) {
    $target = Join-Path $assetTarget $asset
    if (-not (Test-Path -LiteralPath $target)) {
        [System.IO.File]::Copy((Join-Path $assetSource $asset), $target, $false)
    }
}

# UBT checks dependencies and can reuse the editor build on subsequent installs.
& $editorBuild HolodeckEditor Win64 Development "-Project=$project" -WaitMutex
if ($LASTEXITCODE -ne 0) { throw "HolodeckEditor build failed ($LASTEXITCODE)." }
# The standalone exploration map uses Unreal's game loop and takes no Python client.
& $uat BuildCookRun "-project=$project" -noP4 -unattended -utf8output -skipbuildeditor `
    -platform=Win64 -clientconfig=Development -build -cook -iterate "-map=$($maps -join '+')" `
    -stage -pak -archive "-archivedirectory=$packageDir"
if ($LASTEXITCODE -ne 0) { throw "Unreal BuildCookRun failed ($LASTEXITCODE)." }
$binary = 'Windows/Holodeck/Binaries/Win64/Holodeck.exe'
if (-not (Test-Path (Join-Path $packageDir $binary))) { throw "Could not locate the archived game at $binary." }

# 2.3.0 reports this material key for all octree hits. The cave is the only
# reflecting surface. Use HoloOcean's generic rock value for that key in this package.
$materials = @(Get-Content -LiteralPath (Join-Path $projectDir 'Content\Config\materials.csv'))
$rock = $materials | Where-Object { $_ -match '^M_URockA,' } | Select-Object -First 1
if (-not $rock) { throw 'Missing M_URockA acoustic material.' }
$materials += $rock -replace '^M_URockA,', 'MaterialNotFound,'
Set-Content -LiteralPath (Join-Path $packageDir 'materials.csv') -Value $materials -Encoding ascii

# Existing octrees omit the mesh identity and bounds from their cache key.
# Preserve the previous run's cache separately before testing a rebuilt level.
$worlds = foreach ($worldName in $worldNames) {
    $cache = Join-Path $packageDir "Windows\Holodeck\Octrees\$worldName"
    if (Test-Path -LiteralPath $cache) {
        Rename-Item -LiteralPath $cache -NewName ("$worldName-before-rebuild-" + [guid]::NewGuid().ToString('N'))
    }
    $scenario.world = $worldName
    $scenarioPath = Join-Path $packageDir "$worldName-$($scenario.name).json"
    [System.IO.File]::WriteAllText($scenarioPath, ($scenario | ConvertTo-Json -Depth 12))
    [ordered]@{
        name = $worldName
        pre_start_steps = 5
        env_min = $scenario.env_min
        env_max = $scenario.env_max
    }
}
$config = [ordered]@{
    name = 'CaveWorld'
    platform = 'Windows'
    version = $version
    path = $binary
    worlds = @($worlds)
}
$json = $config | ConvertTo-Json -Depth 5
[System.IO.File]::WriteAllText($configPath, $json)
Write-Output "Installed $($mapNames -join ', ') in $packageDir"
