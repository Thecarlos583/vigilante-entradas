# Escucha los avisos en la PC. Si hay venta: alarma, abre las paginas de venta y muestra una ventana.
# El tema de ntfy se lee de %USERPROFILE%\secretos (nunca va en el repo).
param([switch]$Ensayo)   # -Ensayo: solo muestra lo que abriria, sin sonar ni abrir nada

$tema = (Get-Content "$env:USERPROFILE\secretos\vigilante-entradas-ntfy.txt" -Raw).Trim()
$cfg = Get-Content (Join-Path $PSScriptRoot 'config.json') -Raw -Encoding UTF8 | ConvertFrom-Json
# Solo se abren solos los sitios conocidos: un mensaje ajeno no puede abrir cualquier cosa.
$confiables = @($cfg.dominios_boleterias) + 'rawayana.com', 'dondeeselafter.com', 'banesco.com', 'github.com', 'threads.net', 'instagram.com', 'tiktok.com', 'facebook.com'

function Test-Confiable($url) {
    try { $u = [Uri]$url } catch { return $false }
    if ($u.Scheme -ne 'https') { return $false }
    foreach ($d in $confiables) { if ($u.Host -eq $d -or $u.Host.EndsWith(".$d")) { return $true } }
    return $false
}

function Invoke-Aviso($m) {
    $abrir = @()
    $esPrueba = $m.title -like '*PRUEBA*'
    if (-not $esPrueba -and $m.title -notlike '*recordatorio*' -and $m.title -notlike 'REVISA*') {
        # solo las paginas donde ya se vio la venta (van despues de "Entradas confirmadas en:")
        $partes = ([string]$m.message) -split 'Entradas confirmadas en:'
        if ($partes.Count -gt 1) { $abrir = [regex]::Matches($partes[1], 'https://\S+') | ForEach-Object { $_.Value } }
    }
    # el enlace directo se abre de ultimo para que quede delante
    $abrir = @($abrir | Where-Object { $_ -ne $m.click }) + $m.click
    $abrir = @($abrir | Where-Object { $_ -and (Test-Confiable $_) } | Select-Object -Unique)
    if ($Ensayo) { Write-Output "[$($m.title)] abriria $($abrir.Count): $($abrir -join ' ')"; return }
    foreach ($url in $abrir) { Start-Process $url; Start-Sleep -Milliseconds 400 }
    $sonido = New-Object System.Media.SoundPlayer "$env:WINDIR\Media\Alarm01.wav"
    $sonido.PlaySync()   # una sola vez, unos 5 segundos
    (New-Object -ComObject WScript.Shell).Popup($m.message, 3600, $m.title, 0x1030) | Out-Null
}

$unico = New-Object System.Threading.Mutex($false, 'vigilante-entradas-pc')
if (-not $Ensayo -and -not $unico.WaitOne(0)) { exit }   # ya hay uno escuchando

[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$desde = if ($Ensayo) { 'all' } else { [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() }
while ($true) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing "https://ntfy.sh/$tema/json?poll=1&since=$desde" -TimeoutSec 30
        $texto = [Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray())
        foreach ($linea in ($texto -split "`n")) {
            if (-not $linea.Trim()) { continue }
            $m = $linea | ConvertFrom-Json
            if ($m.event -ne 'message') { continue }
            $desde = $m.id
            if ($m.priority -eq 5) { Invoke-Aviso $m }
        }
    } catch {
        if ($Ensayo) { Write-Output "Error: $($_.Exception.Message)" }
    }
    if ($Ensayo) { break }
    Start-Sleep -Seconds 20
}
